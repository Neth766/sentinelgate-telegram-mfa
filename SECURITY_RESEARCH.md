# Security Research Notes

This document records the research that shaped SentinelGate's design. It summarises primary sources in our own words; consult the originals for authoritative text. Threat-by-threat analysis with tests lives in [THREAT_MODEL.md](THREAT_MODEL.md).

## Sources reviewed

| Source | Used for |
|---|---|
| Telegram Bot API reference (core.telegram.org/bots/api) | `setWebhook` `secret_token`, `getUpdates` offsets, `sendMessage` options (`protect_content`, inline keyboards), error codes, `retry_after` |
| Telegram deep-linking docs (core.telegram.org/bots/features#deep-linking) | `start` parameter: up to 64 chars of `A-Z a-z 0-9 _ -` |
| Telegram Login Widget docs | Evaluated and not used (see §3) |
| Telegram FAQ on cloud chats vs Secret Chats | Encryption claims |
| OWASP Authentication Cheat Sheet | Generic errors, throttling, device cookies, password storage |
| OWASP Multifactor Authentication Cheat Sheet | MFA reset, recovery codes, notifications, re-auth for MFA changes |
| OWASP Session Management Cheat Sheet | Token entropy, rotation on privilege change, cookie flags, timeouts |
| OWASP Password Storage Cheat Sheet | Argon2id parameters |
| OWASP CSRF Prevention Cheat Sheet | Signed double-submit cookie, Origin verification |
| NIST SP 800-63B-4 (2025) | Memorised secret policy (length, blocklists, no composition rules), out-of-band authenticator properties, rate limiting, binding |
| RFC 9700 (OAuth 2.0 Security BCP) | Not directly applicable (no OAuth flows); informed state/nonce binding patterns used for link tokens |

## Key findings

### 1. Telegram is a delivery channel, not a secure vault
Bot conversations are Telegram **cloud chats**: encrypted between client and Telegram servers, readable by Telegram. Bots cannot participate in Secret Chats. Therefore SentinelGate never claims end-to-end encryption, keeps codes short-lived and single-use, sends them with `protect_content=true` (discourages forwarding/saving, not a security boundary), and edits the message after use to remove the code.

### 2. Identity binding must use the numeric user id
Telegram usernames are optional, user-chosen and transferable. The numeric `from.id` in an update is stable. We bind only that id, obtained from an update we authenticated (webhook secret or our own `getUpdates` call). The browser never supplies a Telegram id.

### 3. Telegram Login Widget vs deep-link linking
The Login Widget returns a hash signed with SHA-256(bot token); verification is sound, but it requires a domain registered with BotFather, third-party JavaScript on the login page, and the result is a bearer assertion the browser carries. The deep-link flow keeps all identity data server-to-server (Telegram → our webhook), works on localhost via long polling, and lets us bind the claim to a server-side, session-owned transaction. We added a confirmation code delivered to the claiming chat so a leaked link cannot bind an attacker's Telegram without access to the victim's session.

### 4. Webhook authenticity
Telegram sends the configured `secret_token` in the `X-Telegram-Bot-Api-Secret-Token` header. Without it, anyone who learns the webhook URL could inject updates (e.g. claim link tokens they brute-force, or fake Deny callbacks). We compare it in constant time, cap body size while streaming, validate structure strictly, and record `update_id`s to ignore Telegram's retries.

### 5. Bots cannot message users first
A bot can only message a user who has started it. Linking via `/start` guarantees this at enrolment; if the user later blocks the bot, `sendMessage` returns 403 *"bot was blocked by the user"*. We classify that as `blocked`, show actionable UI ("open the bot and press Start"), and keep recovery codes as a fallback.

### 6. Rate limits and retries
The Bot API returns 429 with `parameters.retry_after`. Documented guidance is roughly one message per second per chat and ~30 per second overall. We pace outbound messages per chat and globally, retry transient failures with bounded backoff, and never retry non-retryable errors (blocked/invalid/unauthorised).

### 7. OTP storage and verification
OTPs are low-entropy, so a plain hash is brute-forceable from a dump. We store `HMAC(K_otp, challenge_id ‖ code)` with a key derived from a server secret, which also binds the code to its challenge. Verification and consumption use conditional UPDATEs so concurrent requests cannot double-spend a code or exceed attempt limits.

### 8. NIST SP 800-63B-4 alignment (informative, not a compliance claim)
- Passwords: minimum length (we use 12 with MFA), maximum ≥64 (128), no composition rules, Unicode allowed with normalisation, blocklist of common/context-specific values, no periodic rotation.
- Out-of-band/OTP: ≥6 digits from an approved RNG, short validity, single use, rate limiting of failed attempts, authenticator binding requires an authenticated session and proof of possession.
- Telegram-delivered OTPs are **not phishing-resistant**; SentinelGate is not an AAL3 solution.

### 9. MFA recovery and reset
OWASP highlights MFA reset as the most common bypass. SentinelGate: recovery codes (single use, MAC-stored), re-authentication for MFA changes, notifications on every factor change, password reset requires two independent factors, admin actions require re-auth + reason and cannot authenticate as a user.

## Weakness catalogue → where addressed

| Weakness | Threat ID |
|---|---|
| Telegram username spoofing | T-LINK-1 |
| Incorrect user identity binding | T-LINK-1, T-LINK-2 |
| Account-linking attacks | T-LINK-2…6 |
| Stolen bot tokens | T-TG-3 |
| OTP interception | T-TG-1, T-TG-2, T-OTP-9 |
| OTP replay | T-OTP-3, T-OTP-4 |
| Brute-force attacks | T-OTP-2, T-AUTH-1, T-REC-1 |
| Telegram account compromise | T-TG-2 |
| Malicious webhook requests | T-TG-4 |
| Duplicate webhook processing | T-TG-5 |
| OTP resend abuse | T-TG-7 |
| Telegram API outages | T-TG-6 |
| Weak recovery workflows | T-REC-1…5 |
| Session hijacking | T-SESS-1, T-SESS-2 |
| Authentication downgrade | T-AUTH-4 |
| Sensitive information in logs | T-DATA-1 |

## Open questions / future research
- Passkeys (WebAuthn) as a phishing-resistant primary or second factor.
- Number-matching / approve-in-Telegram flows (reduces code typing, still phishable via relay).
- Breached-password checks via k-anonymity range queries.
- Signed, append-only audit log export (hash chaining) for tamper evidence beyond database access controls.
