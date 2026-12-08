import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  AlertTriangle, Bell, BellOff, CheckCircle2, Circle, Clock, KeyRound, Laptop, LifeBuoy, LogOut, Monitor, RefreshCw,
  Send, ShieldCheck, Trash2, Unlink, XCircle,
} from "lucide-react";
import {
  Alert, Badge, Button, Card, CardHeader, EmptyState, ErrorState, Field, Mono, PageHeader, Pagination, Segmented,
  SkeletonRows, Skeleton, Stat, Table, Td, Th, cx, severityTone,
} from "../../components/ui";
import { useConfirm, useToast } from "../../components/feedback";
import { LinkWizard } from "../../components/LinkWizard";
import { RecoveryCodes } from "../../components/RecoveryCodes";
import { ApiError, api, qs } from "../../lib/api";
import { dateTime, eventLabel, relTime } from "../../lib/format";
import { useApiData, useAuth } from "../../lib/hooks";
import type { AuditEventT, SessionT, TelegramInfo } from "../../lib/types";

interface Overview {
  score: number;
  checks: { key: string; ok: boolean; label: string }[];
  telegram: TelegramInfo | null;
  recovery_codes: { remaining: number; total: number };
  active_sessions: number;
  known_devices: number;
  unread_notifications: number;
  password_changed_at: string;
  last_login_at: string | null;
  last_failure: AuditEventT | null;
}

function deliveryBadge(s?: string) {
  if (s === "ok") return <Badge tone="ok" dot>Delivering</Badge>;
  if (s === "blocked") return <Badge tone="crit" dot>Bot blocked</Badge>;
  return <Badge tone="warn" dot>Delivery problems</Badge>;
}

/* ---------------- Overview ---------------- */
export function OverviewPage() {
  const { me } = useAuth();
  const { data, error, loading, reload } = useApiData<Overview>("/api/account/overview");
  const activity = useApiData<{ events: AuditEventT[] }>("/api/account/activity?page_size=6");
  const scoreTone = !data ? "info" : data.score >= 100 ? "ok" : data.score >= 50 ? "warn" : "crit";

  return (
    <>
      <PageHeader eyebrow="Account" title={`Welcome back${me?.user.display_name ? `, ${me.user.display_name}` : ""}`}
        description="Your account's authentication posture at a glance." />
      {error ? <Card><ErrorState message={error} onRetry={reload} /></Card> : (
        <div className="grid gap-4">
          <div className="grid gap-4 lg:grid-cols-[1.3fr_1fr]">
            <Card>
              <CardHeader title="Security posture" subtitle="Based on your current configuration" icon={<ShieldCheck className="size-4" />} />
              {loading || !data ? <SkeletonRows rows={3} /> : (
                <div className="flex flex-col sm:flex-row gap-6 sm:items-center">
                  <div className="relative size-28 shrink-0" role="img" aria-label={`Security score ${data.score} of 100`}>
                    <svg viewBox="0 0 36 36" className="size-28 -rotate-90">
                      <circle cx="18" cy="18" r="15.5" fill="none" stroke="var(--surface-3)" strokeWidth="3" />
                      <circle cx="18" cy="18" r="15.5" fill="none" stroke={`var(--${scoreTone === "info" ? "accent" : scoreTone})`} strokeWidth="3"
                        strokeDasharray={`${(data.score / 100) * 97.4} 97.4`} strokeLinecap="round" className="transition-[stroke-dasharray] duration-700" />
                    </svg>
                    <div className="absolute inset-0 grid place-items-center text-center">
                      <div><div className="text-2xl font-semibold tabular-nums">{data.score}</div><div className="text-[10.5px] text-faint -mt-0.5">of 100</div></div>
                    </div>
                  </div>
                  <ul className="flex-1 flex flex-col gap-2.5">
                    {data.checks.map((c) => (
                      <li key={c.key} className="flex items-center gap-2.5 text-[13.5px]">
                        {c.ok ? <CheckCircle2 className="size-4 text-ok" /> : <Circle className="size-4 text-warn" />}
                        <span className={c.ok ? "" : "text-muted"}>{c.label}</span>
                        {!c.ok && c.key === "recovery" && <Link to="/app/recovery" className="ml-auto text-[12.5px] text-accent hover:underline">Fix</Link>}
                        {!c.ok && c.key === "delivery" && <Link to="/app/telegram" className="ml-auto text-[12.5px] text-accent hover:underline">Check</Link>}
                        {!c.ok && c.key === "sessions" && <Link to="/app/sessions" className="ml-auto text-[12.5px] text-accent hover:underline">Review</Link>}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </Card>
            <Card>
              <CardHeader title="Telegram second factor" icon={<Send className="size-4" />} actions={<Link to="/app/telegram" className="text-[12.5px] text-accent hover:underline">Manage</Link>} />
              {loading || !data ? <SkeletonRows rows={2} /> : data.telegram ? (
                <div className="flex flex-col gap-3">
                  <div className="flex items-center gap-3">
                    <div className="grid place-items-center size-10 rounded-full bg-accent-soft text-accent font-semibold">{data.telegram.display_name.slice(0, 1)}</div>
                    <div className="min-w-0">
                      <div className="text-sm font-semibold truncate">{data.telegram.display_name}</div>
                      <div className="text-[12px] text-muted font-mono">{data.telegram.username ? `@${data.telegram.username} · ` : ""}ID {data.telegram.id_hint}</div>
                    </div>
                  </div>
                  <div className="flex items-center justify-between text-[12.5px] text-muted">
                    {deliveryBadge(data.telegram.delivery_status)}
                    <span>Linked {relTime(data.telegram.linked_at)}</span>
                  </div>
                </div>
              ) : <EmptyState title="Not linked" description="Link Telegram to enable two-factor authentication." action={<Link to="/app/telegram" className="text-accent text-sm">Link now</Link>} />}
            </Card>
          </div>

          <div className="grid gap-4 grid-cols-2 lg:grid-cols-4">
            <Stat loading={loading} label="Active sessions" value={data?.active_sessions ?? "–"} icon={<Monitor className="size-3.5" />} hint={<Link to="/app/sessions" className="hover:text-fg">View sessions →</Link>} />
            <Stat loading={loading} label="Recovery codes left" value={data ? `${data.recovery_codes.remaining}/${data.recovery_codes.total}` : "–"} tone={data && data.recovery_codes.remaining < 3 ? "warn" : undefined} icon={<LifeBuoy className="size-3.5" />} hint="Single-use backups" />
            <Stat loading={loading} label="Known devices" value={data?.known_devices ?? "–"} icon={<Laptop className="size-3.5" />} hint="Devices that completed 2FA" />
            <Stat loading={loading} label="Last sign-in" value={<span className="text-[18px]">{relTime(data?.last_login_at)}</span>} icon={<Clock className="size-3.5" />} hint={`Password changed ${relTime(data?.password_changed_at)}`} />
          </div>

          {data?.last_failure && (
            <Alert tone="warn" icon={<AlertTriangle className="size-4" />} title="Recent failed attempt">
              {eventLabel(data.last_failure.type)} from <Mono>{data.last_failure.ip || "unknown IP"}</Mono> {relTime(data.last_failure.created_at)}. If this wasn't you, consider changing your password.
            </Alert>
          )}

          <Card>
            <CardHeader title="Recent activity" subtitle="Sign-ins and security changes on your account" actions={<Link to="/app/activity" className="text-[12.5px] text-accent hover:underline">View all</Link>} />
            {activity.loading ? <SkeletonRows rows={4} /> : !activity.data?.events.length ? <EmptyState title="No activity yet" /> : <EventList events={activity.data.events} />}
          </Card>
        </div>
      )}
    </>
  );
}

function EventList({ events }: { events: AuditEventT[] }) {
  return (
    <ul className="divide-y divide-[var(--border)] -my-1">
      {events.map((e) => (
        <li key={e.id} className="flex items-center gap-3 py-2.5">
          <span className={cx("grid place-items-center size-7 rounded-lg shrink-0", e.outcome === "failure" ? "bg-crit-soft text-crit" : "bg-surface-2 text-muted")}>
            {e.outcome === "failure" ? <XCircle className="size-3.5" /> : <CheckCircle2 className="size-3.5" />}
          </span>
          <div className="min-w-0 flex-1">
            <div className="text-[13.5px] truncate">{eventLabel(e.type)} {e.is_demo && <Badge tone="neutral">demo</Badge>}</div>
            <div className="text-[12px] text-faint font-mono truncate">{e.ip || "—"}</div>
          </div>
          {e.severity !== "info" && <Badge tone={severityTone(e.severity)}>{e.severity}</Badge>}
          <time className="text-[12px] text-muted whitespace-nowrap" dateTime={e.created_at} title={dateTime(e.created_at)}>{relTime(e.created_at)}</time>
        </li>
      ))}
    </ul>
  );
}

/* ---------------- Telegram settings ---------------- */
export function TelegramPage() {
  const { refresh } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const confirm = useConfirm();
  const { data, loading, error, reload } = useApiData<Overview>("/api/account/overview");
  const [testing, setTesting] = useState(false);

  const test = async () => {
    setTesting(true);
    try {
      const r = await api.post<{ delivery: { status: string; error_class: string | null } }>("/api/account/test-notification");
      if (r.delivery.status === "sent") toast({ tone: "ok", title: "Test message sent", body: "Check your Telegram." });
      else toast({ tone: "crit", title: "Delivery failed", body: r.delivery.error_class === "blocked" ? "The bot appears to be blocked. Open it in Telegram and press Start." : "Telegram did not accept the message." });
      reload();
    } catch (e) { toast({ tone: "crit", title: "Could not send", body: (e as ApiError).message }); } finally { setTesting(false); }
  };

  const unlink = async () => {
    const ok = await confirm({ title: "Unlink Telegram?", danger: true, confirmLabel: "Unlink Telegram",
      body: <>Two-factor authentication will be turned off, your recovery codes will stop working, and all other sessions will be signed out. You'll need to link a Telegram account again before you can use your account normally.</> });
    if (!ok.ok) return;
    try {
      await api.del("/api/telegram/link");
      await refresh();
      toast({ tone: "warn", title: "Telegram unlinked", body: "Link a Telegram account to re-enable two-factor authentication." });
      navigate("/setup/telegram", { replace: true });
    } catch (e) { toast({ tone: "crit", title: "Unlink failed", body: (e as ApiError).message }); }
  };

  return (
    <>
      <PageHeader eyebrow="Second factor" title="Telegram" description="Your linked Telegram account receives verification codes and security alerts." />
      {error ? <Card><ErrorState message={error} onRetry={reload} /></Card> : loading || !data ? <Card><SkeletonRows rows={3} /></Card> : data.telegram ? (
        <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
          <Card>
            <CardHeader title="Linked account" icon={<Send className="size-4" />} actions={deliveryBadge(data.telegram.delivery_status)} />
            <dl className="grid grid-cols-[140px_1fr] gap-y-3 text-[13.5px]">
              <dt className="text-muted">Name</dt><dd className="font-medium">{data.telegram.display_name}</dd>
              <dt className="text-muted">Username</dt><dd>{data.telegram.username ? `@${data.telegram.username}` : <span className="text-faint">none</span>} <span className="text-faint text-[12px]">(display only)</span></dd>
              <dt className="text-muted">Telegram ID</dt><dd><Mono>{data.telegram.id_hint}</Mono> <span className="text-faint text-[12px]">(identity binding)</span></dd>
              <dt className="text-muted">Linked</dt><dd>{dateTime(data.telegram.linked_at)}</dd>
              <dt className="text-muted">Last delivery</dt><dd>{relTime(data.telegram.last_delivery_at)}</dd>
            </dl>
            {data.telegram.delivery_status !== "ok" && (
              <div className="mt-4"><Alert tone="crit" title="Messages aren't reaching you">Open the bot in Telegram and press <strong>Start</strong> (or unblock it), then send a test message. Until delivery works you can sign in with a recovery code.</Alert></div>
            )}
            <div className="flex flex-wrap gap-2 mt-5 pt-4 border-t border-line">
              <Button variant="secondary" icon={<Bell className="size-4" />} loading={testing} onClick={test}>Send test message</Button>
              <Button variant="ghost" className="text-crit hover:text-crit" icon={<Unlink className="size-4" />} onClick={unlink}>Unlink Telegram</Button>
            </div>
          </Card>
          <Card>
            <CardHeader title="Good to know" />
            <ul className="flex flex-col gap-3 text-[13px] text-muted leading-relaxed">
              <li>Bot chats are Telegram <strong className="text-fg">cloud chats</strong>, not end-to-end encrypted. Protect your Telegram account with a passcode and Telegram's own two-step verification.</li>
              <li>If your Telegram account is compromised, unlink it here and change your password.</li>
              <li>Changing your Telegram @username doesn't affect linking — we bind to the permanent numeric ID.</li>
              <li>To switch to a different Telegram account, unlink first and then link the new one.</li>
            </ul>
          </Card>
        </div>
      ) : (
        <Card className="max-w-2xl"><CardHeader title="Link Telegram" /><LinkWizard onComplete={() => { reload(); navigate("/app"); }} /></Card>
      )}
    </>
  );
}

export function SetupTelegramPage() {
  const navigate = useNavigate();
  const { me, logout } = useAuth();
  return (
    <div className="min-h-screen grid-backdrop grid place-items-center px-4 py-10">
      <div className="w-full max-w-xl animate-rise">
        <div className="mb-6 flex items-center justify-between">
          <div>
            <div className="eyebrow mb-1">Step 2 of 2 · Account setup</div>
            <h1 className="text-2xl font-semibold tracking-tight">Link your Telegram account</h1>
            <p className="text-sm text-muted mt-1">Signed in as <strong className="text-fg">{me?.user.username}</strong>. Two-factor authentication is required before you can use SentinelGate.</p>
          </div>
        </div>
        <Card><LinkWizard onComplete={() => navigate("/app", { replace: true })} /></Card>
        <button className="mt-4 text-[13px] text-muted hover:text-fg cursor-pointer inline-flex items-center gap-1.5" onClick={async () => { await logout(); navigate("/login"); }}>
          <LogOut className="size-3.5" />Sign out and finish later
        </button>
      </div>
    </div>
  );
}

/* ---------------- Sessions & devices ---------------- */
export function SessionsPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const sessions = useApiData<{ sessions: SessionT[] }>("/api/account/sessions");
  const devices = useApiData<{ devices: { id: string; label: string; first_seen_at: string; last_seen_at: string; last_ip: string; current: boolean }[] }>("/api/account/devices");

  const revoke = async (s: SessionT) => {
    const ok = await confirm({ title: "Sign out this session?", body: <>{s.device} at <Mono>{s.ip}</Mono> will be signed out immediately.</>, confirmLabel: "Sign out session", danger: true });
    if (!ok.ok) return;
    try { await api.del(`/api/account/sessions/${s.id}`); toast({ tone: "ok", title: "Session signed out" }); sessions.reload(); }
    catch (e) { toast({ tone: "crit", title: "Failed", body: (e as ApiError).message }); }
  };
  const revokeOthers = async () => {
    const ok = await confirm({ title: "Sign out all other sessions?", body: "Every session except this one will be signed out.", confirmLabel: "Sign out others", danger: true });
    if (!ok.ok) return;
    const r = await api.post<{ count: number }>("/api/account/sessions/revoke-others");
    toast({ tone: "ok", title: `${r.count} session${r.count === 1 ? "" : "s"} signed out` });
    sessions.reload();
  };
  const forget = async (id: string, label: string) => {
    const ok = await confirm({ title: "Forget this device?", body: <>“{label}” will be treated as a new device next time, and its sessions will be signed out.</>, confirmLabel: "Forget device", danger: true });
    if (!ok.ok) return;
    await api.del(`/api/account/devices/${id}`);
    toast({ tone: "ok", title: "Device forgotten" });
    devices.reload(); sessions.reload();
  };

  const others = sessions.data?.sessions.filter((s) => !s.current).length ?? 0;
  return (
    <>
      <PageHeader eyebrow="Account" title="Sessions & devices" description="Where your account is signed in right now, and devices that have completed two-factor sign-in."
        actions={<Button variant="secondary" icon={<LogOut className="size-4" />} disabled={!others} onClick={revokeOthers}>Sign out other sessions</Button>} />
      <div className="grid gap-4">
        <Card>
          <CardHeader title="Active sessions" subtitle="Sessions expire after inactivity and after a maximum lifetime." />
          {sessions.error ? <ErrorState message={sessions.error} onRetry={sessions.reload} /> : sessions.loading ? <SkeletonRows rows={3} /> : !sessions.data?.sessions.length ? <EmptyState title="No active sessions" /> : (
            <Table>
              <thead><tr><Th>Device</Th><Th>IP address</Th><Th>Method</Th><Th>Signed in</Th><Th>Last active</Th><Th className="text-right">Action</Th></tr></thead>
              <tbody>
                {sessions.data.sessions.map((s) => (
                  <tr key={s.id} className="hover:bg-surface-2/50">
                    <Td><div className="flex items-center gap-2"><Monitor className="size-4 text-muted" /><span className="font-medium">{s.device}</span>{s.current && <Badge tone="ok" dot>This session</Badge>}</div></Td>
                    <Td><Mono>{s.ip}</Mono></Td>
                    <Td><Badge tone={s.mfa_level === "recovery_code" ? "warn" : "neutral"}>{s.mfa_level === "telegram" ? "Telegram" : s.mfa_level === "recovery_code" ? "Recovery code" : s.mfa_level}</Badge></Td>
                    <Td className="text-muted">{dateTime(s.created_at)}</Td>
                    <Td className="text-muted">{relTime(s.last_seen_at)}</Td>
                    <Td className="text-right">{!s.current && <Button size="sm" variant="ghost" onClick={() => revoke(s)}>Sign out</Button>}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </Card>
        <Card>
          <CardHeader title="Known devices" subtitle="Device recognition is a risk signal only — it never skips the second factor." />
          {devices.loading ? <SkeletonRows rows={2} /> : !devices.data?.devices.length ? <EmptyState icon={<Laptop className="size-5" />} title="No known devices" /> : (
            <ul className="divide-y divide-[var(--border)]">
              {devices.data.devices.map((d) => (
                <li key={d.id} className="flex items-center gap-3 py-3">
                  <Laptop className="size-4 text-muted" />
                  <div className="flex-1 min-w-0">
                    <div className="text-[13.5px] font-medium flex items-center gap-2">{d.label || "Unknown device"}{d.current && <Badge tone="ok">This device</Badge>}</div>
                    <div className="text-[12px] text-faint">First seen {relTime(d.first_seen_at)} · last seen {relTime(d.last_seen_at)} · <span className="font-mono">{d.last_ip}</span></div>
                  </div>
                  <Button variant="ghost" size="sm" aria-label={`Forget ${d.label}`} icon={<Trash2 className="size-3.5" />} onClick={() => forget(d.id, d.label)}>Forget</Button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}

/* ---------------- Activity ---------------- */
export function ActivityPage() {
  const [page, setPage] = useState(1);
  const [outcome, setOutcome] = useState<"all" | "success" | "failure">("all");
  const { data, loading, error, reload } = useApiData<{ events: AuditEventT[]; total: number; page_size: number }>(
    `/api/account/activity${qs({ page, page_size: 20, outcome: outcome === "all" ? undefined : outcome })}`);
  return (
    <>
      <PageHeader eyebrow="Account" title="Login activity" description="A record of sign-ins and security changes on your account, kept by the server."
        actions={<Segmented label="Filter by outcome" value={outcome} onChange={(v) => { setOutcome(v); setPage(1); }} options={[{ value: "all", label: "All" }, { value: "success", label: "Successful" }, { value: "failure", label: "Failed" }]} />} />
      <Card>
        {error ? <ErrorState message={error} onRetry={reload} /> : loading ? <SkeletonRows rows={8} /> : !data?.events.length ? <EmptyState title="No events" description="Nothing matches this filter yet." /> : (
          <>
            <Table>
              <thead><tr><Th>Event</Th><Th>Outcome</Th><Th>IP address</Th><Th>Details</Th><Th>When</Th></tr></thead>
              <tbody>
                {data.events.map((e) => (
                  <tr key={e.id} className="hover:bg-surface-2/50">
                    <Td><div className="flex items-center gap-2"><span className="font-medium">{eventLabel(e.type)}</span>{e.severity !== "info" && <Badge tone={severityTone(e.severity)}>{e.severity}</Badge>}</div></Td>
                    <Td><Badge tone={e.outcome === "success" ? "ok" : "crit"} dot>{e.outcome}</Badge></Td>
                    <Td><Mono>{e.ip || "—"}</Mono></Td>
                    <Td className="text-muted text-[12.5px] max-w-[260px] truncate">{detailSummary(e.details)}</Td>
                    <Td className="text-muted whitespace-nowrap" ><time dateTime={e.created_at} title={dateTime(e.created_at)}>{relTime(e.created_at)}</time></Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pagination page={page} pageSize={data.page_size} total={data.total} onPage={setPage} />
          </>
        )}
      </Card>
    </>
  );
}

export function detailSummary(d: Record<string, unknown>) {
  const parts: string[] = [];
  if (Array.isArray(d.risk) && d.risk.length) parts.push(`Risk: ${(d.risk as string[]).join(", ")}`);
  if (d.method) parts.push(`via ${d.method}`);
  if (d.new_device) parts.push("new device");
  if (d.remaining !== undefined) parts.push(`${d.remaining} remaining`);
  if (d.reason) parts.push(String(d.reason));
  if (d.error_class) parts.push(String(d.error_class));
  if (d.count !== undefined) parts.push(`${d.count} affected`);
  return parts.join(" · ") || "—";
}

/* ---------------- Recovery ---------------- */
export function RecoveryPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const { data, loading, error, reload } = useApiData<{ remaining: number; total: number; generated_at: string | null }>("/api/account/recovery-codes");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);

  const regenerate = async () => {
    const ok = await confirm({ title: "Generate new recovery codes?", body: "Your existing recovery codes will stop working immediately. You'll be asked to confirm your password.", confirmLabel: "Generate new codes" });
    if (!ok.ok) return;
    setBusy(true);
    try { const r = await api.post<{ codes: string[] }>("/api/account/recovery-codes/regenerate"); setCodes(r.codes); reload(); }
    catch (e) { const err = e as ApiError; if (err.code !== "reauth_required") toast({ tone: "crit", title: "Could not generate codes", body: err.message }); }
    finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader eyebrow="Account" title="Recovery" description="Recovery codes let you sign in if you lose access to Telegram. Each code works once." />
      <div className="grid gap-4 lg:grid-cols-[1.3fr_1fr]">
        <Card>
          <CardHeader title="Recovery codes" icon={<LifeBuoy className="size-4" />} />
          {error ? <ErrorState message={error} onRetry={reload} /> : loading || !data ? <Skeleton className="h-24" /> : codes ? (
            <RecoveryCodes codes={codes} onDone={() => setCodes(null)} doneLabel="Done" />
          ) : (
            <div className="flex flex-col gap-4">
              <div className="flex items-baseline gap-2"><span className="text-4xl font-semibold tabular-nums">{data.remaining}</span><span className="text-muted">of {data.total} codes remaining</span></div>
              <div className="h-2 rounded-full bg-surface-3 overflow-hidden"><div className={cx("h-full rounded-full", data.remaining < 3 ? "bg-warn" : "bg-ok")} style={{ width: `${data.total ? (data.remaining / data.total) * 100 : 0}%` }} /></div>
              {data.remaining < 3 && <Alert tone="warn">You're running low on recovery codes. Generate a new set and store it safely.</Alert>}
              <p className="text-[12.5px] text-faint">Generated {dateTime(data.generated_at)}</p>
              <Button className="self-start" variant="secondary" icon={<RefreshCw className="size-4" />} loading={busy} onClick={regenerate}>Generate new codes</Button>
            </div>
          )}
        </Card>
        <Card>
          <CardHeader title="If you lose your phone" icon={<KeyRound className="size-4" />} />
          <ol className="list-decimal pl-5 flex flex-col gap-2 text-[13.5px] text-muted leading-relaxed">
            <li>Sign in with your password, then choose <strong className="text-fg">Use a recovery code</strong>.</li>
            <li>Go to <Link to="/app/telegram" className="text-accent">Telegram</Link> and unlink the lost account (you'll confirm your password).</li>
            <li>Link your new Telegram account and save the new codes.</li>
            <li>Forgot your password too? <Link to="/forgot-password" className="text-accent">Reset it</Link> with a Telegram code <em>and</em> a recovery code.</li>
          </ol>
          <p className="text-[12.5px] text-faint mt-4">There is no support backdoor. Administrators can remove a lost Telegram link, but cannot sign in as you or bypass your password.</p>
        </Card>
      </div>
    </>
  );
}

/* ---------------- Notifications ---------------- */
interface NotificationT { id: string; kind: string; severity: string; title: string; body: string; created_at: string; read: boolean }
export function NotificationsPage() {
  const [unreadOnly, setUnreadOnly] = useState<"all" | "unread">("all");
  const { data, loading, error, reload } = useApiData<{ unread: number; notifications: NotificationT[] }>(`/api/account/notifications${qs({ unread_only: unreadOnly === "unread" })}`);
  const markAll = async () => { await api.post("/api/account/notifications/read-all"); reload(); };
  const markOne = async (id: string) => { await api.post(`/api/account/notifications/${id}/read`); reload(); };
  return (
    <>
      <PageHeader eyebrow="Account" title="Security notifications" description="Alerts about sign-ins and changes to your account. These are also sent to your Telegram."
        actions={<>
          <Segmented label="Filter notifications" value={unreadOnly} onChange={setUnreadOnly} options={[{ value: "all", label: "All" }, { value: "unread", label: "Unread" }]} />
          <Button variant="secondary" size="sm" disabled={!data?.unread} onClick={markAll}>Mark all read</Button>
        </>} />
      <Card pad={false}>
        {error ? <ErrorState message={error} onRetry={reload} /> : loading ? <div className="p-5"><SkeletonRows rows={5} /></div> : !data?.notifications.length ? (
          <EmptyState icon={<BellOff className="size-5" />} title={unreadOnly === "unread" ? "You're all caught up" : "No notifications yet"} description="Security alerts will appear here." />
        ) : (
          <ul className="divide-y divide-[var(--border)]">
            {data.notifications.map((n) => (
              <li key={n.id} className={cx("flex gap-3 px-5 py-4", !n.read && "bg-accent-soft/40")}>
                <span className={cx("mt-0.5 grid place-items-center size-8 rounded-lg shrink-0", n.severity === "critical" ? "bg-crit-soft text-crit" : n.severity === "warning" ? "bg-warn-soft text-warn" : "bg-surface-2 text-muted")}>
                  {n.severity === "info" ? <Bell className="size-4" /> : <AlertTriangle className="size-4" />}
                </span>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2"><span className="text-[13.5px] font-semibold">{n.title}</span>{!n.read && <span className="size-1.5 rounded-full bg-accent" aria-label="Unread" />}</div>
                  <p className="text-[13px] text-muted mt-0.5">{n.body}</p>
                  <time className="text-[12px] text-faint" dateTime={n.created_at}>{dateTime(n.created_at)}</time>
                </div>
                {!n.read && <Button variant="ghost" size="sm" onClick={() => markOne(n.id)}>Mark read</Button>}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}

/* ---------------- Password ---------------- */
export function PasswordPage() {
  const toast = useToast();
  const [form, setForm] = useState({ current: "", next: "", confirm: "" });
  const [fields, setFields] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (form.next !== form.confirm) { setFields({ confirm: "Passwords do not match." }); return; }
    setBusy(true); setFields({});
    try {
      const r = await api.post<{ sessions_revoked: number }>("/api/auth/password/change", { current_password: form.current, new_password: form.next });
      toast({ tone: "ok", title: "Password changed", body: `${r.sessions_revoked} other session(s) were signed out.` });
      setForm({ current: "", next: "", confirm: "" });
    } catch (err) {
      const e2 = err as ApiError;
      setFields(Object.keys(e2.fields).length ? e2.fields : { current_password: e2.message });
    } finally { setBusy(false); }
  };
  return (
    <>
      <PageHeader eyebrow="Account" title="Password" description="Changing your password signs out every other session and notifies your Telegram." />
      <Card className="max-w-xl">
        <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
          <Field label="Current password" type="password" autoComplete="current-password" value={form.current} onChange={(e) => setForm({ ...form, current: e.target.value })} error={fields.current_password} required />
          <Field label="New password" type="password" autoComplete="new-password" value={form.next} onChange={(e) => setForm({ ...form, next: e.target.value })} error={fields.new_password} hint="At least 12 characters. Long passphrases are best." required />
          <Field label="Confirm new password" type="password" autoComplete="new-password" value={form.confirm} onChange={(e) => setForm({ ...form, confirm: e.target.value })} error={fields.confirm} required />
          <Button type="submit" className="self-start" loading={busy} disabled={!form.current || !form.next}>Change password</Button>
        </form>
      </Card>
    </>
  );
}
