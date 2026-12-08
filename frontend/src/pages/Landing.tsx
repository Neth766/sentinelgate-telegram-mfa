import { Link } from "react-router-dom";
import { ArrowRight, Fingerprint, History, KeyRound, Link2, ShieldAlert, Timer } from "lucide-react";
import { Logo } from "../components/ui";
import { ThemeToggle } from "../components/Layout";
import { useAuth } from "../lib/hooks";

const features = [
  { icon: Link2, title: "Proof-of-possession linking", body: "Telegram accounts are bound by immutable numeric ID after a deep-link claim and an in-session confirmation code. Usernames are never trusted." },
  { icon: Timer, title: "Transaction-bound codes", body: "Every one-time code belongs to one login transaction and one browser. Codes are MAC-stored, single-use, attempt-limited and consumed atomically." },
  { icon: ShieldAlert, title: "One-tap deny", body: "Sign-in requests arrive with device, IP and risk signals. Tap Deny in Telegram and the attempt is blocked and flagged for review." },
  { icon: KeyRound, title: "Recovery without backdoors", body: "Single-use recovery codes, step-up re-authentication, and password resets that require two independent factors. No hidden admin bypass." },
  { icon: Fingerprint, title: "Abuse resistance", body: "Progressive delays instead of lockouts, device-aware throttling, resend cooldowns, and generic responses that don't reveal accounts." },
  { icon: History, title: "Auditable by design", body: "Every security-relevant action is recorded with severity and outcome — and secrets never reach logs, dashboards or the database in plaintext." },
];

export default function Landing() {
  const { me } = useAuth();
  return (
    <div className="min-h-screen grid-backdrop">
      <header className="max-w-6xl mx-auto flex items-center justify-between px-5 h-16">
        <Logo />
        <nav className="flex items-center gap-1" aria-label="Site">
          <ThemeToggle />
          {me ? (
            <Link to="/app" className="h-9 px-4 grid place-items-center rounded-[var(--radius-md)] bg-accent text-accent-contrast text-sm font-medium">Open console</Link>
          ) : (
            <>
              <Link to="/login" className="h-9 px-3 grid place-items-center rounded-lg text-sm text-muted hover:text-fg">Sign in</Link>
              <Link to="/register" className="h-9 px-4 grid place-items-center rounded-[var(--radius-md)] bg-accent text-accent-contrast text-sm font-medium hover:bg-accent-strong">Create account</Link>
            </>
          )}
        </nav>
      </header>

      <section className="max-w-6xl mx-auto px-5 pt-14 pb-20 grid lg:grid-cols-[1.1fr_1fr] gap-14 items-center">
        <div className="animate-rise">
          <div className="eyebrow mb-4">Open-source · Self-hosted · Apache-2.0</div>
          <h1 className="text-[40px] sm:text-[52px] leading-[1.04] font-semibold tracking-[-0.03em]">
            Second-factor authentication,<br /><span className="text-accent">delivered through Telegram.</span>
          </h1>
          <p className="mt-5 text-[16px] text-muted max-w-xl leading-relaxed">
            SentinelGate is an authentication gateway that pairs Argon2id passwords with transaction-bound verification
            challenges sent by your own Telegram bot — with secure account linking, recovery, session control and a
            security operations console.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to={me ? "/app" : "/register"} className="h-11 px-5 inline-flex items-center gap-2 rounded-[var(--radius-md)] bg-accent text-accent-contrast font-medium hover:bg-accent-strong">
              {me ? "Go to your console" : "Get started"} <ArrowRight className="size-4" />
            </Link>
            {!me && <Link to="/login" className="h-11 px-5 inline-flex items-center rounded-[var(--radius-md)] border border-line bg-surface hover:border-line-strong font-medium">Sign in</Link>}
          </div>
          <p className="mt-6 text-[12.5px] text-faint max-w-lg">
            Honest by default: Telegram bot chats are cloud chats, not end-to-end encrypted Secret Chats. Codes are
            short-lived, single-use and bound to one sign-in — see the threat model for residual risks.
          </p>
        </div>

        <div className="surface p-5 animate-rise" aria-label="Example Telegram verification message" role="img">
          <div className="flex items-center gap-3 pb-4 border-b border-line">
            <div className="size-9 rounded-full bg-accent-soft grid place-items-center"><Logo withText={false} size={22} /></div>
            <div><div className="text-sm font-semibold">SentinelGate Bot</div><div className="text-[12px] text-faint">bot</div></div>
          </div>
          <div className="mt-4 rounded-2xl rounded-bl-md bg-surface-2 border border-line p-4 text-[13.5px] leading-relaxed">
            <div className="font-semibold">🔐 SentinelGate — Login verification</div>
            <div className="mt-3">Your verification code: <span className="font-mono bg-surface-3 px-1.5 py-0.5 rounded tracking-widest">••• •••</span></div>
            <div className="mt-3 text-muted text-[12.5px] grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
              <span>Device</span><span className="text-fg">Firefox 133 on macOS</span>
              <span>IP</span><span className="font-mono text-fg">203.0.113.24</span>
              <span>Expires</span><span className="text-fg">in 5 minutes</span>
              <span>Risk</span><span className="text-warn">New device</span>
            </div>
            <div className="mt-3 text-[12px] text-muted">⚠️ Never share this code. Only enter it on the site you opened yourself.</div>
            <div className="mt-3 h-8 rounded-lg bg-crit-soft text-crit text-[12.5px] font-medium grid place-items-center">⛔ Deny — this wasn't me</div>
          </div>
          <p className="text-[11.5px] text-faint mt-3">Illustration of the message format. Codes are never shown here.</p>
        </div>
      </section>

      <section className="max-w-6xl mx-auto px-5 pb-24">
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {features.map(({ icon: Icon, title, body }) => (
            <div key={title} className="surface p-5">
              <div className="size-9 rounded-lg bg-accent-soft text-accent grid place-items-center mb-3"><Icon className="size-4.5" /></div>
              <h2 className="text-[15px] font-semibold">{title}</h2>
              <p className="text-[13.5px] text-muted mt-1.5 leading-relaxed">{body}</p>
            </div>
          ))}
        </div>
      </section>
      <footer className="border-t border-line py-6 text-center text-[12px] text-faint">SentinelGate — research and educational security project. Not independently audited.</footer>
    </div>
  );
}
