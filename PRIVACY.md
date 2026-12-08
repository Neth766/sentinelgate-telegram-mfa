# Privacy

This page describes the data a SentinelGate deployment processes. Operators are the data controllers, and they must publish their own privacy notice.

## Data stored
| Data | Purpose | Retention (default) |
|---|---|---|
| Username, email, display name | Account identification | Until account deletion |
| Argon2id password hash | Authentication | Until changed |
| Telegram numeric user ID, chat ID, display name, @username | Second-factor delivery and identity binding | Until unlinked |
| Session records: IP, user agent, timestamps | Session management and user visibility | Until expiry or revocation (rows remain for audit) |
| Known devices: random device-cookie MAC, label, last IP | Risk signals and new-device notifications | Until forgotten by user |
| Audit events: type, IP, user agent, sanitised details | Security monitoring | Operator-defined (no automatic purge yet) |
| Notifications | User security alerts | Operator-defined |
| Telegram delivery records (metadata only; **no message content**) | Delivery monitoring | Operator-defined |

## Data **not** stored
- Plaintext passwords, OTPs, link tokens, recovery codes or session tokens. Only keyed MACs or Argon2id hashes are kept.
- Telegram message content. The dev-only simulator keeps an in-memory copy that is lost on restart.
- Precise geolocation. Only a country code is used, and only from a trusted edge header if the operator configures one.

## Third parties
Telegram receives the content of messages sent to users: verification codes, device and IP information, and alerts. Telegram's own privacy policy applies. No analytics or tracking scripts are included, and fonts are self-hosted.

## Browser storage
Authentication state uses HttpOnly cookies only. `localStorage` holds the theme preference. `sessionStorage` holds the current login transaction ID (not a secret) and, in development, the simulator's Telegram user ID.

## User rights
Users can view their sessions, devices, activity and notifications, revoke sessions, forget devices and unlink Telegram. Self-service account deletion and data export are on the [roadmap](ROADMAP.md). Until then, operators handle such requests.
