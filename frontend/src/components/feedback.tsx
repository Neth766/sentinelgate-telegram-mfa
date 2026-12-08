import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { CheckCircle2, Info, KeyRound, ShieldAlert, X, XCircle } from "lucide-react";
import { ApiError, api, setReauthHandler } from "../lib/api";
import { Button, Field, Modal, cx } from "./ui";

/* ---------------- Toasts ---------------- */
type ToastTone = "ok" | "crit" | "info" | "warn";
interface ToastT { id: number; tone: ToastTone; title: string; body?: string }
const ToastCtx = createContext<(t: Omit<ToastT, "id">) => void>(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastT[]>([]);
  const idRef = useRef(0);
  const push = useCallback((t: Omit<ToastT, "id">) => {
    const id = ++idRef.current;
    setToasts((ts) => [...ts.slice(-3), { ...t, id }]);
    setTimeout(() => setToasts((ts) => ts.filter((x) => x.id !== id)), t.tone === "crit" ? 7000 : 4500);
  }, []);
  const icons = { ok: <CheckCircle2 className="size-4 text-ok" />, crit: <XCircle className="size-4 text-crit" />, info: <Info className="size-4 text-accent" />, warn: <ShieldAlert className="size-4 text-warn" /> };
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div aria-live="polite" className="fixed z-[60] bottom-4 right-4 flex flex-col gap-2 w-[min(380px,calc(100vw-2rem))]">
        {toasts.map((t) => (
          <div key={t.id} role="status" className="surface px-3.5 py-3 flex gap-3 items-start animate-rise">
            <div className="mt-0.5">{icons[t.tone]}</div>
            <div className="flex-1 min-w-0">
              <div className="text-[13px] font-semibold">{t.title}</div>
              {t.body && <div className="text-[12.5px] text-muted mt-0.5">{t.body}</div>}
            </div>
            <button aria-label="Dismiss notification" className="text-faint hover:text-fg cursor-pointer" onClick={() => setToasts((ts) => ts.filter((x) => x.id !== t.id))}>
              <X className="size-3.5" />
            </button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

/* ---------------- Confirm dialog ---------------- */
interface ConfirmOpts {
  title: string;
  body: ReactNode;
  confirmLabel?: string;
  danger?: boolean;
  requireReason?: boolean;
}
type ConfirmResult = { ok: boolean; reason?: string };
const ConfirmCtx = createContext<(o: ConfirmOpts) => Promise<ConfirmResult>>(async () => ({ ok: false }));
export const useConfirm = () => useContext(ConfirmCtx);

export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<(ConfirmOpts & { resolve: (r: ConfirmResult) => void }) | null>(null);
  const [reason, setReason] = useState("");
  const confirm = useCallback((o: ConfirmOpts) => new Promise<ConfirmResult>((resolve) => { setReason(""); setState({ ...o, resolve }); }), []);
  const close = (r: ConfirmResult) => { state?.resolve(r); setState(null); };
  const reasonOk = !state?.requireReason || reason.trim().length >= 10;
  return (
    <ConfirmCtx.Provider value={confirm}>
      {children}
      <Modal open={!!state} onClose={() => close({ ok: false })} title={state?.title ?? ""}
        footer={<>
          <Button variant="secondary" onClick={() => close({ ok: false })}>Cancel</Button>
          <Button variant={state?.danger ? "danger" : "primary"} disabled={!reasonOk} onClick={() => close({ ok: true, reason: reason.trim() })}>
            {state?.confirmLabel ?? "Confirm"}
          </Button>
        </>}>
        <div className="text-muted text-[13.5px] leading-relaxed">{state?.body}</div>
        {state?.requireReason && (
          <div className="mt-4">
            <label htmlFor="confirm-reason" className="text-[13px] font-medium">Reason (recorded in the audit log)</label>
            <textarea id="confirm-reason" value={reason} onChange={(e) => setReason(e.target.value)} rows={3} maxLength={300}
              placeholder="e.g. Verified lost-device request, ticket #1042"
              className="mt-1.5 w-full rounded-[var(--radius-md)] bg-surface-2 border border-line focus:border-accent p-2.5 text-sm outline-none" />
            <p className={cx("text-[12px] mt-1", reasonOk ? "text-faint" : "text-warn")}>Minimum 10 characters.</p>
          </div>
        )}
      </Modal>
    </ConfirmCtx.Provider>
  );
}

/* ---------------- Re-authentication (step-up) ---------------- */
export function ReauthProvider({ children }: { children: ReactNode }) {
  const [pending, setPending] = useState<((ok: boolean) => void) | null>(null);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setReauthHandler(() => new Promise<boolean>((resolve) => { setPassword(""); setError(""); setPending(() => resolve); }));
    return () => setReauthHandler(null);
  }, []);

  const finish = (ok: boolean) => { pending?.(ok); setPending(null); };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.post("/api/auth/reauth", { password });
      finish(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Re-authentication failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      {children}
      <Modal open={!!pending} onClose={() => finish(false)} title="Confirm it's you">
        <form onSubmit={submit} className="flex flex-col gap-4">
          <div className="flex gap-3 items-start text-muted text-[13px]">
            <KeyRound className="size-4 mt-0.5 text-accent shrink-0" />
            <p>This is a sensitive action. Re-enter your password to continue. You won't be asked again for a few minutes.</p>
          </div>
          <Field label="Password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} error={error} required />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => finish(false)}>Cancel</Button>
            <Button type="submit" loading={busy} disabled={!password}>Confirm</Button>
          </div>
        </form>
      </Modal>
    </>
  );
}
