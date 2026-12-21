"""Redis-backed MCP state. A lock token fences every write, even after a long network stall."""
import asyncio
from contextlib import asynccontextmanager
import json
import os
import secrets
from time import monotonic

from cryptography.fernet import Fernet
from redis.exceptions import RedisError

from hydroshield.cluster import cache, prefix
from backend.plugin_mcp import Connection
from backend.plugin_routes import Active, PluginHub

# All expiration decisions use the Redis clock. Reserve a slot while connecting.
TAKE = """
local now = tonumber(redis.call('TIME')[1])
local old = redis.call('ZSCORE',KEYS[1],KEYS[2])
local expired = ''
if redis.call('EXISTS',KEYS[3])==1 then return 'busy' end
if ARGV[2]=='connect' and (not old or tonumber(old)<=now) then
  if redis.call('ZCOUNT',KEYS[1],'('..now,'+inf')>=96 then return 'full' end
  expired = redis.call('GETDEL',KEYS[2]) or ''
  redis.call('ZADD',KEYS[1],now+40,KEYS[2])
end
redis.call('SET',KEYS[3],ARGV[1],'EX',40)
return {'ok',expired}
"""
SAVE = """
if redis.call('GET',KEYS[3])~=ARGV[1] then return 0 end
if ARGV[2]~='' then
  redis.call('SET',KEYS[2],ARGV[2],'EX',ARGV[3]+300)
  redis.call('ZADD',KEYS[1],redis.call('TIME')[1]+ARGV[3],KEYS[2])
else
  redis.call('DEL',KEYS[2])
  redis.call('ZREM',KEYS[1],KEYS[2])
end
redis.call('DEL',KEYS[3])
return 1
"""
DROP = """
redis.call('DEL',KEYS[3])
redis.call('ZREM',KEYS[1],KEYS[2])
return redis.call('GETDEL',KEYS[2])
"""


class SharedHub(PluginHub):
    def __init__(self, transport=None):
        super().__init__(transport)
        self.db = cache()
        self.base = prefix() + "mcp:"
        self.index = self.base + "active"
        self.cipher = Fernet(os.environ["HYDROSHIELD_MCP_KEY"].encode())

    def keys(self, key):
        name = self.base + ":".join(key)
        return self.index, name, name + ":lease"

    def read(self, key):
        name = self.keys(key)[1]
        with self.db.pipeline() as pipe:
            raw, expiry, now = pipe.get(name).zscore(self.index, name).time().execute()
        if not raw:
            return None
        data = json.loads(self.cipher.decrypt(raw))
        return Active(Connection(key[1], data["session"], data["sequence"]),
                      monotonic() + (expiry or 0) - now[0], data["sample"])

    def state(self, key):
        entry = self.read(key)
        if not entry or entry.expires <= monotonic():
            return {"connected": False}
        return {"connected": True, "sample": entry.result, "seconds": max(1, round(entry.expires - monotonic()))}

    async def close_saved(self, name, raw, attempt=0):
        if not raw:
            return True
        data = json.loads(self.cipher.decrypt(raw))
        if not data["session"]:
            return True
        async with self.client() as client:
            closed = await Connection(name, data["session"], data["sequence"]).close(client)
        if not closed and attempt < 2:
            self.db.set(self.base + f"cleanup:{attempt+1}:{name}:" + secrets.token_hex(12), raw, ex=300)
        return closed

    async def perform(self, key, action):
        keys, lease = self.keys(key), secrets.token_hex(16)
        if action == "disconnect":
            raw = self.db.eval(DROP, 3, *keys)
            return {"connected": False, "closed": await self.close_saved(key[1], raw)}, 200
        claim = self.db.eval(TAKE, 3, *keys, lease, action)
        if not isinstance(claim, list):
            return {**self.state(key), "error": "busy"}, 503 if claim == b"full" else 409
        if claim[1]:
            await self.close_saved(key[1], claim[1])
        # Reuse protocol validation and timeouts. This private hub exists only for this operation.
        hub = PluginHub(self.transport)
        previous = self.read(key)
        if previous:
            hub.active[key] = previous
        reply, status = await hub.perform(key, action)
        saved, seconds = b"", 0
        if entry := hub.active.get(key):
            seconds = max(1, round(entry.expires - monotonic()))
            saved = self.cipher.encrypt(json.dumps({"session": entry.connection.session,
                "sequence": entry.connection.sequence, "sample": entry.result}).encode())
        if not self.db.eval(SAVE, 3, *keys, lease, saved, seconds):
            if saved and not previous:
                await self.close_saved(key[1], saved)
            return {"connected": False, "error": "expired"}, 409
        return reply, status

    async def release(self, sid=None, *, expired_only=False):
        for value in self.db.zrange(self.index, 0, -1):
            identity, name = value.decode()[len(self.base):].split(":")
            if sid and identity != sid:
                continue
            key = identity, name
            if expired_only:
                raw = self.db.eval("""
                    local expiry=redis.call('ZSCORE',KEYS[1],KEYS[2])
                    if not expiry or tonumber(expiry)>tonumber(redis.call('TIME')[1])
                       or redis.call('EXISTS',KEYS[3])==1 then return nil end
                    """ + DROP, 3, *self.keys(key))
            else:
                raw = self.db.eval(DROP, 3, *self.keys(key))
            await self.close_saved(name, raw)
        if expired_only:
            for item in self.db.scan_iter(match=self.base + "cleanup:*", count=16):
                attempt, name, _ = item.decode().rsplit(":", 3)[1:]
                await self.close_saved(name, self.db.getdel(item), int(attempt))

    @asynccontextmanager
    async def lifespan(self, app):
        async def expire():
            while True:
                await asyncio.sleep(30)
                try:
                    await self.release(expired_only=True)
                except RedisError:
                    continue

        task = asyncio.create_task(expire())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            # Other replicas still own live sessions.
