## What & why

<!-- Describe the change and the motivation. Link related issues. -->

Closes #

## How was it tested?

- [ ] Server boots; `/health`, `/api/docs`, `/` return 200
- [ ] `python -m compileall -q backend eval` passes
- [ ] `node --check frontend/app.js` passes
- [ ] Manual smoke test (upload → ask → citation opens) — describe below
- [ ] `eval/run_eval.py` run (note score changes if relevant)

## Privacy & safety checklist

- [ ] No new outbound network calls unless opt-in and reflected in
      `privacy_mode` / the UI badge
- [ ] No secrets, tokens, or personal data committed (check `.env` is ignored)
- [ ] Citation & refusal contract preserved (if retrieval/prompt code touched)

## Docs

- [ ] `docs/` and/or user guides updated where behavior changed
- [ ] `CHANGELOG.md` updated under "Unreleased"

## Notes for reviewers

<!-- Anything risky, novel, or worth a second pair of eyes? -->