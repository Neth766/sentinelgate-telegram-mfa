import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Copy, ExternalLink, FlaskConical, Link2, Loader2, RotateCcw, ShieldCheck, UserCheck } from "lucide-react";
import { ApiError, api } from "../lib/api";
import { countdown } from "../lib/format";
import { useAuth, useNow } from "../lib/hooks";
import { Alert, Button, cx } from "./ui";
import { OtpInput } from "./OtpInput";
import { RecoveryCodes } from "./RecoveryCodes";
import { openSimulatorWith } from "./TelegramSimulator";

interface LinkState {
  link_id: string;
  status: "pending" | "claimed" | "confirmed" | "expired" | "cancelled" | "rejected" | "failed";
  expires_at: string;
  telegram: { display_name: string; username: string | null; id_hint: string } | null;
  attempts_remaining: number;
  deep_link?: string;
  start_parameter?: string;
  bot_username?: string;
  mode?: string;
}

const STEPS = ["Start", "Open bot", "Confirm", "Save codes"];

export function LinkWizard({ onComplete }: { onComplete: () => void }) {
  const { config, refresh } = useAuth();
  const now = useNow(1000);
  const [link, setLink] = useState<LinkState | null>(null);
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  const step = codes ? 3 : !link || ["expired", "cancelled", "rejected", "failed"].includes(link.status) ? 0 : link.status === "pending" ? 1 : 2;

  const start = async () => {
    setBusy(true); setError(null); setCode("");
    try {
      setLink(await api.post<LinkState>("/api/telegram/link/start"));
    } catch (e) { setError((e as ApiError).message); } finally { setBusy(false); }
  };

  const poll = useCallback(async () => {
    if (!link || !["pending", "claimed"].includes(link.status)) return;
    try {
      const s = await api.get<LinkState>(`/api/telegram/link/${link.link_id}`);
      setLink((l) => (l ? { ...l, ...s } : s));
    } catch { /* transient */ }
  }, [link]);

  useEffect(() => {
    if (!link || link.status !== "pending") return;
    const t = setInterval(poll, 2000);
    return () => clearInterval(t);
  }, [link, poll]);

  const confirm = async (value: string) => {
    if (!link) return;
    setBusy(true); setError(null);
    try {
      const r = await api.post<{ recovery_codes: string[] }>(`/api/telegram/link/${link.link_id}/confirm`, { code: value });
      // Refresh auth state only after the user has saved their codes: refreshing
      // now would upgrade the session in the UI and navigate away from this step.
      setCodes(r.recovery_codes);
    } catch (e) {
      const err = e as ApiError;
      setError(err.message + (err.data.attempts_remaining !== undefined ? ` ${err.data.attempts_remaining} attempts left.` : ""));
      setCode("");
      poll();
    } finally { setBusy(false); }
  };

  const cancel = async () => {
    if (link) await api.post(`/api/telegram/link/${link.link_id}/cancel`).catch(() => {});
    setLink(null);
  };

  const expiresMs = link ? new Date(link.expires_at).getTime() : 0;

  return (
    <div className="flex flex-col gap-6">
      <ol className="flex items-center gap-2" aria-label="Linking progress">
        {STEPS.map((s, i) => (
          <li key={s} className="flex items-center gap-2 flex-1 min-w-0" aria-current={i === step ? "step" : undefined}>
            <span className={cx("grid place-items-center size-6 rounded-full text-[11.5px] font-semibold shrink-0 border",
              i < step ? "bg-ok text-white border-transparent" : i === step ? "bg-accent text-accent-contrast border-transparent" : "border-line text-faint")}>
              {i < step ? "✓" : i + 1}
            </span>
            <span className={cx("text-[12.5px] truncate hidden sm:inline", i === step ? "text-fg font-medium" : "text-muted")}>{s}</span>
            {i < STEPS.length - 1 && <span className="flex-1 h-px bg-line hidden sm:block" />}
          </li>
        ))}
      </ol>

      {step === 0 && (
        <div className="flex flex-col gap-4">
          {link && link.status !== "pending" && (
            <Alert tone="warn" title={link.status === "rejected" ? "That Telegram account can't be linked" : "Linking request closed"}>
              {link.status === "rejected" ? "The Telegram account that opened the link is already linked to another SentinelGate account." :
                link.status === "failed" ? "Too many incorrect confirmation codes." : "The linking link expired or was cancelled."} Start again to get a fresh link.
            </Alert>
          )}
          <div className="grid gap-3 text-[13.5px] text-muted">
            <p className="flex gap-3"><Link2 className="size-4 text-accent shrink-0 mt-0.5" />We'll create a one-time link that's valid for 10 minutes and works only for this browser session.</p>
            <p className="flex gap-3"><UserCheck className="size-4 text-accent shrink-0 mt-0.5" />Telegram tells us your account's permanent numeric ID — we never rely on your @username, which can change.</p>
            <p className="flex gap-3"><ShieldCheck className="size-4 text-accent shrink-0 mt-0.5" />You'll confirm with a code the bot sends you, proving the Telegram account is yours.</p>
          </div>
          {error && <Alert tone="crit">{error}</Alert>}
          <Button size="lg" loading={busy} onClick={start}>Generate linking link</Button>
        </div>
      )}

      {step === 1 && link && (
        <div className="flex flex-col gap-4">
          <p className="text-[13.5px] text-muted">Open the bot in Telegram and press <strong className="text-fg">Start</strong>. This page updates automatically.</p>
          <div className="flex flex-col sm:flex-row gap-2">
            <a href={link.deep_link} target="_blank" rel="noopener noreferrer" className="flex-1 h-11 inline-flex items-center justify-center gap-2 rounded-[var(--radius-md)] bg-accent text-accent-contrast font-medium hover:bg-accent-strong">
              <ExternalLink className="size-4" /> Open @{link.bot_username ?? "bot"} in Telegram
            </a>
            {config?.dev_tools && (
              <Button variant="secondary" size="lg" icon={<FlaskConical className="size-4 text-warn" />} onClick={() => openSimulatorWith(`/start ${link.start_parameter}`)}>
                Open in simulator
              </Button>
            )}
          </div>
          <div className="flex items-center gap-2 text-[12px]">
            <code className="flex-1 truncate font-mono bg-surface-2 border border-line rounded-md px-2.5 py-1.5 text-muted">{link.deep_link}</code>
            <Button variant="ghost" size="sm" aria-label="Copy link" icon={<Copy className="size-3.5" />} onClick={async () => { await navigator.clipboard.writeText(link.deep_link ?? ""); setCopied(true); setTimeout(() => setCopied(false), 1500); }}>{copied ? "Copied" : ""}</Button>
          </div>
          {config?.dev_tools && <Alert tone="warn" icon={<FlaskConical className="size-4" />}>Development mode: no bot token is configured, so use the Telegram simulator. Configure a real bot in <code>.env</code> to use Telegram itself.</Alert>}
          <div className="flex items-center justify-between text-[12.5px] text-muted">
            <span className="flex items-center gap-2"><Loader2 className="size-3.5 animate-spin" /> Waiting for Telegram…</span>
            <span>Link expires in <span className="font-mono tabular-nums text-fg">{countdown(expiresMs, now)}</span></span>
          </div>
          <Button variant="ghost" size="sm" className="self-start" icon={<RotateCcw className="size-3.5" />} onClick={cancel}>Cancel and start over</Button>
        </div>
      )}

      {step === 2 && link?.telegram && (
        <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); confirm(code); }}>
          <div className="flex items-center gap-3 p-3.5 rounded-[var(--radius-md)] border border-line bg-surface-2">
            <div className="grid place-items-center size-10 rounded-full bg-accent-soft text-accent font-semibold">{link.telegram.display_name.slice(0, 1).toUpperCase()}</div>
            <div className="min-w-0">
              <div className="text-sm font-semibold truncate">{link.telegram.display_name}</div>
              <div className="text-[12px] text-muted font-mono">{link.telegram.username ? `@${link.telegram.username} · ` : ""}ID {link.telegram.id_hint}</div>
            </div>
            <CheckCircle2 className="size-5 text-ok ml-auto" />
          </div>
          <p className="text-[13.5px] text-muted">Is this your Telegram account? Enter the 6-digit confirmation code the bot just sent you. <strong className="text-fg">If it isn't you, cancel</strong> — someone else may have opened your link.</p>
          <OtpInput value={code} onChange={(v) => { setCode(v); if (v.length === 6) confirm(v); }} label="Link confirmation code" disabled={busy} invalid={!!error} autoFocus />
          {error && <Alert tone="crit">{error}</Alert>}
          <div className="flex gap-2">
            <Button type="submit" size="lg" className="flex-1" loading={busy} disabled={code.length !== 6}>Confirm and link</Button>
            <Button type="button" variant="secondary" size="lg" onClick={cancel}>Not me</Button>
          </div>
        </form>
      )}

      {step === 3 && codes && (
        <div className="flex flex-col gap-4">
          <Alert tone="ok" icon={<CheckCircle2 className="size-4" />} title="Telegram linked">Two-factor authentication is now active on your account.</Alert>
          <RecoveryCodes codes={codes} onDone={async () => { await refresh(); onComplete(); }} doneLabel="Continue to your account" />
        </div>
      )}
    </div>
  );
}
