/**
 * Developer Telegram Simulator — only rendered when the backend reports
 * dev_tools=true (SG_TELEGRAM_MODE=dev_outbox, non-production). It shows what
 * the bot would send and lets you act as a Telegram user. Simulated updates go
 * through the server's real update-processing pipeline.
 */
import { Fragment, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { FlaskConical, Send, X } from "lucide-react";
import { api } from "../lib/api";
import { Badge, Button, cx } from "./ui";

interface OutMsg { id: number; chat_id: number; text: string; reply_markup: any; created_at: string; edited: boolean }

const SIM_KEY = "sg-sim-telegram-id";
export function simUserId(): number {
  const v = sessionStorage.getItem(SIM_KEY);
  if (v && /^\d+$/.test(v)) return Number(v);
  const id = 7_000_000 + Math.floor(Math.random() * 900_000);
  sessionStorage.setItem(SIM_KEY, String(id));
  return id;
}

export function openSimulatorWith(text: string) {
  window.dispatchEvent(new CustomEvent("sg-sim-send", { detail: { text } }));
}

function decode(s: string) {
  return s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#x27;/g, "'").replace(/&amp;/g, "&");
}

/** Renders Telegram's HTML subset (<b>, <i>, <code>) without innerHTML. */
function TgText({ text }: { text: string }) {
  const parts = text.split(/(<\/?(?:b|i|code)>)/);
  const out: ReactNode[] = [];
  let style: { b?: boolean; i?: boolean; code?: boolean } = {};
  parts.forEach((p, idx) => {
    const m = p.match(/^<(\/?)(b|i|code)>$/);
    if (m) { style = { ...style, [m[2]]: !m[1] }; return; }
    if (!p) return;
    const lines = decode(p).split("\n");
    const node = lines.map((l, i) => <Fragment key={i}>{l}{i < lines.length - 1 && <br />}</Fragment>);
    out.push(
      <span key={idx} className={cx(style.b && "font-semibold", style.i && "italic",
        style.code && "font-mono bg-black/25 px-1 rounded text-[13px] tracking-wider select-all")}>{node}</span>,
    );
  });
  return <>{out}</>;
}

export function TelegramSimulator() {
  const [open, setOpen] = useState(false);
  const [tgId, setTgId] = useState<number>(() => simUserId());
  const [name, setName] = useState("Dev User");
  const [msgs, setMsgs] = useState<OutMsg[]>([]);
  const [seen, setSeen] = useState(0);
  const [input, setInput] = useState("");
  const [status, setStatus] = useState("");
  const scroller = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      const r = await api.get<{ messages: OutMsg[] }>(`/api/dev/outbox?chat_id=${tgId}`);
      setMsgs(r.messages.slice().reverse());
    } catch { /* dev tool: ignore */ }
  }, [tgId]);

  useEffect(() => {
    load();
    const t = setInterval(load, open ? 1200 : 3000);
    return () => clearInterval(t);
  }, [load, open]);

  useEffect(() => { if (open) setSeen(msgs.length); }, [open, msgs.length]);
  useEffect(() => { scroller.current?.scrollTo({ top: 1e9 }); }, [msgs.length, open]);

  const send = useCallback(async (text: string) => {
    setStatus("");
    try {
      const r = await api.post<{ outcome: string }>("/api/dev/telegram/message", { telegram_user_id: tgId, first_name: name, username: `dev${tgId}`, text });
      setStatus(`Bot outcome: ${r.outcome}`);
      await load();
    } catch (e: any) { setStatus(e.message); }
  }, [tgId, name, load]);

  useEffect(() => {
    const h = (e: Event) => { setOpen(true); send((e as CustomEvent).detail.text); };
    window.addEventListener("sg-sim-send", h);
    return () => window.removeEventListener("sg-sim-send", h);
  }, [send]);

  const press = async (data: string) => {
    const r = await api.post<{ outcome: string }>("/api/dev/telegram/callback", { telegram_user_id: tgId, first_name: name, data });
    setStatus(`Bot outcome: ${r.outcome}`);
    load();
  };

  const unread = Math.max(0, msgs.length - seen);

  return (
    <>
      <button onClick={() => setOpen((o) => !o)} aria-label="Open developer Telegram simulator"
        className="fixed z-40 bottom-4 left-4 flex items-center gap-2 h-10 pl-3 pr-3.5 rounded-full bg-surface border border-warn/40 shadow-lg text-[13px] font-medium cursor-pointer hover:border-warn">
        <FlaskConical className="size-4 text-warn" />
        Telegram simulator
        {unread > 0 && <span className="grid place-items-center min-w-5 h-5 px-1 rounded-full bg-accent text-accent-contrast text-[11px]">{unread}</span>}
      </button>
      {open && (
        <aside aria-label="Developer Telegram simulator" className="fixed z-50 bottom-16 left-4 w-[min(380px,calc(100vw-2rem))] h-[min(620px,calc(100vh-6rem))] surface flex flex-col overflow-hidden animate-pop">
          <div className="px-4 py-3 border-b border-line flex items-start justify-between gap-2">
            <div>
              <div className="flex items-center gap-2 text-sm font-semibold">SentinelGate Bot <Badge tone="warn">dev only</Badge></div>
              <p className="text-[11.5px] text-muted mt-0.5">No bot token configured — messages are captured locally. Not available in production.</p>
            </div>
            <button aria-label="Close simulator" onClick={() => setOpen(false)} className="text-muted hover:text-fg cursor-pointer"><X className="size-4" /></button>
          </div>
          <div className="px-4 py-2.5 border-b border-line flex gap-2 items-end text-[12px]">
            <label className="flex flex-col gap-1 flex-1">
              <span className="text-faint">Acting as Telegram user id</span>
              <input value={tgId} onChange={(e) => { const v = Number(e.target.value.replace(/\D/g, "")) || 0; setTgId(v); sessionStorage.setItem(SIM_KEY, String(v)); }}
                className="h-8 rounded-md bg-surface-2 border border-line px-2 font-mono outline-none focus:border-accent" />
            </label>
            <label className="flex flex-col gap-1 w-28">
              <span className="text-faint">Name</span>
              <input value={name} onChange={(e) => setName(e.target.value)} className="h-8 rounded-md bg-surface-2 border border-line px-2 outline-none focus:border-accent" />
            </label>
            <select aria-label="Simulate next delivery failure" defaultValue="" onChange={async (e) => {
              if (!e.target.value) return;
              await api.post("/api/dev/telegram/fail-next", { kind: e.target.value });
              setStatus(`Next delivery will fail: ${e.target.value}`);
              e.target.value = "";
            }} className="h-8 rounded-md bg-surface-2 border border-line px-1.5 text-[12px] cursor-pointer">
              <option value="">Fail next…</option>
              <option value="blocked">Bot blocked</option>
              <option value="transient">Outage</option>
              <option value="rate_limited">Rate limited</option>
            </select>
          </div>
          <div ref={scroller} className="flex-1 overflow-y-auto p-3 flex flex-col gap-2 bg-[linear-gradient(180deg,var(--surface-2),var(--surface))]">
            {msgs.length === 0 && <p className="text-center text-[12.5px] text-muted mt-10 px-6">No messages for this Telegram user yet. Use the linking wizard's “Open in simulator” button or send <code className="font-mono">/start</code>.</p>}
            {msgs.map((m) => (
              <div key={m.id} className="max-w-[88%] self-start rounded-2xl rounded-bl-md bg-surface-3 border border-line px-3 py-2 text-[13px] leading-relaxed">
                <TgText text={m.text} />
                {m.reply_markup?.inline_keyboard?.flat().map((b: any) => (
                  <button key={b.callback_data} onClick={() => press(b.callback_data)} className="mt-2 w-full h-8 rounded-lg bg-accent-soft text-accent text-[12.5px] font-medium cursor-pointer hover:brightness-110">{b.text}</button>
                ))}
                <div className="text-[10.5px] text-faint mt-1 text-right">{new Date(m.created_at).toLocaleTimeString()}{m.edited && " · edited"}</div>
              </div>
            ))}
          </div>
          {status && <div className="px-4 py-1.5 text-[11.5px] text-muted border-t border-line font-mono truncate">{status}</div>}
          <form className="p-2.5 border-t border-line flex gap-2" onSubmit={(e) => { e.preventDefault(); if (input.trim()) { send(input.trim()); setInput(""); } }}>
            <input aria-label="Message to bot" value={input} onChange={(e) => setInput(e.target.value)} placeholder="/start"
              className="flex-1 h-9 rounded-lg bg-surface-2 border border-line px-3 text-sm outline-none focus:border-accent" />
            <Button size="sm" className="h-9" type="submit" aria-label="Send" icon={<Send className="size-3.5" />} />
          </form>
        </aside>
      )}
    </>
  );
}
