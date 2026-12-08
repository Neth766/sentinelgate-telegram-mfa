# Roadmap

Items are ordered roughly by security value. Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Next
- **WebAuthn / passkeys** as a phishing-resistant factor (addresses T-OTP-9).
- Email verification before Telegram enrolment, to reduce the TOFU risk (T-LINK-6).
- Breached-password check through k-anonymity range queries.
- Self-service account deletion and data export.
- Audit-log retention policies and a tamper-evident hash-chained export.

## Later
- Approve-in-Telegram (number matching) as an alternative to typing codes.
- Centralised outbound queue for multi-instance Telegram pacing.
- Admin roles with finer-grained permissions, and a two-person rule for admin unlink.
- OpenID Connect provider mode, so SentinelGate can front other apps.
- Internationalisation.

## Not planned
- SMS delivery. It is weaker than the existing channel, and NIST restricts it.
- Hidden administrator bypasses of any kind.
