# Security Policy

## Privacy design (read this first)

Public Kira is **local-first by design**:

- With the default `.env`, every model endpoint is loopback/LAN. The UI shows
  a green **LOCAL ONLY** badge and no document excerpt or query ever leaves
  your network.
- If an operator points any model URL at a public/cloud host, the badge
  automatically flips to amber **CLOUD API — EXCERPTS SENT** — retrieved
  document excerpts *will* be transmitted to that provider. This is a
  deliberate, visible operator choice, never silent.
- The web server stores only what it needs: your documents (in `docs/drop/`
  or uploads), a derived index snapshot (`data/index/`), and the forms
  routing sidecar. No telemetry, no analytics, no phone-home.

## Supported versions

| Version | Supported |
|---------|-----------|
| 0.1.x   | ✅        |
| < 0.1   | ❌        |

## Reporting a vulnerability

**Please do not open a public GitHub issue for security vulnerabilities.**

Preferred: use GitHub's private reporting — open the repo's **Security** tab
and click **"Report a vulnerability"** (private vulnerability reporting).

If you prefer email, contact the maintainer via the email on their GitHub
profile.

Please include:

1. A description of the issue and its impact (e.g., can an unauthenticated
   LAN user read documents they shouldn't? can a crafted file achieve code
   execution during indexing?).
2. Steps to reproduce / a proof of concept.
3. Affected version(s) and configuration (redact any secrets).

You should receive an acknowledgment within ~7 days. We will coordinate a
fix and disclosure timeline with you.

## Scope notes for testers

- v0.1 has **no authentication** — it assumes a trusted LAN. Do not expose
  port 8095 to the internet without adding an auth reverse proxy; this is a
  known, documented limitation (see `docs/DEPLOYMENT.md` and
  `docs/ROADMAP.md`), not a vulnerability, but *unintended* exposure paths
  (e.g., SSRF, path traversal in uploads) absolutely are.
- File parsing (PDF/MD/TXT) happens server-side; parser crashes or
  memory-exhaustion vectors in `pypdf` usage are in scope.