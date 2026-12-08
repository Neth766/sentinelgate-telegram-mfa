import { useRef } from "react";
import { cx } from "./ui";

/** Accessible segmented code input. Paste-friendly; exposes a single labelled group. */
export function OtpInput({ value, onChange, length = 6, disabled, invalid, label = "Verification code", autoFocus }: {
  value: string; onChange: (v: string) => void; length?: number; disabled?: boolean; invalid?: boolean; label?: string; autoFocus?: boolean;
}) {
  const refs = useRef<(HTMLInputElement | null)[]>([]);
  const digits = value.padEnd(length, " ").slice(0, length).split("");

  const set = (i: number, d: string) => {
    const arr = value.padEnd(length, " ").slice(0, length).split("");
    arr[i] = d;
    onChange(arr.join("").replace(/\s+$/, "").replace(/ /g, ""));
  };

  return (
    <div role="group" aria-label={label} className="flex gap-2 justify-center">
      {digits.map((d, i) => (
        <input
          key={i}
          ref={(el) => { refs.current[i] = el; }}
          aria-label={`${label} digit ${i + 1}`}
          inputMode="numeric"
          autoComplete={i === 0 ? "one-time-code" : "off"}
          autoFocus={autoFocus && i === 0}
          maxLength={length}
          disabled={disabled}
          value={d.trim()}
          onFocus={(e) => e.target.select()}
          onChange={(e) => {
            const v = e.target.value.replace(/\D/g, "");
            if (v.length > 1) {
              onChange(v.slice(0, length));
              refs.current[Math.min(v.length, length) - 1]?.focus();
              return;
            }
            set(i, v);
            if (v && i < length - 1) refs.current[i + 1]?.focus();
          }}
          onKeyDown={(e) => {
            if (e.key === "Backspace" && !d.trim() && i > 0) refs.current[i - 1]?.focus();
            if (e.key === "ArrowLeft" && i > 0) refs.current[i - 1]?.focus();
            if (e.key === "ArrowRight" && i < length - 1) refs.current[i + 1]?.focus();
          }}
          className={cx(
            "w-11 h-13 sm:w-12 sm:h-14 text-center font-mono text-xl rounded-[var(--radius-md)] bg-surface-2 border outline-none transition-colors",
            "focus:border-accent focus:shadow-[var(--focus)] disabled:opacity-50",
            invalid ? "border-crit" : "border-line hover:border-line-strong")}
        />
      ))}
    </div>
  );
}
