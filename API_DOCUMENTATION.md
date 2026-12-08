# API Documentation

Base path: `/api`. All bodies are JSON. Development serves interactive OpenAPI docs at `/api/docs`; production disables them.

## Conventions
- **Auth:** the `sg_session` cookie (HttpOnly; `__Host-sg_session` in production). It is never placed in a header or in storage.
- **CSRF:** every `POST`, `PUT`, `PATCH` and `DELETE` must send `X-CSRF-Token` equal to the `sg_csrf` cookie, which you get from `GET /api/auth/csrf`. Cross-origin `Origin` headers are rejected.
- **Errors:** `{"error": {"code": "…", "message": "…", "fields"?: {…}, "retry_after"?: n, "attempts_remaining"?: n}}`. A 429 response carries a `Retry-After` header.
- **Session levels:** `enrollment` sessions can only use the Telegram linking endpoints, `/auth/me`, `/auth/reauth` and `/auth/logout`. `telegram`, `recovery_code` and `password` sessions are full sessions. Admin endpoints need a full session plus the `admin` role.
- **Step-up:** an endpoint marked 🔐 returns `403 reauth_required` unless `POST /auth/reauth` succeeded within the last 10 minutes. A fresh sign-in counts as a re-auth.

## Auth — `/api/auth`
| Method | Path | Session | Description |
|---|---|---|---|
| GET | `/csrf` | — | Issue/refresh CSRF token |
| GET | `/config` | — | Public config (app name, telegram mode, dev tools flag) |
| POST | `/register` | — | `{username, email, password, display_name?}` → 201, enrolment session |
| POST | `/login` | — | `{identifier, password}` → `mfa_required` (+transaction, sets `sg_pending`) \| `enrollment_required` |
| GET | `/login/transaction/{id}` | pending cookie | Transaction/challenge state (polling; reflects Deny) |
| POST | `/login/verify` | pending cookie | `{transaction_id, challenge_id, code}` → session |
| POST | `/login/resend` | pending cookie | `{transaction_id}` → new challenge (cooldown/limits) |
| POST | `/login/recovery` | pending cookie | `{transaction_id, recovery_code}` → session (`recovery_code` level) |
| POST | `/login/cancel` | pending cookie | Cancel the transaction |
| POST | `/logout` | any | Revoke current session |
| GET | `/me` | any | User + session info |
| POST | `/reauth` | any | `{password}` → refresh step-up window |
| POST | `/password/change` | full | `{current_password, new_password}`; revokes other sessions; rotates token |
| POST | `/password/reset/start` | — | `{identifier}` → generic response with ids (always same shape) |
| POST | `/password/reset/complete` | pending cookie | `{transaction_id, challenge_id, code, recovery_code, new_password}` |

## Telegram — `/api/telegram`
| Method | Path | Session | Description |
|---|---|---|---|
| POST | `/link/start` | enrolment/full | → `{link_id, deep_link, start_parameter, expires_at, bot_username}` |
| GET | `/link/{id}` | same session | Status: `pending/claimed/confirmed/expired/…` with the claimant's display info |
| POST | `/link/{id}/confirm` | same session | `{code}` → binds identity, returns 10 recovery codes **once**, rotates the session |
| POST | `/link/{id}/cancel` | same session | Cancel |
| DELETE | `/link` | full 🔐 | Unlink; disables MFA, clears recovery codes, revokes other sessions |
| POST | `/webhook` | Telegram secret header | Bot updates (webhook mode only; CSRF-exempt) |

## Account — `/api/account` (full session)
| Method | Path | Description |
|---|---|---|
| GET | `/overview` | Posture score, checks, Telegram, counts |
| GET | `/sessions` · DELETE `/sessions/{id}` · POST `/sessions/revoke-others` | Session management |
| GET | `/devices` · DELETE `/devices/{id}` | Known devices |
| GET | `/activity?page&page_size&outcome` | The user's own audit events |
| GET | `/notifications?unread_only&limit` · POST `/notifications/{id}/read` · POST `/notifications/read-all` | Notifications |
| GET | `/recovery-codes` · POST `/recovery-codes/regenerate` 🔐 | Recovery codes |
| POST | `/test-notification` | Send a Telegram test message (3 per 10 min) |

## Admin — `/api/admin` (admin, full session)
| Method | Path | Description |
|---|---|---|
| GET | `/overview?days&include_demo` | Metrics, daily series, recent warnings |
| GET | `/events?q&severity&outcome&event_type&user&page&page_size&include_demo` | Audit search |
| GET | `/users?q&status&page` · GET `/users/{id}` | Users and security profile |
| POST | `/users/{id}/sessions/revoke-all` 🔐 | `{reason}` |
| DELETE | `/sessions/{id}` 🔐 | Revoke one session |
| POST | `/users/{id}/telegram/unlink` 🔐 | `{reason}`, notifies user, revokes sessions |
| POST | `/users/{id}/disable` · `/enable` 🔐 | `{reason}` |
| GET | `/settings` · PUT `/settings` 🔐 | Runtime policy `{changes:{key:int}}` within bounds |
| GET | `/health?refresh` | DB, Bot API, webhook/poller, delivery stats |

## Development only — `/api/dev`
Mounted only when `SG_TELEGRAM_MODE=dev_outbox` and the environment is not production. `GET /outbox`, `POST /telegram/message`, `POST /telegram/callback`, `POST /telegram/fail-next`.

## Example (PowerShell)
```powershell
$s = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$csrf = (Invoke-RestMethod http://localhost:8000/api/auth/csrf -WebSession $s).csrf_token
Invoke-RestMethod http://localhost:8000/api/auth/login -Method Post -WebSession $s -ContentType application/json `
  -Headers @{ "X-CSRF-Token" = $csrf } -Body '{"identifier":"alice","password":"…"}'
```
