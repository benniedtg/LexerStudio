"use client";

import { type ReactNode, useId } from "react";

export type RunTab = "configuration" | "results" | "explore";
const TABS: { tab: RunTab; label: string }[] = [
  { tab: "configuration", label: "Configuration" },
  { tab: "results", label: "Results" },
  { tab: "explore", label: "Explore" },
];

/** What a run was asked for, and what came of it. The panels stay mounted, the hidden ones out of reach, so going back
 *  and forth keeps what was typed, picked and scrolled to, and runs nothing. */
export function RunTabs({ tab, onTab, noResults = false, configuration, results, explore }: {
  tab: RunTab;
  onTab: (tab: RunTab) => void;
  /** Nothing has run yet: Results can't be opened. */
  noResults?: boolean;
  configuration: ReactNode;
  results: ReactNode;
  /** Search in the result, where it is indexed; without it there is no such tab. */
  explore?: ReactNode;
}) {
  const id = useId();
  const panels = { configuration, results, explore };
  const tabs = TABS.filter((t) => t.tab !== "explore" || explore);
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div role="tablist" aria-label="Configuration and results" className="flex shrink-0 gap-1 border-b border-edge px-2 pt-1">
        {tabs.map((t) => (
          <button
            key={t.tab}
            type="button"
            role="tab"
            id={`${id}-${t.tab}`}
            aria-selected={tab === t.tab}
            aria-controls={`${id}-${t.tab}-panel`}
            disabled={t.tab === "results" && noResults}
            onClick={() => onTab(t.tab)}
            className={`h-8 border-b-2 px-3 text-sm font-medium disabled:cursor-not-allowed disabled:text-ink-muted/50 ${
              tab === t.tab ? "border-accent text-accent" : "border-transparent text-ink-muted hover:text-ink"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] grid-rows-[minmax(0,1fr)]">
        {tabs.map((t) => (
          <div
            key={t.tab}
            role="tabpanel"
            id={`${id}-${t.tab}-panel`}
            aria-labelledby={`${id}-${t.tab}`}
            inert={tab !== t.tab}
            className={`col-start-1 row-start-1 flex min-h-0 min-w-0 flex-col ${tab === t.tab ? "" : "invisible"}`}
          >
            {panels[t.tab]}
          </div>
        ))}
      </div>
    </div>
  );
}
