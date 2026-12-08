const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

export function relTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const diff = (new Date(iso).getTime() - Date.now()) / 1000;
  const abs = Math.abs(diff);
  if (abs < 45) return "just now";
  if (abs < 3600) return rtf.format(Math.round(diff / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(diff / 3600), "hour");
  if (abs < 86400 * 30) return rtf.format(Math.round(diff / 86400), "day");
  return new Date(iso).toLocaleDateString();
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(undefined, {
    year: "numeric", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit",
  });
}

/** Human-friendly label for an audit event type. */
const LABELS: Record<string, string> = {
  "account.registered": "Account created",
  "account.password_changed": "Password changed",
  "account.password_change_failed": "Password change failed",
  "account.password_reset": "Password reset",
  "account.device_forgotten": "Device forgotten",
  "account.otp_lockout": "Verification lockout",
  "login.success": "Signed in",
  "login.password_failed": "Wrong password",
  "login.password_verified": "Password verified",
  "login.otp_failed": "Wrong verification code",
  "login.otp_expired": "Verification code expired",
  "login.challenge_resent": "Code re-sent",
  "login.suspicious": "Suspicious sign-in",
  "login.denied_by_user": "Sign-in denied from Telegram",
  "login.enrollment_session": "Signed in (setup pending)",
  "login.blocked_disabled": "Sign-in blocked (disabled)",
  "login.blocked_otp_lockout": "Sign-in blocked (lockout)",
  "login.ip_rate_limited": "Rate limited (IP)",
  "login.otp_replay_blocked": "Code replay blocked",
  "login.otp_cross_transaction": "Cross-transaction code blocked",
  "session.logout": "Signed out",
  "session.revoked": "Session revoked",
  "session.revoked_all_others": "Other sessions revoked",
  "session.reauth": "Password re-confirmed",
  "session.reauth_failed": "Re-authentication failed",
  "telegram.link_started": "Telegram linking started",
  "telegram.link_claimed": "Telegram link claimed in bot",
  "telegram.linked": "Telegram linked",
  "telegram.unlinked": "Telegram unlinked",
  "telegram.link_confirm_failed": "Wrong link confirmation code",
  "telegram.link_token_rejected": "Invalid link token used",
  "telegram.link_duplicate_identity": "Duplicate Telegram identity",
  "telegram.delivery_failed": "Telegram delivery failed",
  "telegram.webhook_rejected": "Webhook request rejected",
  "telegram.webhook_malformed": "Malformed webhook update",
  "telegram.callback_identity_mismatch": "Foreign Telegram callback",
  "recovery.code_used": "Recovery code used",
  "recovery.code_failed": "Wrong recovery code",
  "recovery.codes_regenerated": "Recovery codes regenerated",
  "recovery.reset_requested": "Password reset requested",
  "admin.sessions_revoked": "Sessions revoked by admin",
  "admin.session_revoked": "Session revoked by admin",
  "admin.telegram_unlinked": "Telegram unlinked by admin",
  "admin.user_disabled": "Account disabled by admin",
  "admin.user_enabled": "Account enabled by admin",
  "admin.settings_changed": "Security settings changed",
  "admin.created_via_cli": "Admin created (CLI)",
  "admin.promoted_via_cli": "Admin promoted (CLI)",
};

export function eventLabel(type: string): string {
  return LABELS[type] ?? type.replace(/[._]/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

export function countdown(targetMs: number, now: number): string {
  const s = Math.max(0, Math.ceil((targetMs - now) / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
