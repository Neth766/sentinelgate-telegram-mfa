import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { CheckCircle2, Eye, EyeOff, Lock, ShieldCheck, Smartphone } from "lucide-react";
import { AuthLayout } from "../components/Layout";
import { Alert, Button, Field } from "../components/ui";
import { OtpInput } from "../components/OtpInput";
import { ApiError, api } from "../lib/api";
import { useAuth } from "../lib/hooks";
import type { TransactionState } from "../lib/types";

export const TX_KEY = "sg-login-tx"; // transaction/challenge ids only — never codes or tokens

function AsideCopy() {
  return (
    <div className="flex flex-col gap-6">
      <h2 className="text-[28px] leading-tight font-semibold tracking-tight">Two factors.<br />One deliberate sign-in.</h2>
      <ul className="flex flex-col gap-4 text-[14px] text-muted">
        <li className="flex gap-3"><Lock className="size-4 mt-0.5 text-accent shrink-0" />Your password is verified with Argon2id. Nothing is granted yet.</li>
        <li className="flex gap-3"><Smartphone className="size-4 mt-0.5 text-accent shrink-0" />Your linked Telegram receives a code bound to this exact sign-in and browser.</li>
        <li className="flex gap-3"><ShieldCheck className="size-4 mt-0.5 text-accent shrink-0" />Only after the code is verified is a session created — and you get a notification.</li>
      </ul>
    </div>
  );
}

function PasswordField({ label, value, onChange, error, autoComplete, hint, id }: { label: string; value: string; onChange: (v: string) => void; error?: string; autoComplete: string; hint?: React.ReactNode; id?: string }) {
  const [show, setShow] = useState(false);
  return (
    <Field id={id} label={label} type={show ? "text" : "password"} value={value} autoComplete={autoComplete} onChange={(e) => onChange(e.target.value)} error={error} hint={hint} required
      trailing={<button type="button" onClick={() => setShow((s) => !s)} aria-label={show ? "Hide password" : "Show password"} className="grid place-items-center size-8 rounded-md text-faint hover:text-fg cursor-pointer">{show ? <EyeOff className="size-4" /> : <Eye className="size-4" />}</button>} />
  );
}

export function LoginPage() {
  const { refresh } = useAuth();
  const navigate = useNavigate();
  const loc = useLocation();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const notice = (loc.state as any)?.notice as string | undefined;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api.post<{ status: string } & Partial<TransactionState>>("/api/auth/login", { identifier, password });
      if (r.status === "mfa_required") {
        sessionStorage.setItem(TX_KEY, JSON.stringify({ transaction_id: r.transaction_id }));
        navigate("/verify", { state: r });
      } else {
        await refresh();
        navigate(r.status === "enrollment_required" ? "/setup/telegram" : "/app", { replace: true });
      }
    } catch (err) {
      const e2 = err as ApiError;
      setError(e2.retryAfter ? `${e2.message} (${e2.retryAfter}s)` : e2.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout aside={<AsideCopy />}>
      <h1 className="text-2xl font-semibold tracking-tight">Sign in</h1>
      <p className="text-sm text-muted mt-1 mb-6">Use your username or email. You'll confirm with Telegram next.</p>
      {notice && <div className="mb-4"><Alert tone="ok" icon={<CheckCircle2 className="size-4" />}>{notice}</Alert></div>}
      <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <Field label="Username or email" autoComplete="username" value={identifier} onChange={(e) => setIdentifier(e.target.value)} required autoFocus />
        <PasswordField label="Password" value={password} onChange={setPassword} autoComplete="current-password" />
        {error && <Alert tone="crit">{error}</Alert>}
        <Button type="submit" size="lg" loading={busy} disabled={!identifier || !password}>Continue</Button>
      </form>
      <div className="mt-6 flex justify-between text-[13px]">
        <Link to="/forgot-password" className="text-muted hover:text-fg">Forgot password?</Link>
        <Link to="/register" className="text-accent hover:underline">Create an account</Link>
      </div>
    </AuthLayout>
  );
}

function strength(pw: string, min: number) {
  const len = [...pw].length;
  const variety = [/[a-z]/, /[A-Z]/, /\d/, /[^\w]/, /\s/].filter((r) => r.test(pw)).length;
  const score = len < min ? 0 : len < 16 ? (variety >= 3 ? 2 : 1) : len < 22 ? 3 : 4;
  return { score, label: ["Too short", "Acceptable", "Good", "Strong", "Excellent"][score] };
}

export function RegisterPage() {
  const { refresh, config } = useAuth();
  const navigate = useNavigate();
  const min = config?.password_min_length ?? 12;
  const [form, setForm] = useState({ username: "", email: "", display_name: "", password: "", confirm: "" });
  const [fields, setFields] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const s = useMemo(() => strength(form.password, min), [form.password, min]);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const local: Record<string, string> = {};
    if (form.password !== form.confirm) local.confirm = "Passwords do not match.";
    if ([...form.password].length < min) local.password = `Use at least ${min} characters.`;
    setFields(local);
    if (Object.keys(local).length) return;
    setBusy(true);
    try {
      await api.post("/api/auth/register", { username: form.username, email: form.email, display_name: form.display_name, password: form.password });
      await refresh();
      navigate("/setup/telegram", { replace: true });
    } catch (err) {
      const e2 = err as ApiError;
      setFields(e2.fields);
      setError(e2.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout aside={<AsideCopy />}>
      <h1 className="text-2xl font-semibold tracking-tight">Create your account</h1>
      <p className="text-sm text-muted mt-1 mb-6">Next, you'll link Telegram as your second factor.</p>
      <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <Field label="Username" autoComplete="username" value={form.username} onChange={set("username")} error={fields.username} hint="Lowercase letters, digits, dots, dashes or underscores." required autoFocus />
        <Field label="Email" type="email" autoComplete="email" value={form.email} onChange={set("email")} error={fields.email} required />
        <Field label="Display name (optional)" autoComplete="name" value={form.display_name} onChange={set("display_name")} />
        <div>
          <PasswordField id="reg-password" label="Password" value={form.password} onChange={(v) => setForm({ ...form, password: v })} autoComplete="new-password" error={fields.password}
            hint={`At least ${min} characters. A passphrase of several random words works well.`} />
          {form.password && (
            <div className="mt-2 flex items-center gap-2" aria-live="polite">
              <div className="flex-1 grid grid-cols-4 gap-1">
                {[1, 2, 3, 4].map((i) => <div key={i} className={`h-1 rounded-full ${s.score >= i ? (s.score >= 3 ? "bg-ok" : "bg-warn") : "bg-surface-3"}`} />)}
              </div>
              <span className="text-[12px] text-muted w-20 text-right">{s.label}</span>
            </div>
          )}
        </div>
        <PasswordField label="Confirm password" value={form.confirm} onChange={(v) => setForm({ ...form, confirm: v })} autoComplete="new-password" error={fields.confirm} />
        {error && !Object.keys(fields).length && <Alert tone="crit">{error}</Alert>}
        <Button type="submit" size="lg" loading={busy}>Create account</Button>
      </form>
      <p className="mt-6 text-[13px] text-muted">Already registered? <Link to="/login" className="text-accent hover:underline">Sign in</Link></p>
    </AuthLayout>
  );
}

export function ForgotPasswordPage() {
  const navigate = useNavigate();
  const [step, setStep] = useState<"start" | "complete">("start");
  const [identifier, setIdentifier] = useState("");
  const [ids, setIds] = useState<{ transaction_id: string; challenge_id: string } | null>(null);
  const [code, setCode] = useState("");
  const [rc, setRc] = useState("");
  const [pw, setPw] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const start = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      const r = await api.post<any>("/api/auth/password/reset/start", { identifier });
      setIds({ transaction_id: r.transaction_id, challenge_id: r.challenge_id });
      setMsg(r.message);
      setStep("complete");
    } catch (err) { setError((err as ApiError).message); } finally { setBusy(false); }
  };

  const complete = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ids) return;
    setBusy(true); setError(null); setFields({});
    try {
      await api.post("/api/auth/password/reset/complete", { ...ids, code, recovery_code: rc, new_password: pw });
      navigate("/login", { replace: true, state: { notice: "Password reset. All sessions were signed out — sign in with your new password." } });
    } catch (err) {
      const e2 = err as ApiError;
      setFields(e2.fields); setError(e2.message);
    } finally { setBusy(false); }
  };

  return (
    <AuthLayout aside={<div className="flex flex-col gap-4"><h2 className="text-[26px] font-semibold tracking-tight">Resetting a password takes two independent factors.</h2><p className="text-muted text-[14px]">A Telegram code proves you hold your phone; a recovery code proves you hold your backup. Neither alone can reset the password — so a stolen phone or a leaked code is not enough.</p></div>}>
      <h1 className="text-2xl font-semibold tracking-tight">Reset password</h1>
      {step === "start" ? (
        <form onSubmit={start} className="flex flex-col gap-4 mt-6">
          <p className="text-sm text-muted -mt-3">You'll need your linked Telegram account <strong className="text-fg">and</strong> one of your recovery codes.</p>
          <Field label="Username or email" value={identifier} onChange={(e) => setIdentifier(e.target.value)} autoComplete="username" required autoFocus />
          {error && <Alert tone="crit">{error}</Alert>}
          <Button type="submit" size="lg" loading={busy} disabled={!identifier}>Send Telegram code</Button>
          <Alert tone="neutral">No Telegram or recovery codes? Contact your administrator — they can remove a lost Telegram link, but cannot set your password or sign in for you.</Alert>
        </form>
      ) : (
        <form onSubmit={complete} className="flex flex-col gap-5 mt-6">
          {msg && <Alert tone="info">{msg}</Alert>}
          <div className="flex flex-col gap-2">
            <span className="text-[13px] font-medium">Telegram verification code</span>
            <OtpInput value={code} onChange={setCode} label="Telegram verification code" autoFocus />
          </div>
          <Field label="Recovery code" placeholder="XXXXX-XXXXX" value={rc} onChange={(e) => setRc(e.target.value)} autoComplete="off" className="font-mono" required />
          <PasswordField label="New password" value={pw} onChange={setPw} autoComplete="new-password" error={fields.new_password} />
          {error && !fields.new_password && <Alert tone="crit">{error}</Alert>}
          <Button type="submit" size="lg" loading={busy} disabled={code.length < 6 || rc.length < 10 || !pw}>Reset password</Button>
          <button type="button" className="text-[13px] text-muted hover:text-fg cursor-pointer" onClick={() => { setStep("start"); setCode(""); }}>Start over</button>
        </form>
      )}
      <p className="mt-6 text-[13px]"><Link to="/login" className="text-muted hover:text-fg">← Back to sign in</Link></p>
    </AuthLayout>
  );
}

/* Utility used by Verify page */
export function useStoredTx(): { transaction_id: string } | null {
  const loc = useLocation();
  return useMemo(() => {
    const st = loc.state as TransactionState | null;
    if (st?.transaction_id) return { transaction_id: st.transaction_id };
    try { return JSON.parse(sessionStorage.getItem(TX_KEY) || "null"); } catch { return null; }
  }, [loc.state]);
}

export function useRedirectIfAuthed() {
  const { me, loading } = useAuth();
  const navigate = useNavigate();
  useEffect(() => {
    if (!loading && me) navigate(me.session.mfa_level === "enrollment" ? "/setup/telegram" : "/app", { replace: true });
  }, [me, loading, navigate]);
}
