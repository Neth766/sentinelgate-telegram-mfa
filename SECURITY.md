# Security Policy

## Supported versions
| Version | Supported |
|---|---|
| 0.1.x | ✅ |

## Reporting a vulnerability
**Please do not open public issues for security problems.**

Use GitHub's **private vulnerability reporting** (Security tab → *Report a vulnerability*) on this repository. Include:
- affected version/commit and configuration (mode, database),
- reproduction steps or proof of concept,
- impact assessment.

We aim to acknowledge within 5 working days and to agree on a disclosure timeline (default 90 days). Please give us a reasonable chance to fix issues before you disclose them.

## Safe harbour
Good-faith research on **your own deployment** is welcome. Do not test against deployments you do not own, against real Telegram accounts of others, or in ways that degrade service. Never include real bot tokens or personal data in reports.

## Scope notes
Known limitations are documented in [THREAT_MODEL.md](THREAT_MODEL.md#3-residual-risk-summary), for example that Telegram OTPs are phishable and that Telegram bot chats are not end-to-end encrypted. Reports that only restate a documented limitation are still welcome if they show a practical improvement.

## Operator checklist
- `SG_ENVIRONMENT=production` (the app refuses unsafe settings), HTTPS only, `SG_COOKIE_SECURE=true`.
- Unique random `SG_SECRET_KEY` (≥32 chars) and webhook secret, stored in a secret manager. Never commit `.env`.
- PostgreSQL with least-privilege credentials, plus backups that are encrypted at rest.
- Set `SG_TRUST_PROXY_HEADERS=true` only behind a proxy that overwrites `X-Forwarded-For`.
- Enable GitHub secret scanning and push protection. Follow the bot-token rotation steps in [TELEGRAM_SETUP.md](TELEGRAM_SETUP.md#5-bot-token-rotation) after any exposure.
- Rotating `SG_SECRET_KEY` invalidates sessions, pending challenges and recovery codes, so users must regenerate their recovery codes afterwards.
- Review warning and critical audit events regularly.

## Secret scanning guidance
- `.gitignore` excludes `.env`, databases and logs.
- Turn on **Secret scanning** and **Push protection** in the repository's settings. Telegram bot tokens are a supported pattern.
- Locally, consider `gitleaks detect` before pushing.
