import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity, Bell, Gauge, KeyRound, LayoutDashboard, LifeBuoy, LogOut, Menu, Monitor, Moon, ScrollText, Send,
  Settings2, ShieldCheck, Sun, Users, X,
} from "lucide-react";
import { useAuth, useTheme } from "../lib/hooks";
import { api } from "../lib/api";
import { Badge, Logo, cx } from "./ui";

export function ThemeToggle() {
  const { theme, toggle } = useTheme();
  return (
    <button onClick={toggle} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
      className="grid place-items-center size-9 rounded-lg text-muted hover:text-fg hover:bg-surface-2 cursor-pointer transition-colors">
      {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
    </button>
  );
}

const userNav = [
  { to: "/app", label: "Security overview", icon: ShieldCheck, end: true },
  { to: "/app/telegram", label: "Telegram", icon: Send },
  { to: "/app/sessions", label: "Sessions & devices", icon: Monitor },
  { to: "/app/activity", label: "Login activity", icon: Activity },
  { to: "/app/recovery", label: "Recovery", icon: LifeBuoy },
  { to: "/app/notifications", label: "Notifications", icon: Bell },
  { to: "/app/password", label: "Password", icon: KeyRound },
];
const adminNav = [
  { to: "/admin", label: "Security operations", icon: LayoutDashboard, end: true },
  { to: "/admin/users", label: "Users", icon: Users },
  { to: "/admin/audit", label: "Audit log", icon: ScrollText },
  { to: "/admin/settings", label: "Configuration & health", icon: Settings2 },
];

function NavItem({ to, label, icon: Icon, end, badge, onNav }: { to: string; label: string; icon: any; end?: boolean; badge?: ReactNode; onNav?: () => void }) {
  return (
    <NavLink to={to} end={end} onClick={onNav}
      className={({ isActive }) => cx(
        "group flex items-center gap-2.5 h-9 px-2.5 rounded-lg text-[13.5px] transition-colors",
        isActive ? "bg-surface-2 text-fg font-medium shadow-[inset_2px_0_0_var(--accent)]" : "text-muted hover:text-fg hover:bg-surface-2/60")}>
      <Icon className="size-4 shrink-0 opacity-80" />
      <span className="flex-1 truncate">{label}</span>
      {badge}
    </NavLink>
  );
}

export function AppLayout() {
  const { me, logout } = useAuth();
  const navigate = useNavigate();
  const loc = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [unread, setUnread] = useState(0);

  useEffect(() => {
    let alive = true;
    const load = () => api.get<{ unread: number }>("/api/account/notifications?limit=1").then((r) => alive && setUnread(r.unread)).catch(() => {});
    load();
    const t = setInterval(load, 20000);
    return () => { alive = false; clearInterval(t); };
  }, [loc.pathname]);

  useEffect(() => setMobileOpen(false), [loc.pathname]);

  const isAdmin = me?.user.role === "admin";
  const initials = (me?.user.display_name || me?.user.username || "?").slice(0, 2).toUpperCase();

  const sidebar = (
    <nav aria-label="Main" className="flex flex-col gap-6 p-3">
      <div>
        <div className="eyebrow px-2.5 mb-2">Account</div>
        <div className="flex flex-col gap-0.5">
          {userNav.map((n) => <NavItem key={n.to} {...n} onNav={() => setMobileOpen(false)}
            badge={n.to === "/app/notifications" && unread > 0 ? <Badge tone="info">{unread}</Badge> : undefined} />)}
        </div>
      </div>
      {isAdmin && (
        <div>
          <div className="eyebrow px-2.5 mb-2">Administration</div>
          <div className="flex flex-col gap-0.5">{adminNav.map((n) => <NavItem key={n.to} {...n} />)}</div>
        </div>
      )}
    </nav>
  );

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[248px_1fr]">
      <aside className="hidden lg:flex flex-col border-r border-line bg-surface/60 sticky top-0 h-screen">
        <div className="h-14 flex items-center px-5 border-b border-line"><Link to="/app" aria-label="SentinelGate home"><Logo /></Link></div>
        <div className="flex-1 overflow-y-auto">{sidebar}</div>
        <div className="p-3 border-t border-line">
          <div className="flex items-center gap-2.5 px-2 py-1.5">
            <div className="grid place-items-center size-8 rounded-full bg-accent-soft text-accent text-[12px] font-semibold">{initials}</div>
            <div className="min-w-0 flex-1">
              <div className="text-[13px] font-medium truncate">{me?.user.display_name || me?.user.username}</div>
              <div className="text-[11.5px] text-faint truncate">{me?.user.email}</div>
            </div>
          </div>
        </div>
      </aside>

      {mobileOpen && (
        <div className="lg:hidden fixed inset-0 z-40">
          <div className="absolute inset-0 bg-black/50" onClick={() => setMobileOpen(false)} />
          <div className="absolute inset-y-0 left-0 w-72 bg-surface border-r border-line animate-rise overflow-y-auto">
            <div className="h-14 flex items-center justify-between px-4 border-b border-line">
              <Logo />
              <button aria-label="Close menu" className="p-2 text-muted cursor-pointer" onClick={() => setMobileOpen(false)}><X className="size-4" /></button>
            </div>
            {sidebar}
          </div>
        </div>
      )}

      <div className="min-w-0 flex flex-col">
        <header className="h-14 sticky top-0 z-30 flex items-center gap-2 px-4 lg:px-8 border-b border-line bg-bg/85 backdrop-blur">
          <button className="lg:hidden grid place-items-center size-9 rounded-lg text-muted hover:bg-surface-2 cursor-pointer" aria-label="Open menu" onClick={() => setMobileOpen(true)}>
            <Menu className="size-4" />
          </button>
          <div className="lg:hidden"><Logo withText={false} /></div>
          <div className="flex-1 flex items-center gap-2 min-w-0">
            {me?.session.mfa_level === "recovery_code" && <Badge tone="warn" dot>Signed in with a recovery code</Badge>}
            {isAdmin && <Badge tone="info" dot className="hidden sm:inline-flex"><Gauge className="size-3" />Administrator</Badge>}
          </div>
          <Link to="/app/notifications" aria-label={`Notifications${unread ? ` (${unread} unread)` : ""}`}
            className="relative grid place-items-center size-9 rounded-lg text-muted hover:text-fg hover:bg-surface-2">
            <Bell className="size-4" />
            {unread > 0 && <span className="absolute top-1.5 right-1.5 size-2 rounded-full bg-accent ring-2 ring-bg" />}
          </Link>
          <ThemeToggle />
          <button onClick={async () => { await logout(); navigate("/login", { replace: true }); }}
            className="flex items-center gap-2 h-9 px-3 rounded-lg text-[13px] text-muted hover:text-fg hover:bg-surface-2 cursor-pointer">
            <LogOut className="size-4" /><span className="hidden sm:inline">Sign out</span>
          </button>
        </header>
        <main className="flex-1 px-4 lg:px-8 py-6 lg:py-8 max-w-[1240px] w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

/** Centered layout for sign-in / registration / verification screens. */
export function AuthLayout({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="min-h-screen grid lg:grid-cols-[1fr_minmax(0,520px)] grid-backdrop">
      <div className="hidden lg:flex flex-col justify-between p-10 border-r border-line bg-surface/40">
        <Link to="/" aria-label="SentinelGate home"><Logo /></Link>
        <div className="max-w-md">{aside}</div>
        <p className="text-[12px] text-faint">Telegram bot messages are not end-to-end encrypted. SentinelGate treats Telegram as a delivery channel, not a vault.</p>
      </div>
      <div className="flex flex-col">
        <div className="flex items-center justify-between p-4 lg:justify-end">
          <Link to="/" className="lg:hidden" aria-label="SentinelGate home"><Logo /></Link>
          <ThemeToggle />
        </div>
        <div className="flex-1 grid place-items-center px-5 pb-12">
          <div className="w-full max-w-[400px] animate-rise">{children}</div>
        </div>
      </div>
    </div>
  );
}
