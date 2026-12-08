# SentinelGate

![CI](https://github.com/Neth766/sentinelgate-telegram-mfa/actions/workflows/ci.yml/badge.svg)
![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)

**A security-focused authentication gateway that uses Telegram for second-factor verification.**

SentinelGate combines password authentication with Telegram-delivered, transaction-bound verification codes. It includes account linking, recovery codes, session controls, audit trails, and an administrator console.

![SentinelGate security overview](docs/screenshots/09-security-overview.png)

> **Project status:** SentinelGate is an educational and research project. It has not been independently audited and is not intended to be deployed as a production identity provider without further review. See the [threat model](THREAT_MODEL.md) and [security policy](SECURITY.md).
>
> **Telegram privacy:** Bot conversations are Telegram cloud chats, not end-to-end encrypted Secret Chats. Telegram can access messages sent through a bot. See [Telegram setup and limitations](TELEGRAM_SETUP.md#7-encryption-reminder).

## What it includes

- **Telegram account linking:** A short-lived, single-use deep link starts enrollment. The service binds the account to Telegram's numeric user ID, then requires confirmation in the same browser session.
- **Transaction-bound MFA:** Six-digit codes are generated with a cryptographically secure random number generator, stored as keyed MACs, and tied to the login transaction and initiating browser. Attempt limits, resend cooldowns, expiry, and atomic consumption protect each challenge.
- **Login alerts and denial:** Telegram challenges include device and network details, risk signals, and a one-tap option to deny a login.
- **Abuse controls:** Database-backed rate limits, progressive delays, and generic authentication errors help reduce brute-force attacks and account enumeration.
- **Session and recovery tools:** Users can review and revoke sessions, manage devices, and use single-use recovery codes. Password reset requires both a Telegram challenge and a recovery code.
- **Security console:** Administrators can review service metrics and audit events, inspect account security history, revoke sessions, and manage bounded runtime policy.
- **Telegram development options:** Use an in-app simulator locally without a bot token, long polling with a real bot during development, or webhooks for a publicly reachable deployment.
- **Responsive web interface:** A React and TypeScript single-page app with account and admin views, dark and light themes, and accessible form feedback.

## Quick start on Windows

### Requirements

- Python 3.11 or newer
- Node.js 20 or newer
- Git

Docker is optional; it is not needed for local development.

### Install

```powershell
Set-Location $HOME
git clone https://github.com/Neth766/sentinelgate-telegram-mfa.git sentinelgate-telegram-mfa
Set-Location "$HOME\sentinelgate-telegram-mfa"
.\scripts\setup.ps1
```

The setup script creates a Python virtual environment, installs backend and frontend dependencies, creates `backend\.env` with a fresh application secret if needed, and applies the database migrations.

On Windows, avoid cloning the project under a path containing `&`; npm scripts can misinterpret that character.

### Run the application

Open two PowerShell terminals in the project folder.

**Terminal 1 — backend API**

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.cli serve
```

**Terminal 2 — frontend**

```powershell
Set-Location frontend
npm run dev
```

Open <http://localhost:5173>. The API health check is at <http://localhost:8000/api/health>, and the interactive API documentation is at <http://localhost:8000/api/docs>.

To stop either server, press **Ctrl+C** in its terminal.

### Create an account and link Telegram

1. Select **Create account** on the website, then register and sign in.
2. For a real Telegram bot, follow [Telegram setup](TELEGRAM_SETUP.md), open the bot in Telegram, and press **Start**.
3. In SentinelGate, start the Telegram linking wizard, follow its bot link, and confirm the code shown in Telegram.

For local development without a real bot, leave `SG_TELEGRAM_MODE=dev_outbox` in `backend\.env` and use the website's **Telegram Simulator**. This mode is development-only and is refused in production.

### Optional demo data

On a fresh development database, you can create sample accounts and audit events:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.cli seed-demo
```

The command prints the generated shared password once. You can choose a password with `--password`. Demo records are marked in the database and UI. The seeded Telegram IDs work with the development simulator; they are not real Telegram accounts.

To create an administrator account instead:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.cli create-admin
```

The administrator must also link Telegram before using the admin console.

## Configuration

Application settings use the `SG_` prefix and are loaded from `backend\.env`. The setup script generates a local file from `backend\.env.example`; do not commit the generated file.

For local development without a real bot, the defaults are sufficient. To use a real bot locally, set the following values in `backend\.env` and restart the backend:

```dotenv
SG_TELEGRAM_MODE=polling
SG_TELEGRAM_BOT_TOKEN=token-from-BotFather
SG_TELEGRAM_BOT_USERNAME=your_bot_username
```

See [TELEGRAM_SETUP.md](TELEGRAM_SETUP.md) for bot creation, polling, webhook setup, and token rotation guidance.

## Running tests

**Backend**

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check app tests
```

**Frontend**

```powershell
Set-Location frontend
npm run typecheck
npm run build
npm run e2e
```

The browser tests use an isolated backend database and Vite server. By default, they use the locally installed Microsoft Edge. To use Chrome, set `PW_CHANNEL=chrome`; to use Playwright's bundled Chromium, install it with `npx playwright install chromium` and run with `PW_CHANNEL=`.

## Architecture

SentinelGate is a modular monolith: a FastAPI backend serves a React single-page application. The backend separates HTTP routes, authentication and security services, persistence, and Telegram delivery. SQLite is the local-development default; PostgreSQL is supported for deployment.

```text
backend/   FastAPI application, CLI, Alembic migrations, and pytest suite
frontend/  React, TypeScript, Vite, and Playwright browser tests
deploy/    Nginx configuration for the reference deployment
docs/      Application screenshots
scripts/   Windows setup script
```

More detail is available in [ARCHITECTURE.md](ARCHITECTURE.md), [API_DOCUMENTATION.md](API_DOCUMENTATION.md), and [THREAT_MODEL.md](THREAT_MODEL.md).

## Deployment

The Docker Compose files provide a reference stack with PostgreSQL, the API, and a static frontend:

```powershell
docker compose up --build
```

Before deploying, configure unique secrets, a public HTTPS URL, a real Telegram bot, and webhook mode. The production configuration intentionally refuses unsafe combinations. Read the [security policy](SECURITY.md), [threat model](THREAT_MODEL.md), and [Telegram deployment instructions](TELEGRAM_SETUP.md) first. Docker support is a starting point for evaluation, not a claim that the project is production-ready.

## Project documentation

- [API documentation](API_DOCUMENTATION.md)
- [Architecture](ARCHITECTURE.md)
- [Changelog](CHANGELOG.md)
- [Contributing](CONTRIBUTING.md)
- [Privacy](PRIVACY.md)
- [Roadmap](ROADMAP.md)
- [Security policy](SECURITY.md)
- [Security research](SECURITY_RESEARCH.md)
- [Telegram setup](TELEGRAM_SETUP.md)
- [Threat model](THREAT_MODEL.md)

## Author and license

Created by **Nethaniel J. Kurian**. Licensed under the Apache License, Version 2.0; see [LICENSE](LICENSE) and [NOTICE](NOTICE).
