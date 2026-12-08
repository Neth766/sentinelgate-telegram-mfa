# Contributing

Thanks for helping improve SentinelGate!

## Development setup
See the [README quick start](README.md#quick-start-windows-powershell). On macOS and Linux, use `python3 -m venv .venv` and `.venv/bin/python` instead.

## Before opening a PR
```powershell
cd backend; .\.venv\Scripts\python -m ruff check app tests; .\.venv\Scripts\python -m pytest
```
```powershell
cd frontend; npm run typecheck; npm run build; npx playwright test
```

## Guidelines
- **Security first.** Any change to authentication, sessions, linking, recovery or Telegram handling must update [THREAT_MODEL.md](THREAT_MODEL.md) and add tests for the attack it prevents.
- Never log, persist or return secrets: OTPs, tokens, recovery codes or passwords.
- Keep Telegram I/O inside `app/telegram/`. Core services must stay testable without network access.
- State transitions use compare-and-set `UPDATE … WHERE status = …`.
- Schema changes need an Alembic migration: `alembic revision --autogenerate -m "…"`. Review the generated file.
- UI: reuse `components/ui.tsx`. Every control must do something real, every form needs accessible labels and errors, and support both themes.
- Don't add placeholder security features or fake data that isn't clearly labelled.
- Keep PRs focused, and use [Conventional Commits](https://www.conventionalcommits.org/) for messages.

## Reporting security issues
See [SECURITY.md](SECURITY.md). Never use public issues for security problems.
