# SentinelGate Threat Model

Status: living document · Scope: v0.1.0 · Method: STRIDE-style asset/actor analysis with per-threat mitigations, tests, and residual risk.

> SentinelGate has **not** been independently audited. This document records design intent and the automated evidence behind it; it is not a claim of security or compliance.

## 1. System overview

```
Browser (React SPA) ──HTTPS + HttpOnly cookies + CSRF──▶ FastAPI (modular monolith) ──▶ SQLite / PostgreSQL
                                                             │
                                                             ├──▶ Telegram Bot API (HTTPS, bot token)  [outbound: sendMessage, editMessageText…]
Telegram servers ──HTTPS webhook + secret token header──────┘   [inbound: /start <token>, Deny callback]
```

### Assets
| Asset | Why it matters |
|---|---|
| Passwords (Argon2id hashes) | Primary factor |
| Telegram identity binding (numeric user id ↔ account) | Controls where second-factor codes go |
| OTP challenges, link tokens, link confirmation codes | Short-lived authenticators |
| Recovery codes | Fallback authenticator; part of password reset |
| Session tokens | Bearer credentials for authenticated access |
| Bot token, webhook secret, `SG_SECRET_KEY` | Infrastructure secrets |
| Audit log | Detection and forensics |

### Actors
- **Remote attacker** — knows/guesses usernames, may hold leaked passwords (credential stuffing).
- **Phisher** — operates a look-alike site and relays credentials/codes in real time.
- **Telegram-side attacker** — has compromised the victim's Telegram account or device.
- **Malicious registered user** — attempts to bind someone else's Telegram or abuse linking.
- **Network attacker** — can send arbitrary HTTP requests to the webhook endpoint.
- **Insider/administrator** — legitimate admin acting maliciously or being socially engineered.
- **Infrastructure attacker** — obtains a database dump or log files.

### Trust boundaries
1. Browser ↔ API (untrusted client input; cookies; CSRF).
2. Telegram ↔ webhook (authenticated only by the secret-token header + HTTPS).
3. API ↔ Telegram Bot API (bot token; Telegram is an external party).
4. Application ↔ database/logs (at-rest exposure).

## 2. Threats, mitigations, evidence

Each entry: **scenario → root cause → impact → mitigation → automated test → residual risk.** Test references are `backend/tests/<file>::<test>` or `frontend/e2e/sentinelgate.spec.ts`.

### Linking (T-LINK)

**T-LINK-1 Username spoofing / wrong identity binding**
- Scenario: attacker sets their Telegram @username to the victim's former username, or the app trusts a username typed in the browser.
- Root cause: usernames are mutable and user-controlled.
- Impact: codes delivered to attacker; full 2FA bypass.
- Mitigation: bind **only** the immutable numeric `from.id` from an authenticated Bot API update; usernames stored for display only. The browser never supplies an id.
- Tests: `test_linking.py::test_link_flow_binds_numeric_id_and_upgrades_session`, `::test_browser_cannot_supply_telegram_id`.
- Residual: none for this vector.

**T-LINK-2 Leaked/forwarded link token claimed by attacker**
- Scenario: victim's deep link (`t.me/bot?start=TOKEN`) leaks (screenshot, shoulder-surfing, malware); attacker opens it with their own Telegram.
- Root cause: bearer token in a URL.
- Impact: attacker's Telegram bound to victim account.
- Mitigation: token claim alone links nothing. The claim moves the request to `claimed` and the bot sends a confirmation code **to the claiming chat**; confirmation must happen in the *same web session* that created the request (`user_id` + `session_id` ownership). The wizard shows the claimant's name and ID hint and offers "Not me". Tokens are 256-bit, single-use, 10-minute TTL, stored as HMAC.
- Tests: `::test_confirmation_requires_same_session`, `::test_replayed_link_token_cannot_be_claimed_twice`, `::test_link_status_shows_claimant_for_user_verification`.
- Residual: if the attacker controls the victim's browser session *and* their own Telegram, they can link — but then they already control the session.

**T-LINK-3 Fake / guessed / expired / replayed link tokens**
- Mitigation: CSPRNG tokens, strict format check, HMAC lookup, compare-and-set state transitions (`pending → claimed → confirmed`), expiry enforced on every read.
- Tests: `::test_fake_linking_token_rejected`, `::test_expired_link_token`, `::test_link_token_single_use_after_confirmation`.

**T-LINK-4 Duplicate identity (one Telegram account on many SentinelGate accounts)**
- Impact: ambiguous binding; one Telegram compromise affects multiple accounts; account-linking confusion attacks.
- Mitigation: `UNIQUE(telegram_user_id)`; checked at claim and again at confirm (race-safe via the constraint).
- Test: `::test_duplicate_telegram_identity_rejected`.

**T-LINK-5 Unauthorised relinking / unlinking**
- Mitigation: linking when already linked → 409; unlink requires a full session **and** re-authentication within 10 minutes; unauthenticated requests cannot start/confirm/unlink; old chat is notified; other sessions revoked.
- Tests: `::test_relinking_requires_unlink_with_reauth`, `::test_unlink_notifies_old_chat`, `test_recovery.py::test_unauthenticated_cannot_replace_telegram`.

**T-LINK-6 Trust-on-first-use (TOFU) at enrolment**
- Scenario: attacker who knows a password for an account that has *not yet* linked Telegram signs in (enrolment session) and links their own Telegram.
- Mitigation: enrolment sessions are restricted to the linking wizard, short-lived (30 min); registration proceeds straight into linking; administrators see "Not linked" accounts.
- Residual: **inherent** to any first-factor-then-enrol design. Deployments requiring stronger assurance should pre-provision accounts or verify email before enrolment (roadmap).

### OTP challenges (T-OTP)

**T-OTP-1 Prediction** — codes from `secrets.randbelow` (OS CSPRNG); never timestamps/ids. Test: `test_properties.py::test_otp_distribution_is_not_degenerate`.

**T-OTP-2 Brute force** — 6 digits; ≤5 attempts per challenge (atomic counter); ≤3 resends per transaction; per-account hourly OTP failure ceiling that locks the transaction and raises a critical event; per-IP verify limit. Worst-case guess probability per transaction ≈ 20/10⁶. Tests: `test_login_mfa.py::test_wrong_otp_reports_remaining_attempts_and_locks`.

**T-OTP-3 Replay / reuse** — status compare-and-set `pending → consumed`; transaction `pending → completed` in the same DB transaction. Tests: `::test_otp_cannot_be_reused`, `::test_concurrent_otp_submissions_only_one_wins` (6 concurrent threads, exactly one success).

**T-OTP-4 Cross-transaction use** — challenge must belong to the transaction; MAC binds code to challenge id. Test: `::test_otp_from_other_transaction_is_rejected`.

**T-OTP-5 Stolen transaction id** — transaction is bound to the initiating browser via an HttpOnly `sg_pending` cookie (stored as HMAC). Test: `::test_transaction_bound_to_initiating_browser`.

**T-OTP-6 Expiry** — challenge TTL 5 min (≤ transaction TTL 10 min), enforced in the conditional UPDATE. Tests: `::test_otp_expiration`, `::test_transaction_expiration`.

**T-OTP-7 Stale codes** — a new challenge supersedes all pending ones; the old Telegram message is edited to remove the code. Test: `::test_resend_cooldown_limit_and_supersede`.

**T-OTP-8 Database dump** — OTPs stored as HMAC-SHA256(derived key, challenge_id:code); without the server key a dump cannot verify guesses. Test: `::test_otp_values_never_persisted_or_logged`.

**T-OTP-9 Real-time phishing relay (AitM)** — *Not fully mitigated.* OTPs over any channel are phishable. Partial mitigations: the Telegram message shows device, IP and risk signals and a warning; one-tap **Deny**; code bound to the originating browser (a relay must proxy the victim's session, which it can). Residual: **high** for targeted phishing. Phishing-resistant authenticators (WebAuthn/passkeys) are on the roadmap.

### Telegram channel (T-TG)

**T-TG-1 Telegram is not end-to-end encrypted for bots** — bot chats are cloud chats (client-server encryption); Telegram can read them. We never claim E2E. Codes are short-lived and single-use; messages use `protect_content` and are edited after use. Residual: Telegram (or anyone compromising Telegram infrastructure) can see codes within their lifetime.

**T-TG-2 Victim's Telegram account compromised** — attacker receives codes. Requires the password too. Detection: login/new-device notifications in-app; risk signals. Residual: password + Telegram compromise = account compromise.

**T-TG-3 Stolen bot token** — attacker can read updates (if they poll) and send messages as the bot (phishing from a trusted sender). Mitigations: token only in server env, `SecretStr`, scrubbed from exceptions and logs (httpx logging suppressed; regex redaction), `repr` redacted; rotation procedure in `TELEGRAM_SETUP.md`. Tests: `test_telegram_delivery.py::test_bot_token_never_in_errors_or_logs`, `test_properties.py::test_bot_tokens_always_redacted`. Residual: a stolen token allows impersonating the bot until rotated.

**T-TG-4 Forged webhook requests** — webhook requires `X-Telegram-Bot-Api-Secret-Token` (constant-time compare), 404 outside webhook mode, body size limit (64 KiB, enforced while streaming), strict schema validation, private-chat + sender==chat checks, Deny callbacks only honoured from the linked numeric id. Tests: `test_webhook.py::*`, `test_login_mfa.py::test_deny_from_other_telegram_user_is_ignored`.

**T-TG-5 Duplicate update processing** (Telegram retries, polling overlap) — `processed_updates` ledger keyed by `update_id`, inserted before dispatch. Test: `test_webhook.py::test_duplicate_update_processed_once`.

**T-TG-6 Outage / blocked bot** — delivery errors classified (`blocked`, `rate_limited`, `transient`, `unauthorized`, `invalid_request`); bounded retries with backoff honouring `retry_after`; failures persisted, audited and returned to the UI; recovery codes remain available; identity marked `blocked`/`failing`. No session is issued on delivery failure. Tests: `test_telegram_delivery.py::*`.

**T-TG-7 Resend abuse (cost/spam)** — 30 s cooldown, 3 resends per transaction, 10 per user per hour, outbound per-chat and global pacing. Test: `test_login_mfa.py::test_resend_cooldown_limit_and_supersede`.

### Authentication & sessions (T-AUTH / T-SESS)

**T-AUTH-1 Credential stuffing / brute force** — per-IP fixed-window limits; per-identifier progressive delay (exponential, capped at 15 min) that applies identically to non-existent accounts. Test: `test_login_mfa.py::test_progressive_delay_after_password_failures`.

**T-AUTH-2 Lockout DoS** — no hard lockouts; devices that previously completed MFA use a separate throttle key (OWASP device-cookie pattern). Test: `::test_trusted_device_not_locked_out_by_attacker`. Residual: users on new devices can still be slowed by an attacker targeting their identifier.

**T-AUTH-3 Account enumeration** — identical 401 body for unknown user vs wrong password; Argon2 verification against a dummy hash for unknown users; identical password-reset responses. Tests: `::test_unknown_user_and_wrong_password_are_indistinguishable`, `test_recovery.py::test_password_reset_does_not_reveal_accounts`. Residual: **registration** reveals taken usernames/emails (rate-limited); a trusted-device holder sees different throttling.

**T-AUTH-4 Authentication downgrade** — no endpoint issues a full session without the second factor once MFA is enabled; enrolment sessions are scoped to linking only; admin endpoints require a full session. Tests: `test_login_mfa.py::test_successful_login_with_telegram_otp` (no session between steps), `test_registration.py::test_successful_registration_creates_enrollment_session`, `test_admin.py::test_admin_requires_mfa_session`.

**T-SESS-1 Session fixation** — fresh 256-bit token on every privilege change; pre-existing cookies ignored. Test: `test_login_mfa.py::test_session_rotation_prevents_fixation`.

**T-SESS-2 Session hijacking** — HttpOnly, SameSite=Lax, Secure + `__Host-` prefix in production; server-side store (HMAC of token); idle (30 min) and absolute (12 h) timeouts; user/admin revocation; password change revokes others. Tests: `test_sessions_csrf.py::*`. Residual: malware on the user's device can steal live cookies.

**T-SESS-3 CSRF** — signed double-submit token in `X-CSRF-Token`, Origin allow-list, SameSite cookies; only the webhook is exempt (authenticated by secret). Tests: `test_sessions_csrf.py::test_csrf_token_required`, `::test_forged_csrf_token_rejected`, `::test_cross_origin_rejected`.

### Recovery (T-REC)

**T-REC-1 Recovery code guessing** — ~49-bit codes, MAC-stored, 5 attempts per transaction and 10 per user per hour, transaction locked on excess. Test: `test_recovery.py::test_recovery_attempts_limited`.
**T-REC-2 Code reuse** — compare-and-set `used_at`. Test: `::test_recovery_code_login_single_use`.
**T-REC-3 Telegram-only password reset** — reset requires Telegram OTP **and** a recovery code; neither alone suffices; all sessions revoked; critical audit. Test: `::test_password_reset_requires_telegram_and_recovery_code`.
**T-REC-4 Cross-purpose code use** — a login OTP cannot complete a reset (purpose-bound transactions). Test: `::test_login_otp_cannot_be_used_for_reset`.
**T-REC-5 Admin backdoor** — none exists. Admin unlink removes the binding, revokes sessions and recovery codes, and requires admin re-auth + written reason; it does not authenticate anyone. Test: `test_admin.py::test_admin_unlink_requires_reauth_reason_and_audits`. Residual: social engineering of an admin into unlinking + a known password ⇒ attacker can enrol. Organisations must define identity-verification procedures for unlink requests.

### Data exposure (T-DATA)

**T-DATA-1 Secrets in logs/dashboards** — root-logger redaction filter, sanitised audit details (sensitive keys dropped), no OTP/recovery/token values ever passed to logging, admin APIs never return secrets. Tests: `test_admin.py::test_audit_records_contain_no_secrets`, `test_properties.py::test_sanitize_drops_sensitive_keys`.
**T-DATA-2 Database failure** — operational errors return a generic 503 without internals. Test: `test_infra.py::test_database_outage_returns_503`.
**T-DATA-3 Unsafe production config** — startup refuses production with dev outbox, missing token/secrets, insecure cookies or non-HTTPS public URL. Test: `test_infra.py::test_config_refuses_unsafe_production`.

## 3. Residual risk summary

| Risk | Level | Notes |
|---|---|---|
| Real-time phishing relay of OTP | High | Inherent to OTP; add WebAuthn |
| Telegram account/device compromise + password leak | Medium | Notifications aid detection |
| Telegram provider can read bot messages | Medium | Short-lived, single-use codes |
| TOFU at enrolment | Medium | Pre-provisioning / email verification on roadmap |
| Admin social engineering (unlink) | Medium | Process control + audit |
| Registration enumeration | Low | Rate-limited |
| Single-node in-process outbound pacing | Low | DB-backed inbound limits are multi-worker safe |
