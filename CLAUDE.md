# AI Mantra: working rules for Claude Code

AI Mantra (working name; slug `aimantra`) turns trending topics into researched, approved short videos and publishes them to YouTube, Instagram and Facebook. Phase 1 is one small team (two or more people, with Owner, Editor and Reviewer roles) and one channel.

## Source of truth
- `docs/` is the specification. Start with `docs/README.md`. The feature currently being built is defined in `docs/05-build-playbook.md`; its acceptance criteria are in `docs/02-product-spec-phase1.md`.
- If the code and the docs disagree, or the docs leave a key decision open, stop and ask. Don't invent the answer.
- Record significant decisions in `docs/07-decisions.md`.

## How to work
1. Work on one feature (F-number) at a time, on branch `feat/Fnn-short-name`. Don't start the next feature.
2. Before editing: read the relevant docs and code, then reply with your understanding, the files you will change, risks, and any question. Wait for approval.
3. Run any spike the playbook lists for the feature first, and report the results before building.
4. Small commits, Conventional Commit messages referencing the feature (`feat(F04): …`).
5. Add tests for new behaviour. Never claim a test passed unless you ran it; show the output.
6. Finish with a report: files changed, commands run and results, how to try it, known limitations, and the definition-of-done checklist from `docs/04-devops-and-release.md` §9.

## Architecture rules
- Stack: FastAPI + SQLAlchemy 2 + Alembic + procrastinate (Postgres job queue) in `apps/api`; Next.js + TypeScript in `apps/web`; Remotion in `apps/renderer`. No Redis, Celery, Kubernetes or microservices in Phase 1.
- Modular monolith: each domain folder owns its models, services and routes; route handlers stay thin.
- LLM, voice, speech-to-text, image, storage and publishing providers stay behind the interfaces in `docs/03-technical-spec.md`. Default models: `claude-opus-5-5` for research and scripts, `claude-haiku-5-5` for bulk scoring and screening.
- Schema changes go through Alembic migrations, additive first. Never reset or drop data silently.
- Content versions, approvals, the cost ledger and audit events are immutable or append-only.
- Every paid API call writes a `cost_entries` row (₹, at the configured exchange rate).
- Safety checks can't be bypassed by config; a missing or failed check means "review", never "pass".
- Nothing is published without an approval tied to the exact render hash, given by someone other than the author while the approval rule is on.
- Every endpoint except health checks requires a signed-in user and checks their role in the API layer. Record the acting user on versions, approvals, uploads, cost entries and audit events.

## Hygiene
- Secrets only in `.env` (git-ignored); keep `.env.example` current. Never log tokens or keys.
- Bind services to `127.0.0.1`; teammates reach studio only through the private tunnel (`docs/04-devops-and-release.md` §1). Never open a public port.
- Tests use fixtures and fake providers; no live network or paid calls in `make test`.
- All money is shown in INR (₹).
- Use the `Makefile` targets rather than ad-hoc commands, and add a target if one is missing.
