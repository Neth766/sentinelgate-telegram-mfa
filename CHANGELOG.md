# Changelog

All notable changes are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [0.1.0] — 2026-12-06
### Added
- Registration, Argon2id password authentication, NIST-aligned password policy.
- Secure Telegram linking: deep-link token, binding by numeric ID, confirmation code, duplicate-identity prevention, audited unlink with re-auth.
- Transaction-bound Telegram OTP challenges: MAC storage, attempt limits, resend cooldown, atomic consumption, Deny button.
- Telegram delivery engine with retries, error classification, idempotency and pacing. Webhook with secret token, long polling, dev-only simulator.
- Recovery codes, two-factor password reset, step-up re-authentication.
- Server-side sessions with rotation, timeouts, device inventory and revocation.
- DB-backed rate limiting and progressive delays. Risk signals and notifications.
- Admin console: metrics, charts, audit explorer, user security profiles, runtime policy, health.
- 97 backend tests (pytest + Hypothesis), 11 Playwright E2E tests, CI, CodeQL, Dependabot and SBOM.
