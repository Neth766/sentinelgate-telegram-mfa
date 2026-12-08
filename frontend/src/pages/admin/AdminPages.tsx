import { Fragment, useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  Activity, AlertOctagon, Ban, CheckCircle2, ChevronDown, ChevronRight, Clock, Database, FlaskConical, LogOut, MailWarning,
  Monitor, RefreshCw, RotateCw, Search, Send, ShieldAlert, ShieldCheck, Unlink, UserCheck, Users, XCircle,
} from "lucide-react";
import {
  Alert, Badge, Button, Card, CardHeader, EmptyState, ErrorState, Mono, PageHeader, Pagination, Segmented, Select,
  SkeletonRows, Skeleton, Stat, Table, Td, Th, cx, severityTone,
} from "../../components/ui";
import { useConfirm, useToast } from "../../components/feedback";
import { ApiError, api, qs } from "../../lib/api";
import { dateTime, eventLabel, relTime } from "../../lib/format";
import { useApiData, useAuth } from "../../lib/hooks";
import type { AuditEventT, SessionT } from "../../lib/types";
import { detailSummary } from "../app/UserPages";

function useDebounced<T>(v: T, ms = 300) {
  const [d, setD] = useState(v);
  useEffect(() => { const t = setTimeout(() => setD(v), ms); return () => clearTimeout(t); }, [v, ms]);
  return d;
}

function SearchBox({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder: string }) {
  return (
    <div className="relative">
      <Search className="size-4 text-faint absolute left-3 top-1/2 -translate-y-1/2" />
      <input type="search" aria-label={placeholder} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder}
        className="h-9 w-full sm:w-72 pl-9 pr-3 rounded-[var(--radius-md)] bg-surface-2 border border-line hover:border-line-strong focus:border-accent outline-none text-[13px]" />
    </div>
  );
}

/* ---------------- Overview ---------------- */
interface AdminOverview {
  window_days: number;
  has_demo_data: boolean;
  metrics: Record<string, number>;
  series: { date: string; success: number; failure: number; suspicious: number }[];
  recent_events: AuditEventT[];
}

function ChartTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null;
  return (
    <div className="surface px-3 py-2 text-[12px]">
      <div className="font-medium mb-1">{new Date(label).toLocaleDateString(undefined, { month: "short", day: "numeric", weekday: "short" })}</div>
      {payload.map((p: any) => (
        <div key={p.dataKey} className="flex items-center gap-2"><span className="size-2 rounded-full" style={{ background: p.color }} /><span className="text-muted capitalize w-20">{p.dataKey}</span><span className="tabular-nums font-medium">{p.value}</span></div>
      ))}
    </div>
  );
}

export function AdminOverviewPage() {
  const [days, setDays] = useState<"7" | "14" | "30">("14");
  const [includeDemo, setIncludeDemo] = useState(true);
  const { data, loading, error, reload } = useApiData<AdminOverview>(`/api/admin/overview${qs({ days, include_demo: includeDemo })}`);
  const m = data?.metrics;
  const [series, setSeries] = useState({ success: true, failure: true, suspicious: true });

  return (
    <>
      <PageHeader eyebrow="Administration" title="Security operations" description="Authentication health and threats across all accounts."
        actions={<>
          <Segmented label="Time window" value={days} onChange={setDays} options={[{ value: "7", label: "7d" }, { value: "14", label: "14d" }, { value: "30", label: "30d" }]} />
          <Button variant="secondary" size="sm" icon={<RefreshCw className="size-3.5" />} onClick={reload}>Refresh</Button>
        </>} />
      {data?.has_demo_data && (
        <div className="mb-4">
          <Alert tone="warn" icon={<FlaskConical className="size-4" />} title="Demonstration data present">
            Some users and events were created by <code>seed-demo</code> and are flagged as demo data.{" "}
            <button className="underline cursor-pointer" onClick={() => setIncludeDemo((v) => !v)}>{includeDemo ? "Hide demo data" : "Include demo data"}</button>
          </Alert>
        </div>
      )}
      {error ? <Card><ErrorState message={error} onRetry={reload} /></Card> : (
        <div className="grid gap-4">
          <div className="grid gap-4 grid-cols-2 lg:grid-cols-4">
            <Stat loading={loading} label="Registered users" value={m?.total_users ?? 0} icon={<Users className="size-3.5" />} hint={`${m?.linked_telegram ?? 0} with Telegram linked`} />
            <Stat loading={loading} label="Successful sign-ins" value={m?.successful_auth ?? 0} tone="ok" icon={<CheckCircle2 className="size-3.5" />} hint={`Last ${days} days`} />
            <Stat loading={loading} label="Failed authentications" value={m?.failed_auth ?? 0} tone="crit" icon={<XCircle className="size-3.5" />} hint="Password, OTP & recovery" />
            <Stat loading={loading} label="Suspicious activity" value={m?.suspicious ?? 0} tone="warn" icon={<ShieldAlert className="size-3.5" />} hint="Denials, lockouts, replays" />
            <Stat loading={loading} label="Active sessions" value={m?.active_sessions ?? 0} icon={<Monitor className="size-3.5" />} hint="Right now" />
            <Stat loading={loading} label="Expired challenges" value={m?.expired_challenges ?? 0} icon={<Clock className="size-3.5" />} hint="Codes never used" />
            <Stat loading={loading} label="Delivery failures" value={m?.delivery_failures ?? 0} tone={m?.delivery_failures ? "crit" : undefined} icon={<MailWarning className="size-3.5" />} hint="Telegram send errors" />
            <Stat loading={loading} label="OTP re-sends" value={m?.otp_resends ?? 0} icon={<RotateCw className="size-3.5" />} hint="Repeated code requests" />
          </div>

          <div className="grid gap-4 lg:grid-cols-[1.6fr_1fr]">
            <Card>
              <CardHeader title="Authentication activity" subtitle="Daily totals" icon={<Activity className="size-4" />}
                actions={<div className="flex gap-1">
                  {([["success", "Success", "var(--chart-1)"], ["failure", "Failed", "var(--chart-2)"], ["suspicious", "Suspicious", "var(--chart-3)"]] as const).map(([k, l, c]) => (
                    <button key={k} aria-pressed={series[k]} onClick={() => setSeries((s) => ({ ...s, [k]: !s[k] }))}
                      className={cx("flex items-center gap-1.5 h-7 px-2 rounded-md text-[12px] cursor-pointer border", series[k] ? "border-line bg-surface-2" : "border-transparent text-faint line-through")}>
                      <span className="size-2 rounded-full" style={{ background: c }} />{l}
                    </button>
                  ))}
                </div>} />
              {loading || !data ? <Skeleton className="h-64" /> : (
                <div className="h-64 -ml-3" role="img" aria-label="Chart of successful, failed and suspicious authentications per day">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={data.series} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                      <defs>
                        {["1", "2", "3"].map((n) => (
                          <linearGradient key={n} id={`g${n}`} x1="0" x2="0" y1="0" y2="1">
                            <stop offset="0%" stopColor={`var(--chart-${n})`} stopOpacity={0.28} />
                            <stop offset="100%" stopColor={`var(--chart-${n})`} stopOpacity={0} />
                          </linearGradient>
                        ))}
                      </defs>
                      <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" vertical={false} />
                      <XAxis dataKey="date" tickFormatter={(d) => new Date(d).toLocaleDateString(undefined, { month: "short", day: "numeric" })} tick={{ fill: "var(--text-faint)", fontSize: 11 }} axisLine={false} tickLine={false} minTickGap={24} />
                      <YAxis allowDecimals={false} tick={{ fill: "var(--text-faint)", fontSize: 11 }} axisLine={false} tickLine={false} width={36} />
                      <Tooltip content={<ChartTooltip />} cursor={{ stroke: "var(--border-strong)" }} />
                      {series.success && <Area type="monotone" dataKey="success" stroke="var(--chart-1)" strokeWidth={2} fill="url(#g1)" />}
                      {series.failure && <Area type="monotone" dataKey="failure" stroke="var(--chart-2)" strokeWidth={2} fill="url(#g2)" />}
                      {series.suspicious && <Area type="monotone" dataKey="suspicious" stroke="var(--chart-3)" strokeWidth={2} fill="url(#g3)" />}
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>
            <Card>
              <CardHeader title="Recent security events" subtitle="Warnings and critical" icon={<AlertOctagon className="size-4" />} actions={<Link to="/admin/audit?severity=critical" className="text-[12.5px] text-accent hover:underline">Investigate</Link>} />
              {loading || !data ? <SkeletonRows rows={5} /> : !data.recent_events.length ? <EmptyState icon={<ShieldCheck className="size-5" />} title="All quiet" description="No warnings in this window." /> : (
                <ul className="flex flex-col gap-1 -mx-2">
                  {data.recent_events.map((e) => (
                    <li key={e.id}>
                      <Link to={e.subject ? `/admin/users/${e.subject.id}` : "/admin/audit"} className="flex items-start gap-2.5 p-2 rounded-lg hover:bg-surface-2">
                        <span className={cx("mt-1 size-2 rounded-full shrink-0", e.severity === "critical" ? "bg-crit" : "bg-warn")} />
                        <div className="min-w-0 flex-1">
                          <div className="text-[13px] font-medium truncate">{eventLabel(e.type)} {e.is_demo && <Badge>demo</Badge>}</div>
                          <div className="text-[12px] text-faint truncate">{e.subject?.username ?? "unknown user"} · <span className="font-mono">{e.ip || "—"}</span></div>
                        </div>
                        <time className="text-[11.5px] text-muted whitespace-nowrap" dateTime={e.created_at}>{relTime(e.created_at)}</time>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        </div>
      )}
    </>
  );
}

/* ---------------- Users ---------------- */
interface AdminUser {
  id: string; username: string; email: string; display_name: string; role: string; is_active: boolean; is_demo: boolean;
  mfa_enabled: boolean; created_at: string; last_login_at: string | null; active_sessions: number;
  telegram: { display_name: string; username: string | null; id_hint: string; delivery_status: string; linked_at: string } | null;
}

export function AdminUsersPage() {
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  useEffect(() => setPage(1), [dq, status]);
  const { data, loading, error, reload } = useApiData<{ users: AdminUser[]; total: number; page_size: number }>(`/api/admin/users${qs({ q: dq, status, page, page_size: 20 })}`);
  return (
    <>
      <PageHeader eyebrow="Administration" title="Users" description="Accounts, their second-factor status and active sessions."
        actions={<>
          <SearchBox value={q} onChange={setQ} placeholder="Search username, email or name" />
          <Select label="Filter by status" value={status} onChange={setStatus} options={[{ value: "", label: "All users" }, { value: "active", label: "Active" }, { value: "disabled", label: "Disabled" }, { value: "unlinked", label: "No Telegram" }]} />
        </>} />
      <Card>
        {error ? <ErrorState message={error} onRetry={reload} /> : loading ? <SkeletonRows rows={6} /> : !data?.users.length ? <EmptyState icon={<Users className="size-5" />} title="No users found" description={q ? "Try a different search." : undefined} /> : (
          <>
            <Table>
              <thead><tr><Th>User</Th><Th>Status</Th><Th>Telegram</Th><Th>Sessions</Th><Th>Last sign-in</Th><Th /></tr></thead>
              <tbody>
                {data.users.map((u) => (
                  <tr key={u.id} className="hover:bg-surface-2/50">
                    <Td>
                      <Link to={`/admin/users/${u.id}`} className="flex items-center gap-2.5 group">
                        <span className="grid place-items-center size-8 rounded-full bg-surface-3 text-[11.5px] font-semibold">{u.username.slice(0, 2).toUpperCase()}</span>
                        <span className="min-w-0">
                          <span className="flex items-center gap-1.5 font-medium group-hover:text-accent">{u.username}{u.role === "admin" && <Badge tone="info">admin</Badge>}{u.is_demo && <Badge>demo</Badge>}</span>
                          <span className="block text-[12px] text-faint">{u.email}</span>
                        </span>
                      </Link>
                    </Td>
                    <Td>{u.is_active ? <Badge tone="ok" dot>Active</Badge> : <Badge tone="crit" dot>Disabled</Badge>}</Td>
                    <Td>{u.telegram ? <span className="flex items-center gap-1.5"><Badge tone={u.telegram.delivery_status === "ok" ? "neutral" : "warn"}>{u.telegram.username ? `@${u.telegram.username}` : u.telegram.display_name}</Badge></span> : <Badge tone="warn">Not linked</Badge>}</Td>
                    <Td className="tabular-nums">{u.active_sessions}</Td>
                    <Td className="text-muted">{relTime(u.last_login_at)}</Td>
                    <Td className="text-right"><Link to={`/admin/users/${u.id}`} aria-label={`Open ${u.username}`} className="inline-grid place-items-center size-8 rounded-lg text-muted hover:bg-surface-2"><ChevronRight className="size-4" /></Link></Td>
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

interface AdminUserDetail extends AdminUser {
  disabled_reason: string | null;
  recovery_codes_remaining: number;
  pending_transactions: number;
  sessions: SessionT[];
  devices: { id: string; label: string; last_ip: string; last_seen_at: string }[];
  events: AuditEventT[];
}

export function AdminUserDetailPage() {
  const { id } = useParams();
  const { me } = useAuth();
  const toast = useToast();
  const confirm = useConfirm();
  const { data, loading, error, reload } = useApiData<AdminUserDetail>(`/api/admin/users/${id}`);
  const self = data && me?.user.id === data.id;

  const act = async (fn: () => Promise<unknown>, success: string) => {
    try { await fn(); toast({ tone: "ok", title: success }); reload(); }
    catch (e) { const err = e as ApiError; if (err.code !== "reauth_required") toast({ tone: "crit", title: "Action failed", body: err.message }); }
  };

  if (error) return <Card><ErrorState message={error} onRetry={reload} /></Card>;
  if (loading || !data) return <><Skeleton className="h-8 w-60 mb-6" /><Card><SkeletonRows rows={6} /></Card></>;

  return (
    <>
      <div className="mb-2"><Link to="/admin/users" className="text-[13px] text-muted hover:text-fg">← All users</Link></div>
      <PageHeader eyebrow="User security profile" title={data.username}
        description={<span className="flex flex-wrap items-center gap-2">{data.email}{data.role === "admin" && <Badge tone="info">admin</Badge>}{data.is_active ? <Badge tone="ok" dot>Active</Badge> : <Badge tone="crit" dot>Disabled</Badge>}{data.is_demo && <Badge>demo</Badge>}</span>}
        actions={<>
          <Button variant="secondary" icon={<LogOut className="size-4" />} disabled={!data.sessions.length}
            onClick={async () => { const r = await confirm({ title: `Sign out all of ${data.username}'s sessions?`, body: "Every active session will be revoked. The user is notified.", requireReason: true, danger: true, confirmLabel: "Revoke sessions" }); if (r.ok) act(() => api.post(`/api/admin/users/${data.id}/sessions/revoke-all`, { reason: r.reason }), "Sessions revoked"); }}>
            Revoke sessions
          </Button>
          {!self && (data.is_active ? (
            <Button variant="danger" icon={<Ban className="size-4" />}
              onClick={async () => { const r = await confirm({ title: `Disable ${data.username}?`, body: "The user will be signed out everywhere and unable to sign in until re-enabled.", requireReason: true, danger: true, confirmLabel: "Disable account" }); if (r.ok) act(() => api.post(`/api/admin/users/${data.id}/disable`, { reason: r.reason }), "Account disabled"); }}>
              Disable
            </Button>
          ) : (
            <Button icon={<UserCheck className="size-4" />}
              onClick={async () => { const r = await confirm({ title: `Re-enable ${data.username}?`, body: "The user will be able to sign in again.", requireReason: true, confirmLabel: "Enable account" }); if (r.ok) act(() => api.post(`/api/admin/users/${data.id}/enable`, { reason: r.reason }), "Account enabled"); }}>
              Enable
            </Button>
          ))}
        </>} />
      {data.disabled_reason && <div className="mb-4"><Alert tone="crit" title="Account disabled">{data.disabled_reason}</Alert></div>}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader title="Second factor" icon={<Send className="size-4" />} />
          {data.telegram ? (
            <div className="flex flex-col gap-3 text-[13.5px]">
              <dl className="grid grid-cols-[110px_1fr] gap-y-2">
                <dt className="text-muted">Name</dt><dd>{data.telegram.display_name}</dd>
                <dt className="text-muted">Username</dt><dd>{data.telegram.username ? `@${data.telegram.username}` : "—"}</dd>
                <dt className="text-muted">ID</dt><dd><Mono>{data.telegram.id_hint}</Mono></dd>
                <dt className="text-muted">Delivery</dt><dd><Badge tone={data.telegram.delivery_status === "ok" ? "ok" : "crit"} dot>{data.telegram.delivery_status}</Badge></dd>
                <dt className="text-muted">Linked</dt><dd>{relTime(data.telegram.linked_at)}</dd>
              </dl>
              {!self && (
                <Button variant="ghost" size="sm" className="self-start text-crit hover:text-crit" icon={<Unlink className="size-3.5" />}
                  onClick={async () => { const r = await confirm({ title: "Unlink this user's Telegram?", danger: true, requireReason: true, confirmLabel: "Unlink Telegram",
                    body: <>Use only for a <strong>verified</strong> lost-device request. All sessions are revoked and recovery codes invalidated. This does <strong>not</strong> sign anyone in: the user must still know their password and will be required to link a new Telegram account.</> });
                    if (r.ok) act(() => api.post(`/api/admin/users/${data.id}/telegram/unlink`, { reason: r.reason }), "Telegram unlinked"); }}>
                  Unlink Telegram
                </Button>
              )}
            </div>
          ) : <EmptyState title="Not linked" description="This account has not completed two-factor enrolment." />}
        </Card>
        <Card>
          <CardHeader title="Recovery & state" icon={<ShieldCheck className="size-4" />} />
          <dl className="grid grid-cols-[150px_1fr] gap-y-2 text-[13.5px]">
            <dt className="text-muted">Recovery codes</dt><dd className="tabular-nums">{data.recovery_codes_remaining} remaining</dd>
            <dt className="text-muted">Pending sign-ins</dt><dd className="tabular-nums">{data.pending_transactions}</dd>
            <dt className="text-muted">Created</dt><dd>{dateTime(data.created_at)}</dd>
            <dt className="text-muted">Last sign-in</dt><dd>{dateTime(data.last_login_at)}</dd>
          </dl>
          <p className="text-[12px] text-faint mt-4">Recovery codes and OTPs are stored as keyed MACs and can't be viewed by anyone.</p>
        </Card>
        <Card>
          <CardHeader title="Known devices" icon={<Monitor className="size-4" />} />
          {!data.devices.length ? <p className="text-[13px] text-muted">None</p> : (
            <ul className="flex flex-col gap-2 text-[13px]">{data.devices.map((d) => <li key={d.id}><div className="font-medium">{d.label || "Unknown"}</div><div className="text-[12px] text-faint"><span className="font-mono">{d.last_ip}</span> · {relTime(d.last_seen_at)}</div></li>)}</ul>
          )}
        </Card>
      </div>
      <Card className="mt-4">
        <CardHeader title="Active sessions" />
        {!data.sessions.length ? <EmptyState title="No active sessions" /> : (
          <Table>
            <thead><tr><Th>Device</Th><Th>IP</Th><Th>Method</Th><Th>Last active</Th><Th className="text-right">Action</Th></tr></thead>
            <tbody>{data.sessions.map((s) => (
              <tr key={s.id}>
                <Td className="font-medium">{s.device}</Td><Td><Mono>{s.ip}</Mono></Td><Td><Badge>{s.mfa_level}</Badge></Td><Td className="text-muted">{relTime(s.last_seen_at)}</Td>
                <Td className="text-right"><Button size="sm" variant="ghost" onClick={async () => { const r = await confirm({ title: "Revoke this session?", body: `${s.device} (${s.ip}) will be signed out.`, danger: true, confirmLabel: "Revoke" }); if (r.ok) act(() => api.del(`/api/admin/sessions/${s.id}`), "Session revoked"); }}>Revoke</Button></Td>
              </tr>))}</tbody>
          </Table>
        )}
      </Card>
      <Card className="mt-4">
        <CardHeader title="Security history" subtitle="Last 50 events" actions={<Link to={`/admin/audit?user=${data.id}`} className="text-[12.5px] text-accent hover:underline">Open in audit log</Link>} />
        <EventTable events={data.events} />
      </Card>
    </>
  );
}

/* ---------------- Audit log ---------------- */
function EventTable({ events }: { events: AuditEventT[] }) {
  const [open, setOpen] = useState<string | null>(null);
  if (!events.length) return <EmptyState title="No events match" description="Adjust the filters or search terms." />;
  return (
    <Table>
      <thead><tr><Th className="w-8" /><Th>Time</Th><Th>Event</Th><Th>Severity</Th><Th>User</Th><Th>IP</Th><Th>Summary</Th></tr></thead>
      <tbody>
        {events.map((e) => (
          <Fragment key={e.id}>
            <tr className={cx("hover:bg-surface-2/50 cursor-pointer", open === e.id && "bg-surface-2/60")} onClick={() => setOpen(open === e.id ? null : e.id)}>
              <Td><button aria-expanded={open === e.id} aria-label="Toggle event details" className="text-muted cursor-pointer">{open === e.id ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}</button></Td>
              <Td className="whitespace-nowrap text-muted"><time dateTime={e.created_at} title={dateTime(e.created_at)}>{dateTime(e.created_at)}</time></Td>
              <Td><div className="flex items-center gap-1.5"><span className="font-medium">{eventLabel(e.type)}</span>{e.outcome === "failure" && <XCircle className="size-3.5 text-crit" aria-label="failure" />}{e.is_demo && <Badge>demo</Badge>}</div><div className="font-mono text-[11px] text-faint">{e.type}</div></Td>
              <Td><Badge tone={severityTone(e.severity)} dot>{e.severity}</Badge></Td>
              <Td>{e.subject ? <Link onClick={(ev) => ev.stopPropagation()} to={`/admin/users/${e.subject.id}`} className="hover:text-accent">{e.subject.username}</Link> : <span className="text-faint">—</span>}</Td>
              <Td><Mono>{e.ip || "—"}</Mono></Td>
              <Td className="text-muted text-[12.5px] max-w-[220px] truncate">{detailSummary(e.details)}</Td>
            </tr>
            {open === e.id && (
              <tr><td colSpan={7} className="px-5 pb-4 pt-1 border-b border-line bg-surface-2/60">
                <dl className="grid sm:grid-cols-[140px_1fr] gap-y-1.5 text-[12.5px]">
                  <dt className="text-muted">Event ID</dt><dd><Mono>{e.id}</Mono></dd>
                  <dt className="text-muted">Request ID</dt><dd><Mono>{e.request_id || "—"}</Mono></dd>
                  <dt className="text-muted">Actor</dt><dd>{e.actor?.username ?? "—"}</dd>
                  <dt className="text-muted">User agent</dt><dd className="break-all">{e.user_agent || "—"}</dd>
                  <dt className="text-muted">Details</dt><dd><pre className="font-mono text-[12px] whitespace-pre-wrap break-all bg-surface rounded-md border border-line p-2">{JSON.stringify(e.details, null, 2)}</pre></dd>
                </dl>
              </td></tr>
            )}
          </Fragment>
        ))}
      </tbody>
    </Table>
  );
}

export function AdminAuditPage() {
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [severity, setSeverity] = useState(params.get("severity") ?? "");
  const [outcome, setOutcome] = useState("");
  const [type, setType] = useState("");
  const user = params.get("user") ?? "";
  const [includeDemo, setIncludeDemo] = useState(true);
  const [page, setPage] = useState(1);
  useEffect(() => setPage(1), [dq, severity, outcome, type, includeDemo]);
  const { data, loading, error, reload } = useApiData<{ events: AuditEventT[]; total: number; page_size: number; event_types: string[] }>(
    `/api/admin/events${qs({ q: dq, severity, outcome, event_type: type, user, page, page_size: 25, include_demo: includeDemo })}`);
  return (
    <>
      <PageHeader eyebrow="Administration" title="Audit log" description="Every security-relevant action, with secrets redacted at the source." />
      <Card>
        <div className="flex flex-wrap gap-2 mb-4 items-center">
          <SearchBox value={q} onChange={setQ} placeholder="Search events, IPs, users…" />
          <Select label="Severity" value={severity} onChange={setSeverity} options={[{ value: "", label: "All severities" }, { value: "info", label: "Info" }, { value: "warning", label: "Warning" }, { value: "critical", label: "Critical" }]} />
          <Select label="Outcome" value={outcome} onChange={setOutcome} options={[{ value: "", label: "All outcomes" }, { value: "success", label: "Success" }, { value: "failure", label: "Failure" }]} />
          <Select label="Event type" value={type} onChange={setType} options={[{ value: "", label: "All event types" }, ...(data?.event_types ?? []).map((t) => ({ value: t, label: eventLabel(t) }))]} />
          <label className="flex items-center gap-2 text-[13px] text-muted ml-auto cursor-pointer"><input type="checkbox" checked={includeDemo} onChange={(e) => setIncludeDemo(e.target.checked)} className="accent-[var(--accent)]" />Include demo data</label>
          {user && <Badge tone="info">Filtered to one user · <button className="underline cursor-pointer" onClick={() => setParams({})}>clear</button></Badge>}
        </div>
        {error ? <ErrorState message={error} onRetry={reload} /> : loading && !data ? <SkeletonRows rows={8} /> : data ? (
          <><div className={cx(loading && "opacity-60 transition-opacity")}><EventTable events={data.events} /></div><Pagination page={page} pageSize={data.page_size} total={data.total} onPage={setPage} /></>
        ) : null}
      </Card>
    </>
  );
}

/* ---------------- Settings & health ---------------- */
interface SettingsView { policy: Record<string, number>; bounds: Record<string, { min: number; max: number }>; editable: string[]; static: Record<string, string | number | boolean> }
interface Health {
  database: { ok: boolean; latency_ms: number; dialect: string };
  telegram: { mode: string; ok: boolean; detail: string; bot_username: string | null; webhook: any; poller: any; identities_with_delivery_problems: number; dev_outbox: boolean };
  deliveries_24h: Record<string, number>;
  environment: string; version: string;
}
const POLICY_LABELS: Record<string, [string, string]> = {
  otp_ttl_seconds: ["OTP lifetime", "seconds"], otp_max_attempts: ["OTP attempts per code", "attempts"],
  resend_cooldown_seconds: ["Resend cooldown", "seconds"], max_resends_per_transaction: ["Resends per sign-in", "resends"],
  login_transaction_ttl_seconds: ["Sign-in transaction lifetime", "seconds"], link_token_ttl_seconds: ["Linking link lifetime", "seconds"],
  login_ip_limit_per_15min: ["Sign-in attempts per IP", "per 15 min"], login_failures_before_delay: ["Free password failures", "before delays"],
  register_ip_limit_per_hour: ["Registrations per IP", "per hour"], account_otp_failures_per_hour: ["OTP failures per account", "per hour"],
};

export function AdminSettingsPage() {
  const toast = useToast();
  const settings = useApiData<SettingsView>("/api/admin/settings");
  const [refreshTick, setRefreshTick] = useState(0);
  const health = useApiData<Health>(`/api/admin/health${refreshTick ? "?refresh=true" : ""}`, [refreshTick]);
  const [draft, setDraft] = useState<Record<string, number>>({});
  const [fieldErr, setFieldErr] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  useEffect(() => { if (settings.data) setDraft(settings.data.policy); }, [settings.data]);
  const dirty = settings.data && Object.keys(draft).some((k) => draft[k] !== settings.data!.policy[k]);

  const save = async () => {
    if (!settings.data) return;
    const changes = Object.fromEntries(Object.entries(draft).filter(([k, v]) => v !== settings.data!.policy[k]));
    setSaving(true); setFieldErr({});
    try { await api.put("/api/admin/settings", { changes }); toast({ tone: "ok", title: "Security policy updated", body: "The change was recorded in the audit log." }); settings.reload(); }
    catch (e) { const err = e as ApiError; setFieldErr(err.fields); if (err.code !== "reauth_required") toast({ tone: "crit", title: "Not saved", body: err.message }); }
    finally { setSaving(false); }
  };

  const h = health.data;
  return (
    <>
      <PageHeader eyebrow="Administration" title="Configuration & health" description="Runtime security policy, static configuration and system health." />
      <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
        <Card>
          <CardHeader title="Security policy" subtitle="Adjustable within enforced safe bounds. Changes require re-authentication and are audited."
            actions={<Button size="sm" disabled={!dirty} loading={saving} onClick={save}>Save changes</Button>} />
          {settings.error ? <ErrorState message={settings.error} onRetry={settings.reload} /> : settings.loading || !settings.data ? <SkeletonRows rows={6} /> : (
            <div className="grid sm:grid-cols-2 gap-x-5 gap-y-4">
              {settings.data.editable.map((k) => {
                const b = settings.data!.bounds[k];
                const [label, unit] = POLICY_LABELS[k] ?? [k, ""];
                const v = draft[k] ?? 0;
                const out = v < b.min || v > b.max;
                return (
                  <div key={k} className="flex flex-col gap-1.5">
                    <label htmlFor={`pol-${k}`} className="text-[13px] font-medium flex justify-between">{label}{draft[k] !== settings.data!.policy[k] && <Badge tone="info">changed</Badge>}</label>
                    <div className="flex items-center gap-2">
                      <input id={`pol-${k}`} type="number" min={b.min} max={b.max} value={v} onChange={(e) => setDraft({ ...draft, [k]: Number(e.target.value) })}
                        aria-invalid={out || !!fieldErr[k]}
                        className={cx("h-9 w-28 rounded-[var(--radius-md)] bg-surface-2 border px-2.5 text-sm tabular-nums outline-none focus:border-accent", out || fieldErr[k] ? "border-crit" : "border-line")} />
                      <span className="text-[12px] text-muted">{unit}</span>
                    </div>
                    <span className={cx("text-[11.5px]", out ? "text-crit" : "text-faint")}>Allowed {b.min}–{b.max}{fieldErr[k] ? ` · ${fieldErr[k]}` : ""}</span>
                  </div>
                );
              })}
            </div>
          )}
        </Card>
        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader title="System health" icon={<Database className="size-4" />} actions={<Button size="sm" variant="ghost" icon={<RefreshCw className="size-3.5" />} onClick={() => setRefreshTick((t) => t + 1)}>Check now</Button>} />
            {health.error ? <ErrorState message={health.error} onRetry={health.reload} /> : !h ? <SkeletonRows rows={4} /> : (
              <ul className="flex flex-col gap-3 text-[13px]">
                <li className="flex items-center justify-between"><span>Database <span className="text-faint">({h.database.dialect})</span></span><Badge tone={h.database.ok ? "ok" : "crit"} dot>{h.database.ok ? `${h.database.latency_ms} ms` : "down"}</Badge></li>
                <li className="flex items-center justify-between gap-3"><span>Telegram Bot API <span className="text-faint">({h.telegram.mode})</span></span><Badge tone={h.telegram.ok ? "ok" : "crit"} dot>{h.telegram.ok ? (h.telegram.bot_username ? `@${h.telegram.bot_username}` : "reachable") : "unreachable"}</Badge></li>
                {!h.telegram.ok && <li><Alert tone="crit">{h.telegram.detail}</Alert></li>}
                {h.telegram.dev_outbox && <li><Alert tone="warn" icon={<FlaskConical className="size-4" />}>Development outbox in use — no real Telegram messages are sent.</Alert></li>}
                {h.telegram.webhook && <li className="flex items-center justify-between"><span>Webhook</span><span className="text-muted">{h.telegram.webhook.url_set ? `set · ${h.telegram.webhook.pending_update_count ?? 0} pending` : "not set"}</span></li>}
                {h.telegram.webhook?.last_error_message && <li><Alert tone="warn">{h.telegram.webhook.last_error_message}</Alert></li>}
                {h.telegram.mode === "polling" && <li className="flex items-center justify-between"><span>Polling worker</span><Badge tone={h.telegram.poller?.running ? "ok" : "crit"} dot>{h.telegram.poller?.running ? `last poll ${relTime(h.telegram.poller.last_poll_at)}` : "stopped"}</Badge></li>}
                <li className="flex items-center justify-between"><span>Users with delivery problems</span><span className="tabular-nums">{h.telegram.identities_with_delivery_problems}</span></li>
                <li className="pt-2 border-t border-line">
                  <div className="text-muted mb-2">Deliveries (24h)</div>
                  <div className="grid grid-cols-4 gap-2 text-center">
                    {(["sent", "failed", "blocked", "pending"] as const).map((k) => (
                      <div key={k} className="rounded-lg bg-surface-2 border border-line py-2"><div className={cx("text-lg font-semibold tabular-nums", k === "failed" || k === "blocked" ? (h.deliveries_24h[k] ? "text-crit" : "") : "")}>{h.deliveries_24h[k] ?? 0}</div><div className="text-[11px] text-faint capitalize">{k}</div></div>
                    ))}
                  </div>
                </li>
              </ul>
            )}
          </Card>
          <Card>
            <CardHeader title="Static configuration" subtitle="Set via environment variables" />
            {!settings.data ? <SkeletonRows rows={4} /> : (
              <dl className="grid grid-cols-[1fr_auto] gap-y-2 text-[12.5px]">
                {Object.entries(settings.data.static).map(([k, v]) => (
                  <Fragment key={k}><dt className="text-muted font-mono">{k}</dt><dd className="text-right">{typeof v === "boolean" ? <Badge tone={v ? "ok" : "neutral"}>{String(v)}</Badge> : <span className="font-mono">{String(v)}</span>}</dd></Fragment>
                ))}
              </dl>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
