import { useState } from "react";
import { Check, Copy, Download } from "lucide-react";
import { Alert, Button } from "./ui";

export function RecoveryCodes({ codes, onDone, doneLabel = "I've saved my codes" }: { codes: string[]; onDone?: () => void; doneLabel?: string }) {
  const [copied, setCopied] = useState(false);
  const [ack, setAck] = useState(false);
  const text = `SentinelGate recovery codes\nGenerated ${new Date().toISOString()}\nEach code can be used once.\n\n${codes.join("\n")}\n`;
  const copy = async () => {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };
  const download = () => {
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "sentinelgate-recovery-codes.txt";
    a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <div className="flex flex-col gap-4">
      <Alert tone="warn" title="Shown only once">Store these somewhere safe and offline (a password manager works). Each code signs you in once if you lose Telegram. Anyone with your password and a code can sign in.</Alert>
      <ol aria-label="Recovery codes" className="grid grid-cols-2 gap-2 p-4 rounded-[var(--radius-md)] bg-surface-2 border border-line font-mono text-[14px] tracking-wider" data-testid="recovery-codes">
        {codes.map((c, i) => (
          <li key={c} className="flex items-center gap-2"><span className="text-faint text-[11px] w-4 text-right">{i + 1}</span>{c}</li>
        ))}
      </ol>
      <div className="flex gap-2">
        <Button variant="secondary" size="sm" icon={copied ? <Check className="size-3.5 text-ok" /> : <Copy className="size-3.5" />} onClick={copy}>{copied ? "Copied" : "Copy"}</Button>
        <Button variant="secondary" size="sm" icon={<Download className="size-3.5" />} onClick={download}>Download .txt</Button>
      </div>
      {onDone && (
        <>
          <label className="flex items-center gap-2.5 text-[13.5px] cursor-pointer">
            <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} className="size-4 accent-[var(--accent)]" />
            I have saved these recovery codes
          </label>
          <Button size="lg" disabled={!ack} onClick={onDone}>{doneLabel}</Button>
        </>
      )}
    </div>
  );
}
