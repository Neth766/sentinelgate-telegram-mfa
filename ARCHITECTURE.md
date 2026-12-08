# Architecture

SentinelGate is a **modular monolith**: one deployable FastAPI service with strict internal boundaries, plus a static React SPA.

## Backend modules (`backend/app/`)

| Module | Responsibility | Depends on |
|---|---|---|
| `config.py` | Typed settings (`SG_*`), production safety validation, HMAC key derivation (`derive_key(purpose)`) | — |
| `db.py`, `models.py` | SQLAlchemy 2 models, UTC datetime type, engine/session factory | config |
| `security/` | Crypto primitives (CSPRNG tokens, MACs, recovery codes), Argon2id + password policy, CSRF, log redaction, request metadata | config |
| `services/` | **Core auth logic** — sessions, login transactions & OTP challenges, linking, recovery, rate limiting, risk, policy, audit, notifications | security, models, Telegram *interface* |
| `telegram/` | Bot API transport, error classification, delivery engine, message templates, update parsing/idempotency/dispatch, long-polling worker | config, models; calls into services for link claims & Deny |
| `api/` | Thin HTTP routers: validation, auth dependencies, response shaping | services |
| `cli.py` | Operations: init-env, migrate, create-admin, seed-demo, serve, poll, webhook management | all |

### Telegram isolation
Core services only see `TelegramService.send(...)` / `best_effort(...)`. The transport is pluggable:

- `BotApiTransport` — real HTTPS calls to `api.telegram.org` (production and local polling).
- `DevOutboxTransport` — in-memory, **development only**; refused when `SG_ENVIRONMENT=production`.
- Tests inject `BotApiTransport` with an `httpx.MockTransport` fake, so the real client code path (URL building, JSON handling, error classification, token scrubbing) is exercised.

All inbound updates (webhook, polling, dev simulator) go through `telegram/updates.py::process_update`, which enforces schema validation and `update_id` idempotency before dispatch.

## Data model

```
users ─1:1─ telegram_identities (UNIQUE telegram_user_id)
  │
  ├─< sessions (token_hash, mfa_level, reauth_at, revoked_at)
  ├─< known_devices (device_hash)
  ├─< login_transactions (browser_binding_hash, purpose, status) ─< otp_challenges (code_hash, attempts, status)
  ├─< telegram_link_requests (token_hash, session_id, status, claimed_*, confirm_code_hash)
  ├─< recovery_codes (code_hash, used_at)
  ├─< notifications
  └─< audit_events (subject/actor)
telegram_deliveries (idempotency_key UNIQUE, status, error_class)
processed_updates (update_id PK)        rate_limit_counters (key, window)        throttle_states
security_settings (runtime policy overrides)        bot_state (polling offset)
```

## State machines

**Login transaction**: `pending → completed | denied | expired | cancelled | locked`
**OTP challenge**: `pending → consumed | superseded | expired | locked | denied`
**Link request**: `pending → claimed → confirmed`; or `expired | cancelled | rejected | failed`

Every transition that matters for security is a conditional `UPDATE … WHERE status = <expected>` checked by `rowcount` (compare-and-set), which is atomic on both SQLite and PostgreSQL.

## Authentication flow

```
POST /login ──► rate limit (IP) ──► throttle (identifier/device) ──► Argon2id verify
     │ fail → generic 401, progressive delay
     ▼ ok
  MFA enabled? ── no ──► enrolment session (link wizard only)
     │ yes
     ▼
  risk assessment ─► create transaction + HttpOnly pending cookie ─► issue challenge ─► Telegram sendMessage
     ▼
POST /login/verify ──► ownership (pending cookie MAC) ─► challenge ∈ transaction ─► atomic attempt++ ─► MAC compare
     ▼ ok
  CAS consume challenge + complete transaction ─► new session (fresh token) ─► device record ─► notifications
```

## Keys

`SG_SECRET_KEY` is the only root secret. Sub-keys come from `HMAC(root, "sentinelgate/v1/<purpose>")` for purposes `csrf`, `token:session`, `token:pending`, `token:link`, `token:device`, `code:otp`, `code:link-confirm`, `recovery` and `identifier`. Rotating the root invalidates sessions, pending challenges, link requests and recovery codes. This is intentional, and it is documented in SECURITY.md.

## Frontend (`frontend/src/`)

- `lib/api.ts`: fetch wrapper. Authentication lives only in HttpOnly cookies. The wrapper adds the CSRF header automatically, refreshes a stale CSRF token, and handles step-up re-auth (`reauth_required` opens a password dialog and retries).
- `lib/hooks.tsx`: auth context, data loading, theme.
- `components/`: the design system (`ui.tsx`), plus feedback (toasts, confirm and re-auth dialogs), OTP input, link wizard, recovery codes, layout and dev simulator.
- `pages/`: public (landing, login, register, verify, reset), account console, admin console.
- Route guards mirror server rules (enrolment vs full vs admin). The server remains the authority.

### Design system
Typography is IBM Plex Sans and IBM Plex Mono, bundled locally to keep the CSP `self`-only. The palette is graphite neutrals plus one cobalt accent. Status colours (ok, warn, crit) are reserved for meaning. All colours are CSS variables, so light and dark themes share every component. Radius steps are 6, 10 and 14 px on a 4 px spacing grid.

## Scaling notes
- Inbound rate limits and idempotency live in the database, so they are multi-worker safe.
- Outbound Telegram pacing is per process. Running several API workers multiplies the global send rate, so size `SG_TELEGRAM_GLOBAL_RATE_PER_SECOND` accordingly or centralise sending in a queue (roadmap).
- Run exactly one long-polling worker. Production should use webhooks.
