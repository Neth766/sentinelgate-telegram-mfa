import { forwardRef, useEffect, useId, useRef, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode } from "react";
import { AlertTriangle, ChevronLeft, ChevronRight, Inbox, Loader2, RefreshCw, X } from "lucide-react";

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

/* ---------- Brand ---------- */
export function Logo({ size = 28, withText = true }: { size?: number; withText?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5 select-none">
      <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
        <rect width="32" height="32" rx="8" fill="var(--surface-3)" />
        <path d="M16 5l9 3.5v7.2c0 5.6-3.8 9.6-9 11.3-5.2-1.7-9-5.7-9-11.3V8.5L16 5z" fill="var(--accent-soft)" stroke="var(--accent)" strokeWidth="2" strokeLinejoin="round" />
        <path d="M11.5 16.2l3.2 3.1 6-6.3" fill="none" stroke="var(--text)" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      {withText && (
        <span className="font-semibold tracking-tight text-[15px]">
          Sentinel<span className="text-accent">Gate</span>
        </span>
      )}
    </span>
  );
}

/* ---------- Buttons ---------- */
type Variant = "primary" | "secondary" | "ghost" | "danger" | "subtle";
const variants: Record<Variant, string> = {
  primary: "bg-accent text-accent-contrast hover:bg-accent-strong border border-transparent",
  secondary: "bg-surface-2 text-fg border border-line hover:border-line-strong hover:bg-surface-3",
  ghost: "text-muted hover:text-fg hover:bg-surface-2 border border-transparent",
  danger: "bg-crit text-white hover:opacity-90 border border-transparent",
  subtle: "bg-accent-soft text-accent hover:brightness-110 border border-transparent",
};

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: "sm" | "md" | "lg";
  loading?: boolean;
  icon?: ReactNode;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "primary", size = "md", loading, icon, className, children, disabled, ...rest }, ref) {
  const sizes = { sm: "h-8 px-3 text-[13px] gap-1.5", md: "h-10 px-4 text-sm gap-2", lg: "h-12 px-5 text-[15px] gap-2" };
  return (
    <button
      ref={ref}
      disabled={disabled || loading}
      className={cx(
        "inline-flex items-center justify-center rounded-[var(--radius-md)] font-medium transition-[background,border,opacity,filter] duration-150 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed whitespace-nowrap",
        variants[variant], sizes[size], className)}
      {...rest}
    >
      {loading ? <Loader2 className="size-4 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  );
});

/* ---------- Form fields ---------- */
interface FieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  error?: string;
  hint?: ReactNode;
  trailing?: ReactNode;
}

export const Field = forwardRef<HTMLInputElement, FieldProps>(function Field(
  { label, error, hint, trailing, className, id, ...rest }, ref) {
  const autoId = useId();
  const fid = id ?? autoId;
  const describedBy = error ? `${fid}-err` : hint ? `${fid}-hint` : undefined;
  return (
    <div className={cx("flex flex-col gap-1.5", className)}>
      <label htmlFor={fid} className="text-[13px] font-medium text-fg">{label}</label>
      <div className="relative">
        <input
          ref={ref}
          id={fid}
          aria-invalid={!!error}
          aria-describedby={describedBy}
          className={cx(
            "w-full h-10 rounded-[var(--radius-md)] bg-surface-2 border px-3 text-sm text-fg placeholder:text-faint transition-colors outline-none",
            "focus:border-accent focus:shadow-[var(--focus)]",
            error ? "border-crit" : "border-line hover:border-line-strong",
            trailing ? "pr-10" : "")}
          {...rest}
        />
        {trailing && <div className="absolute inset-y-0 right-1.5 flex items-center">{trailing}</div>}
      </div>
      {error ? (
        <p id={`${fid}-err`} role="alert" className="text-[12.5px] text-crit">{error}</p>
      ) : hint ? (
        <p id={`${fid}-hint`} className="text-[12.5px] text-muted">{hint}</p>
      ) : null}
    </div>
  );
});

/* ---------- Surfaces ---------- */
export function Card({ children, className, pad = true }: { children: ReactNode; className?: string; pad?: boolean }) {
  return <section className={cx("surface", pad && "p-5", className)}>{children}</section>;
}

export function CardHeader({ title, subtitle, actions, icon }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 mb-4">
      <div className="flex items-start gap-3 min-w-0">
        {icon && <div className="mt-0.5 grid place-items-center size-8 rounded-lg bg-surface-2 border border-line text-muted shrink-0">{icon}</div>}
        <div className="min-w-0">
          <h2 className="text-[15px] font-semibold tracking-tight">{title}</h2>
          {subtitle && <p className="text-[13px] text-muted mt-0.5">{subtitle}</p>}
        </div>
      </div>
      {actions && <div className="flex items-center gap-2 shrink-0">{actions}</div>}
    </div>
  );
}

export function PageHeader({ eyebrow, title, description, actions }: { eyebrow?: string; title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4 mb-6 animate-rise">
      <div>
        {eyebrow && <div className="eyebrow mb-1.5">{eyebrow}</div>}
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="text-sm text-muted mt-1 max-w-2xl">{description}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </header>
  );
}

/* ---------- Status ---------- */
export type Tone = "ok" | "warn" | "crit" | "info" | "neutral";
const toneCls: Record<Tone, string> = {
  ok: "bg-ok-soft text-ok",
  warn: "bg-warn-soft text-warn",
  crit: "bg-crit-soft text-crit",
  info: "bg-accent-soft text-accent",
  neutral: "bg-surface-3 text-muted",
};
const dotCls: Record<Tone, string> = { ok: "bg-ok", warn: "bg-warn", crit: "bg-crit", info: "bg-accent", neutral: "bg-faint" };

export function Badge({ tone = "neutral", children, dot, className }: { tone?: Tone; children: ReactNode; dot?: boolean; className?: string }) {
  return (
    <span className={cx("inline-flex items-center gap-1.5 h-[22px] px-2 rounded-full text-[11.5px] font-medium whitespace-nowrap", toneCls[tone], className)}>
      {dot && <span className={cx("size-1.5 rounded-full", dotCls[tone])} />}
      {children}
    </span>
  );
}

export function severityTone(s: string): Tone {
  return s === "critical" ? "crit" : s === "warning" ? "warn" : "info";
}

export function Mono({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cx("font-mono text-[12.5px]", className)}>{children}</span>;
}

/* ---------- Loading / empty / error ---------- */
export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("skeleton", className)} aria-hidden />;
}

export function SkeletonRows({ rows = 5 }: { rows?: number }) {
  return (
    <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="flex items-center gap-4">
          <Skeleton className="size-8 rounded-lg" />
          <div className="flex-1 flex flex-col gap-2">
            <Skeleton className="h-3 w-1/3" />
            <Skeleton className="h-3 w-1/2" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function EmptyState({ icon, title, description, action }: { icon?: ReactNode; title: string; description?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center text-center py-12 px-6">
      <div className="grid place-items-center size-11 rounded-xl bg-surface-2 border border-line text-faint mb-3">
        {icon ?? <Inbox className="size-5" />}
      </div>
      <h3 className="text-sm font-semibold">{title}</h3>
      {description && <p className="text-[13px] text-muted mt-1 max-w-sm">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-center text-center py-10 px-6">
      <div className="grid place-items-center size-11 rounded-xl bg-crit-soft text-crit mb-3">
        <AlertTriangle className="size-5" />
      </div>
      <h3 className="text-sm font-semibold">Something went wrong</h3>
      <p className="text-[13px] text-muted mt-1 max-w-sm">{message}</p>
      {onRetry && <Button variant="secondary" size="sm" className="mt-4" icon={<RefreshCw className="size-3.5" />} onClick={onRetry}>Try again</Button>}
    </div>
  );
}

export function Alert({ tone = "info", title, children, icon }: { tone?: Tone; title?: string; children?: ReactNode; icon?: ReactNode }) {
  const border: Record<Tone, string> = { ok: "border-ok/30", warn: "border-warn/30", crit: "border-crit/30", info: "border-accent/30", neutral: "border-line" };
  return (
    <div role={tone === "crit" ? "alert" : "status"} className={cx("flex gap-3 rounded-[var(--radius-md)] border p-3.5 text-[13px]", toneCls[tone], border[tone])}>
      {icon && <div className="mt-px shrink-0">{icon}</div>}
      <div className="min-w-0">
        {title && <div className="font-semibold mb-0.5">{title}</div>}
        {children && <div className="text-fg/85 [&_a]:underline">{children}</div>}
      </div>
    </div>
  );
}

/* ---------- Stat tile ---------- */
export function Stat({ label, value, hint, tone, icon, loading }: { label: string; value: ReactNode; hint?: ReactNode; tone?: Tone; icon?: ReactNode; loading?: boolean }) {
  return (
    <div className="surface p-4 flex flex-col gap-2 min-w-0">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[12.5px] text-muted truncate">{label}</span>
        {icon && <span className={cx("grid place-items-center size-7 rounded-lg", tone ? toneCls[tone] : "bg-surface-2 text-muted")}>{icon}</span>}
      </div>
      {loading ? <Skeleton className="h-7 w-16" /> : <div className="text-[26px] leading-none font-semibold tracking-tight tabular-nums">{value}</div>}
      {hint && <div className="text-[12px] text-faint">{hint}</div>}
    </div>
  );
}

/* ---------- Table ---------- */
export function Table({ children }: { children: ReactNode }) {
  return (
    <div className="overflow-x-auto -mx-5">
      <table className="w-full text-[13px] border-collapse min-w-[640px]">{children}</table>
    </div>
  );
}
export function Th({ children, className }: { children?: ReactNode; className?: string }) {
  return <th scope="col" className={cx("text-left font-medium text-[12px] text-faint uppercase tracking-wider px-5 py-2.5 border-b border-line", className)}>{children}</th>;
}
export function Td({ children, className }: { children?: ReactNode; className?: string }) {
  return <td className={cx("px-5 py-3 border-b border-line align-middle", className)}>{children}</td>;
}

export function Pagination({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="flex items-center justify-between pt-4 text-[13px] text-muted">
      <span>{total === 0 ? "No results" : `${(page - 1) * pageSize + 1}–${Math.min(page * pageSize, total)} of ${total}`}</span>
      <div className="flex items-center gap-1">
        <Button variant="ghost" size="sm" aria-label="Previous page" disabled={page <= 1} onClick={() => onPage(page - 1)} icon={<ChevronLeft className="size-4" />} />
        <span className="px-2 tabular-nums">{page} / {pages}</span>
        <Button variant="ghost" size="sm" aria-label="Next page" disabled={page >= pages} onClick={() => onPage(page + 1)} icon={<ChevronRight className="size-4" />} />
      </div>
    </div>
  );
}

/* ---------- Modal ---------- */
export function Modal({ open, onClose, title, children, footer, width = "max-w-md" }: { open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode; width?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const prev = document.activeElement as HTMLElement | null;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    setTimeout(() => ref.current?.querySelector<HTMLElement>("input,button:not([data-close]),textarea,select")?.focus(), 20);
    return () => {
      window.removeEventListener("keydown", onKey);
      prev?.focus?.();
    };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 grid place-items-center p-4">
      <div className="absolute inset-0 bg-black/55 backdrop-blur-[2px]" onClick={onClose} />
      <div ref={ref} role="dialog" aria-modal="true" aria-label={title} className={cx("relative w-full surface animate-pop", width)}>
        <div className="flex items-center justify-between px-5 pt-4 pb-2">
          <h2 className="text-[15px] font-semibold">{title}</h2>
          <button data-close onClick={onClose} aria-label="Close dialog" className="grid place-items-center size-8 rounded-lg text-muted hover:bg-surface-2 hover:text-fg cursor-pointer">
            <X className="size-4" />
          </button>
        </div>
        <div className="px-5 pb-5 text-sm">{children}</div>
        {footer && <div className="flex justify-end gap-2 px-5 py-3.5 border-t border-line bg-surface-2/50 rounded-b-[var(--radius-lg)]">{footer}</div>}
      </div>
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cx("size-4 animate-spin text-muted", className)} aria-label="Loading" />;
}

export function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex p-0.5 rounded-[var(--radius-md)] bg-surface-2 border border-line">
      {options.map((o) => (
        <button key={o.value} role="radio" aria-checked={value === o.value} onClick={() => onChange(o.value)}
          className={cx("h-7 px-3 rounded-[7px] text-[12.5px] font-medium cursor-pointer transition-colors",
            value === o.value ? "bg-surface text-fg shadow-sm border border-line" : "text-muted hover:text-fg border border-transparent")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Select({ label, value, onChange, options, className }: { label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[]; className?: string }) {
  const id = useId();
  return (
    <div className={cx("flex flex-col gap-1", className)}>
      <label htmlFor={id} className="sr-only">{label}</label>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)}
        className="h-9 rounded-[var(--radius-md)] bg-surface-2 border border-line hover:border-line-strong px-2.5 text-[13px] text-fg outline-none focus:border-accent cursor-pointer">
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </div>
  );
}
