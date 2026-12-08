"""Telegram message templates (HTML parse mode; every dynamic value is escaped)."""

from __future__ import annotations

from datetime import datetime
from html import escape


def _ts(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S UTC")


def login_challenge(*, app_name: str, code: str, requested_at: datetime, expires_at: datetime,
                    device: str, ip: str, location: str | None, risk_reasons: list[str],
                    purpose: str = "login") -> str:
    title = "Login verification" if purpose == "login" else "Password reset verification"
    lines = [
        f"🔐 <b>{escape(app_name)} — {title}</b>",
        "",
        f"Your verification code: <code>{escape(code)}</code>",
        "",
        f"<b>Requested:</b> {_ts(requested_at)}",
        f"<b>Device:</b> {escape(device)}",
        f"<b>IP address:</b> {escape(ip)}",
        f"<b>Location:</b> {escape(location) if location else 'Not available'}",
        f"<b>Expires:</b> {_ts(expires_at)}",
    ]
    if risk_reasons:
        lines += ["", "⚠️ <b>Risk signals:</b> " + escape(", ".join(risk_reasons))]
    lines += [
        "",
        "⚠️ Never share this code with anyone — including anyone claiming to be "
        f"{escape(app_name)} staff. Only enter it on the {escape(app_name)} website you opened yourself.",
        "If this wasn't you, tap <b>Deny</b> and change your password.",
    ]
    return "\n".join(lines)


def challenge_resolved(app_name: str, outcome: str) -> str:
    labels = {
        "consumed": "✅ This code was used successfully.",
        "denied": "⛔ You denied this sign-in. The attempt has been blocked and flagged.",
        "superseded": "↪️ This code was replaced by a newer one.",
        "expired": "⌛ This code has expired.",
        "locked": "🔒 Too many wrong codes. This sign-in attempt was blocked.",
    }
    return f"🔐 <b>{escape(app_name)}</b>\n\n{labels.get(outcome, 'This request is closed.')}"


def link_confirmation(*, app_name: str, code: str, account_hint: str, expires_at: datetime) -> str:
    return "\n".join([
        f"🔗 <b>{escape(app_name)} — Link this Telegram account</b>",
        "",
        f"A request was made to link this Telegram account to the {escape(app_name)} "
        f"account <b>{escape(account_hint)}</b>.",
        "",
        f"Confirmation code: <code>{escape(code)}</code>",
        f"Enter it in the {escape(app_name)} linking wizard before {_ts(expires_at)}.",
        "",
        "If you did not start this, ignore this message — nothing will be linked without the code.",
    ])


def link_rejected(app_name: str) -> str:
    return (f"⚠️ <b>{escape(app_name)}</b>\n\nThis link is invalid, expired or already used. "
            "Start a new linking request from your account's security settings.")


def link_duplicate(app_name: str) -> str:
    return (f"⚠️ <b>{escape(app_name)}</b>\n\nThis Telegram account is already linked to a "
            f"{escape(app_name)} account. Unlink it there first if you want to move it.")


def welcome(app_name: str, linked: bool) -> str:
    if linked:
        return (f"👋 <b>{escape(app_name)}</b>\n\nThis Telegram account is linked. Verification "
                "codes and security alerts for your account will arrive here.")
    return (f"👋 <b>{escape(app_name)}</b>\n\nTo link this Telegram account, sign in to "
            f"{escape(app_name)}, open <i>Security → Telegram</i> and use the link shown there.")


def notification(app_name: str, title: str, body: str) -> str:
    return f"🛡 <b>{escape(app_name)} — {escape(title)}</b>\n\n{escape(body)}"


def deny_keyboard(challenge_public_id: str) -> dict:
    return {"inline_keyboard": [[{"text": "⛔ Deny — this wasn't me",
                                  "callback_data": f"deny:{challenge_public_id}"}]]}
