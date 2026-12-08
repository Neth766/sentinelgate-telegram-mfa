export type MfaLevel = "enrollment" | "telegram" | "recovery_code" | "password";

export interface Me {
  user: {
    id: string;
    username: string;
    email: string;
    display_name: string;
    role: "user" | "admin";
    mfa_enabled: boolean;
    created_at: string;
    last_login_at: string | null;
    telegram_linked: boolean;
  };
  session: { id: string; mfa_level: MfaLevel; expires_at: string; reauth_valid: boolean };
}

export interface PublicConfig {
  app_name: string;
  telegram_mode: "webhook" | "polling" | "dev_outbox" | "disabled";
  dev_tools: boolean;
  require_mfa: boolean;
  password_min_length: number;
}

export interface Challenge {
  id: string;
  status: string;
  expires_at: string;
  attempts_remaining: number;
  resend_available_at: number;
  resends_remaining: number;
  delivery: { status: string; error_class: string | null } | null;
}

export interface TransactionState {
  transaction_id: string;
  transaction_status: string;
  expires_at: string;
  risk: string[];
  challenge: Challenge | null;
  telegram_hint: string | null;
  recovery_codes_available: boolean;
}

export interface AuditEventT {
  id: string;
  type: string;
  severity: "info" | "warning" | "critical";
  outcome: "success" | "failure";
  created_at: string;
  ip: string;
  details: Record<string, unknown>;
  is_demo: boolean;
  user_agent?: string;
  request_id?: string;
  subject?: { id: string; username: string } | null;
  actor?: { id: string; username: string } | null;
}

export interface SessionT {
  id: string;
  device: string;
  ip: string;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  mfa_level: MfaLevel;
  current: boolean;
}

export interface TelegramInfo {
  display_name: string;
  username: string | null;
  id_hint: string;
  linked_at?: string;
  delivery_status?: string;
  last_delivery_at?: string | null;
}
