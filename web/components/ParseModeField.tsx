"use client";

import type { ParseMode } from "@/lib/types";

const PARSE_MODES: { mode: ParseMode; label: string; hint: string }[] = [
  { mode: "fast", label: "Fast", hint: "Fastest option, no AI model. Best for simple, text-only PDFs; cannot read scans." },
  { mode: "standard", label: "Standard", hint: "Reads tables, figures and scans." },
  { mode: "agentic", label: "Agentic", hint: "A vision model reads every page and its text is checked against the page. Slower; best for scans, signatures and complex tables." },
];

export const MODE_LABELS = Object.fromEntries(PARSE_MODES.map((o) => [o.mode, o.label])) as Record<ParseMode, string>;

/** The mode a document was parsed with, for reading only. */
export function ParsedWith({ mode }: { mode: ParseMode }) {
  const option = PARSE_MODES.find((o) => o.mode === mode)!;
  return (
    <div className="space-y-2">
      <p className="font-medium">Parsing</p>
      <p className="rounded-xl p-3 edged">
        <span className="block font-medium">{option.label}</span>
        <span className="block text-xs text-ink-muted">{option.hint}</span>
      </p>
    </div>
  );
}

/** The choice of parse mode. `unavailable`: modes that cannot be chosen, each with its reason. */
export function ParseModeField({ id, name, mode, onChange, unavailable = {} }: {
  id: string;
  name: string;
  mode: ParseMode;
  onChange: (mode: ParseMode) => void;
  unavailable?: Partial<Record<ParseMode, string>>;
}) {
  return (
    <div role="radiogroup" aria-labelledby={id} className="space-y-2">
      <p id={id} className="font-medium">Parsing</p>
      <div className="grid gap-2 sm:grid-cols-3">
        {PARSE_MODES.map((option) => {
          const reason = unavailable[option.mode];
          return (
            <label key={option.mode} className={"rounded-xl p-3 transition has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-accent " +
              (reason ? "cursor-not-allowed opacity-70 well" : "cursor-pointer " + (mode === option.mode ? "text-accent selected" : "edged hover:edged-strong"))}>
              <input type="radio" name={name} value={option.mode} checked={mode === option.mode} disabled={!!reason}
                onChange={() => onChange(option.mode)} className="sr-only" />
              <span className="block font-medium">{option.label}</span>
              <span className="block text-xs text-ink-muted">{reason ?? option.hint}</span>
            </label>
          );
        })}
      </div>
    </div>
  );
}
