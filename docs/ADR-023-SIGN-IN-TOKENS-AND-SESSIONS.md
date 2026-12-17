# ADR-023: sign in with a short-lived token and a session on the server

Status: accepted for the demo, 17 December 2026

## Why

Until now a person chose a role, and a cookie kept that choice. Anyone could write that cookie by hand. The server had no session to end.

A signed token (JWT) can be checked without a database, but it is hard to take back. A session on the server can be ended at once, but each check needs a lookup. We use both: a token for ten minutes, and a session that gives out the next one.

## Decision

| | Access token | Session |
| --- | --- | --- |
| What it is | A JWT signed with HS256 | A record on the server, and a random refresh token in the browser |
| What it carries | Demo account, role, tenant, session number, start and end | The account, the start time, and a SHA-256 fingerprint of the refresh token |
| How long | 10 minutes | 1 hour without use, 8 hours at most |
| Cookie | `hydroshield_access`: HttpOnly, SameSite=Strict, Secure on HTTPS | `hydroshield_refresh`: the same, and sent to `/demo/session` only |
| Where it is kept | Nowhere on the server | Redis on the public site, memory on your computer |

- **Accounts.** There is one demo account for each role: energy and control, operator, water-quality analyst and supervisor. They have no password. Signed out, you can only look.
- **Role and tenant.** Every route reads them from the checked token. A role or tenant in a header, an address or a request body is ignored or refused. LangGraph's config, the receipts and the MCP tools get the same values. The tenant in the token must be the server's own.
- **Renewal.** Each renewal replaces the refresh token. Using an old one ends the session, because it may be stolen. There are 30 seconds of grace, so two tabs can ask at the same moment.
- **Signing out** ends the session and removes both cookies. A supervisor can sign everyone out under Technical settings, on a local start only.
- **Writes.** The browser sends cookies by itself, so a signed-in write must also name this site as its origin. Together with SameSite=Strict, this stops another site from acting for a visitor.
- **Account settings.** A display name, a language and the bell's number are kept beside the session. The key holds the tenant, the demo account and a fingerprint of the browser's own cookie, because many people share a demo account. No personal field exists, and an email address as the name is refused.
- **Answers.** 401 means nobody is signed in. 403 means the role may not do it.

## The signing secret

Both services of a site check the same token, so they need the same secret: `HYDROSHIELD_JWT_SECRET`, at least 32 characters.

- **On your computer**, `scripts/run_demo.sh` makes a new one for each start and keeps it in memory. A restart signs everyone out.
- **On a public site**, the owner sets it. Without it the site still opens, but nobody can sign in. For Vercel, run this once. It does not show the secret:

```bash
openssl rand -base64 48 | npx --yes vercel env add HYDROSHIELD_JWT_SECRET --environment production --project hydroshield-demo --sensitive
```

Deploy again afterwards. A new secret signs everyone out.

## Limits

- **This does not prove who somebody is.** Anyone can open the demo supervisor account. The receipt still holds the name that was typed.
- **An access token can't be taken back.** After signing out everywhere, open access can last up to ten minutes.
- **Nobody can sign everyone out on the public site**, because any visitor could then end the sessions of all others.
- **Redis can lose the sessions.** People then sign in again.

## Later, with real users

An identity provider, such as the utility's own OpenID Connect service, replaces the list of demo accounts. It checks the password and the second factor, and says which tenant and role a person has. The access token, the session, the cookies and the checks on each route stay as they are. Before that we would also check the session on each decision, so that signing out works at once.

## Not chosen

- **Only tokens, for hours.** A stolen one would work until it ends.
- **Only sessions.** Each request of each service would need a Redis lookup, and the free plan allows 100 commands a second.
- **Tokens in the page's storage.** Any script on the page could read them.
