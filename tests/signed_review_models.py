"""Offline-only, short-lived model adapters for the signed local review rehearsal."""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
from contextlib import contextmanager
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from backend.app.rag.presentation import PresentationText

MODEL = "qwen3.5:4b"
WEIGHTS = "3b6225ff07117608fdd54a729806671494c57980272eab2b7e7dd2b972423c1c"
MINILM = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
EMBEDDER = f"sentence-transformers/all-MiniLM-L6-v2@{MINILM}"


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def local_encoder():
    """Load only the cached model, without any remote code or Hub request."""
    import torch
    from transformers import AutoModel, AutoTokenizer

    snap = Path.home() / ".cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2/snapshots" / MINILM
    if file_hash(snap / "model.safetensors") != "53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db":
        raise ValueError("Cached MiniLM weights do not match the local rehearsal")
    tokenizer = AutoTokenizer.from_pretrained(snap, local_files_only=True, trust_remote_code=False)
    model = AutoModel.from_pretrained(snap, local_files_only=True, use_safetensors=True, trust_remote_code=False)
    model.eval()

    @torch.inference_mode()
    def encode(value: str):
        inputs = tokenizer(value, return_tensors="pt", truncation=True, max_length=256)
        hidden = model(**inputs).last_hidden_state
        mask = inputs["attention_mask"].unsqueeze(-1)
        pooled = (hidden * mask).sum(1) / mask.sum(1).clamp_min(1)
        return torch.nn.functional.normalize(pooled, dim=1)[0].tolist()

    return encode


def _link_model(home: Path):
    root = Path.home() / ".ollama/models"
    cache = home / ".ollama/models"
    manifest = Path("manifests/registry.ollama.ai/library/qwen3.5/4b")
    raw = (root / manifest).read_bytes()
    if sha256(raw).hexdigest() != WEIGHTS:
        raise ValueError("Local Ollama model manifest changed")
    (cache / manifest).parent.mkdir(parents=True)
    (cache / manifest).write_bytes(raw)
    (cache / "blobs").mkdir()
    parsed = json.loads(raw)
    for entry in [parsed["config"], *parsed["layers"]]:
        blob = Path("blobs") / entry["digest"].replace(":", "-")
        source = root / blob
        if source.stat().st_size != entry["size"] or file_hash(source) != entry["digest"][7:]:
            raise ValueError("Unexpected Ollama blob")
        (cache / blob).symlink_to(source)


@contextmanager
def isolated_ollama():
    """Run one isolated HTTP listener without inheriting proxies or provider keys."""
    binary = shutil.which("ollama")
    if not binary:
        raise RuntimeError("Ollama binary missing")
    with TemporaryDirectory(prefix="hydroshield-offline-") as temp:
        home = Path(temp)
        _link_model(home)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            origin = f"127.0.0.1:{sock.getsockname()[1]}"
        env = {
            "HOME": temp, "TMPDIR": temp, "PATH": os.defpath,
            "OLLAMA_MODELS": str(home / ".ollama/models"), "OLLAMA_HOST": origin,
            "OLLAMA_NO_CLOUD": "1", "OLLAMA_NOPRUNE": "1", "OLLAMA_NUM_PARALLEL": "1",
            "OLLAMA_KEEP_ALIVE": "0",
        }
        process = subprocess.Popen(
            [binary, "serve"], env=env, cwd=temp, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
        )
        try:
            with httpx.Client(base_url=f"http://{origin}", trust_env=False, timeout=120,
                              follow_redirects=False) as client:
                for _ in range(180):
                    if process.poll() is not None:
                        raise RuntimeError("Ollama failed to start")
                    try:
                        listing = client.get("/api/tags", timeout=1).raise_for_status().json()
                        break
                    except httpx.TransportError:
                        time.sleep(0.1)
                else:
                    raise TimeoutError("Ollama failed to answer on loopback")
                if [(x["name"], x["digest"]) for x in listing["models"]] != [(MODEL, WEIGHTS)]:
                    raise RuntimeError("Temporary server did not expose the pinned local model")
                yield client
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def allowed_lines(packet):
    """Each sentence is grounded in verified aggregates, including scope caveats."""
    a, b = packet["sensors"]
    sat = packet["satellite"]
    return [
        f"Synthetic turbidity rose from {a['value']} to {b['value']} NTU.",
        "The synthetic camera needs human review.",
        f"Brazil Sentinel-2 had {sat['valid_pixels']} usable pixels in a different basin and year.",
    ]


def ollama_proposal(packet, spec, evidence, stats):
    """Format the review instruction only. Keep source summaries deterministic."""
    excerpt, = evidence
    lines = allowed_lines(packet)
    request = {
        "task": "Set text to the exact policy below. Copy verbatim without the quotes. "
                "Set task to summary and language to en. Copy the citation to cited_chunk_ids.",
        "context": lines,
        "policy": excerpt.text, "citation": excerpt.chunk_id,
    }
    with isolated_ollama() as client:
        stats["ollama_version"] = client.get("/api/version").raise_for_status().json()["version"]
        schema = PresentationText.model_json_schema()
        schema["properties"]["text"] = {"type": "string", "enum": [excerpt.text]}
        schema["properties"]["cited_chunk_ids"]["items"] = {"type": "string", "enum": [excerpt.chunk_id]}
        body = {
            "model": MODEL, "think": False, "stream": False, "keep_alive": 0,
            "options": {"temperature": 0, "seed": 17, "num_ctx": 2048, "num_predict": 210},
            "format": schema,
            "messages": [{"role": "user", "content": json.dumps(request)}],
        }
        stats["input_sha256"] = sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        response = client.post("/api/chat", json=body).raise_for_status().json()
        if response.get("model") != MODEL or not response.get("done"):
            raise ValueError("Invalid model response")
        stats.update(prompt_tokens=response.get("prompt_eval_count"),
                     completion_tokens=response.get("eval_count"),
                     duration_ns=response.get("total_duration"))
        return PresentationText.model_validate_json(response["message"]["content"])


def vetted_formatter(packet, spec, evidence, stats, adapter):
    try:
        proposal = PresentationText.model_validate(adapter(packet, spec, evidence, stats))
        if proposal.text != evidence[0].text:
            raise ValueError("Unsupported text")
        if proposal.cited_chunk_ids != (evidence[0].chunk_id,):
            raise ValueError("Unsupported citation")
        return proposal
    except Exception as exc:
        stats["error_class"] = type(exc).__name__
        raise
