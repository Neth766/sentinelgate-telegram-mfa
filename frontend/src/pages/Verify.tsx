import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { AlertTriangle, Ban, KeyRound, RotateCw, Send, ShieldAlert } from "lucide-react";
import { AuthLayout } from "../components/Layout";
import { Alert, Badge, Button, Field, Spinner } from "../components/ui";
import { OtpInput } from "../components/OtpInput";
import { ApiError, api } from "../lib/api";
import { countdown } from "../lib/format";
import { useAuth, useNow } from "../lib/hooks";
import type { TransactionState } from "../lib/types";
import { TX_KEY, useStoredTx } from "./AuthPages";

const TERMINAL: Record<string, { title: string; body: string; tone: "crit" | "warn" }> = {
  transaction_denied: { title: "Sign-in denied", body: "This sign-in was denied from your Telegram account. If that wasn't you, change your password.", tone: "crit" },
  transaction_locked: { title: "Sign-in blocked", body: "Too many failed attempts. Wait a while, then sign in again.", tone: "crit" },
  transaction_expired: { title: "Request expired", body: "This verification request expired. Please sign in again.", tone: "warn" },
  invalid_transaction: { title: "Request not found", body: "This verification request is no longer valid. Please sign in again.", tone: "warn" },
  account_temporarily_locked: { title: "Verification locked", body: "Too many failed verification attempts on this account. Try again later.", tone: "crit" },
};

export default function VerifyPage() {
  const stored = useStoredTx();
  const loc = useLocation();
  const navigate = useNavigate();
  const { refresh } = useAuth();
  const now = useNow(500);
  const [tx, setTx] = useState<TransactionState | null>((loc.state as TransactionState) ?? null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [terminal, setTerminal] = useState<string | null>(stored ? null : "invalid_transaction");
  const [busy, setBusy] = useState(false);
  const [resending, setResending] = useState(false);
  const [mode, setMode] = useState<"otp" | "recovery">("otp");
  const [rc, setRc] = useState("");
  const submitted = useRef("");

  const poll = useCallback(async () => {
    if (!stored) return;
    try {
      const t = await api.get<TransactionState>(`/api/auth/login/transaction/${stored.transaction_id}`);
      setTx(t);
      if (t.transaction_status === "denied") setTerminal("transaction_denied");
      else if (t.transaction_status === "locked") setTerminal("transaction_locked");
      else if (t.transaction_status === "expired") setTerminal("transaction_expired");
    } catch (e) {
      if (e instanceof ApiError && e.status === 400) setTerminal(e.code in TERMINAL ? e.code : "invalid_transaction");
    }
  }, [stored]);

  useEffect(() => { poll(); const t = setInterval(poll, 4000); return () => clearInterval(t); }, [poll]);

  const finish = async () => {
    sessionStorage.removeItem(TX_KEY);
    await refresh();
    navigate("/app", { replace: true });
  };

  const verify = useCallback(async (value: string) => {
    if (!tx?.challenge || busy) return;
    setBusy(true);
    setError(null);
    try {
      await api.post("/api/auth/login/verify", { transaction_id: tx.transaction_id, challenge_id: tx.challenge.id, code: value });
      await finish();
    } catch (err) {
      const e = err as ApiError;
      if (e.code in TERMINAL) setTerminal(e.code);
      else {
        const left = e.data.attempts_remaining as number | undefined;
        setError(left !== undefined ? `${e.message} ${left} attempt${left === 1 ? "" : "s"} remaining.` : e.message);
        setCode("");
        poll();
      }
    } finally {
      setBusy(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tx, busy, poll]);

  useEffect(() => {
    if (code.length === 6 && submitted.current !== code) { submitted.current = code; verify(code); }
    if (code.length < 6) submitted.current = "";
  }, [code, verify]);

  const resend = async () => {
    if (!tx) return;
    setResending(true);
    setError(null);
    try {
      const t = await api.post<TransactionState>("/api/auth/login/resend", { transaction_id: tx.transaction_id });
      setTx(t);
      setCode("");
    } catch (err) {
      const e = err as ApiError;
      if (e.code in TERMINAL) setTerminal(e.code); else setError(e.message);
    } finally {
      setResending(false);
    }
  };

  const useRecovery = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tx) return;
    setBusy(true);
    setError(null);
    try {
      await api.post("/api/auth/login/recovery", { transaction_id: tx.transaction_id, recovery_code: rc });
      await finish();
    } catch (err) {
      const e2 = err as ApiError;
      if (e2.code in TERMINAL) setTerminal(e2.code); else setError(e2.message);
    } finally {
      setBusy(false);
    }
  };

  const cancel = async () => {
    if (tx) await api.post("/api/auth/login/cancel", { transaction_id: tx.transaction_id }).catch(() => {});
    sessionStorage.removeItem(TX_KEY);
    navigate("/login", { replace: true });
  };

  if (terminal) {
    const t = TERMINAL[terminal] ?? TERMINAL.invalid_transaction;
    return (
      <AuthLayout>
        <div className="flex flex-col items-center text-center gap-3">
          <div className={`grid place-items-center size-12 rounded-2xl ${t.tone === "crit" ? "bg-crit-soft text-crit" : "bg-warn-soft text-warn"}`}>
            {terminal === "transaction_denied" ? <Ban className="size-5" /> : <AlertTriangle className="size-5" />}
          </div>
          <h1 className="text-xl font-semibold">{t.title}</h1>
          <p className="text-sm text-muted">{t.body}</p>
          <Button className="mt-3 w-full" size="lg" onClick={() => { sessionStorage.removeItem(TX_KEY); navigate("/login", { replace: true }); }}>Back to sign in</Button>
        </div>
      </AuthLayout>
    );
  }

  const ch = tx?.challenge;
  const expiresMs = ch ? new Date(ch.expires_at).getTime() : 0;
  const expired = ch ? expiresMs <= now : false;
  const resendAt = ch ? ch.resend_available_at * 1000 : 0;
  const delivery = ch?.delivery;

  return (
    <AuthLayout aside={<div className="flex flex-col gap-4"><h2 className="text-[26px] font-semibold tracking-tight">Check Telegram.</h2><p className="text-muted text-[14px]">The message shows the device and IP of this sign-in. If anything looks wrong, tap <strong className="text-fg">Deny</strong> in Telegram instead of entering the code.</p></div>}>
      {!tx ? (
        <div className="flex justify-center py-16"><Spinner className="size-6" /></div>
      ) : mode === "otp" ? (
        <div className="flex flex-col gap-5">
          <div>
            <div className="size-11 rounded-2xl bg-accent-soft text-accent grid place-items-center mb-4 animate-pulse-ring"><Send className="size-5" /></div>
            <h1 className="text-2xl font-semibold tracking-tight">Enter verification code</h1>
            <p className="text-sm text-muted mt-1">
              We sent a 6-digit code to your linked Telegram{tx.telegram_hint ? <> account <strong className="text-fg">{tx.telegram_hint}</strong></> : null}.
            </p>
          </div>

          {tx.risk.length > 0 && (
            <Alert tone="warn" icon={<ShieldAlert className="size-4" />} title="We noticed something new">
              {tx.risk.join(" · ")}. This doesn't block you — it's shown so you can spot unexpected sign-ins.
            </Alert>
          )}

          {delivery && delivery.status !== "sent" && (
            <Alert tone="crit" icon={<AlertTriangle className="size-4" />} title={delivery.status === "blocked" ? "Telegram couldn't deliver the code" : "Telegram delivery failed"}>
              {delivery.status === "blocked"
                ? "It looks like the bot is blocked or the chat was deleted. Open the bot in Telegram, press Start (or unblock it), then resend the code."
                : "Telegram didn't accept the message right now. Try resending in a moment, or use a recovery code."}
            </Alert>
          )}

          <form onSubmit={(e) => { e.preventDefault(); verify(code); }} className="flex flex-col gap-4">
            <OtpInput value={code} onChange={setCode} disabled={busy || expired} invalid={!!error} autoFocus />
            <div className="flex items-center justify-between text-[12.5px] text-muted">
              <span>
                {expired ? <Badge tone="warn">Code expired</Badge> : <>Expires in <span className="font-mono text-fg tabular-nums">{countdown(expiresMs, now)}</span></>}
              </span>
              {ch && <span>{ch.attempts_remaining} attempt{ch.attempts_remaining === 1 ? "" : "s"} left</span>}
            </div>
            {error && <Alert tone="crit">{error}</Alert>}
            <Button type="submit" size="lg" loading={busy} disabled={code.length !== 6 || expired}>Verify and sign in</Button>
          </form>

          <div className="flex items-center justify-between border-t border-line pt-4">
            <Button variant="ghost" size="sm" icon={<RotateCw className="size-3.5" />} loading={resending}
              disabled={!ch || ch.resends_remaining <= 0 || resendAt > now} onClick={resend}>
              {ch && ch.resends_remaining <= 0 ? "No resends left" : resendAt > now ? `Resend in ${countdown(resendAt, now)}` : "Resend code"}
            </Button>
            {tx.recovery_codes_available && (
              <Button variant="ghost" size="sm" icon={<KeyRound className="size-3.5" />} onClick={() => { setMode("recovery"); setError(null); }}>Use a recovery code</Button>
            )}
          </div>
          <button onClick={cancel} className="text-[13px] text-muted hover:text-fg cursor-pointer self-center">Cancel sign-in</button>
        </div>
      ) : (
        <form onSubmit={useRecovery} className="flex flex-col gap-4">
          <div>
            <div className="size-11 rounded-2xl bg-warn-soft text-warn grid place-items-center mb-4"><KeyRound className="size-5" /></div>
            <h1 className="text-2xl font-semibold tracking-tight">Use a recovery code</h1>
            <p className="text-sm text-muted mt-1">Each code works once. Your Telegram will be notified that a recovery code was used.</p>
          </div>
          <Field label="Recovery code" placeholder="XXXXX-XXXXX" value={rc} onChange={(e) => setRc(e.target.value.toUpperCase())} autoComplete="off" spellCheck={false} className="[&_input]:font-mono [&_input]:tracking-widest" autoFocus required />
          {error && <Alert tone="crit">{error}</Alert>}
          <Button type="submit" size="lg" loading={busy} disabled={rc.replace(/[^A-Za-z0-9]/g, "").length < 10}>Sign in with recovery code</Button>
          <button type="button" className="text-[13px] text-muted hover:text-fg cursor-pointer" onClick={() => { setMode("otp"); setError(null); }}>← Back to Telegram code</button>
        </form>
      )}
      <p className="mt-8 text-center text-[12px] text-faint">Lost access to Telegram? Sign in with a recovery code, then replace your Telegram link in <Link to="/app/telegram" className="underline">settings</Link>.</p>
    </AuthLayout>
  );
}
