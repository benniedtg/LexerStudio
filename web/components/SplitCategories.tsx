"use client";

import { SwitchRow } from "@/components/ConfigPanel";
import { LIMITS, type SplitProblem } from "@/lib/split";
import type { SplitCategory, SplitSettings } from "@/lib/types";

/** What to look for in the document: the categories, and whether pages may match none of them. */
export function SplitCategories({ value, onChange, problem }: {
  value: SplitSettings;
  onChange: (value: SplitSettings) => void;
  /** The server's answer to these settings, when it refused them: each issue is shown at its field. */
  problem: SplitProblem | null;
}) {
  const { categories } = value;
  const change = (next: SplitCategory[]) => onChange({ ...value, categories: next });
  const set = (i: number, patch: Partial<SplitCategory>) => change(categories.map((c, k) => (k === i ? { ...c, ...patch } : c)));
  const issue = (path: string) => problem?.issues.find((x) => x.path === path)?.message;
  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <div>
          <p className="font-medium">Categories</p>
          <p className="text-xs text-ink-muted">
            The kinds of document inside the PDF. Say what each looks like, and how it differs from the others.
          </p>
        </div>
        <ol className="space-y-2">
          {categories.map((c, i) => {
            const nameIssue = issue(`/categories/${i}/name`);
            const descriptionIssue = issue(`/categories/${i}/description`);
            return (
              <li key={i} className="space-y-1.5 rounded-xl p-3 edged">
                <div className="flex items-center gap-1.5">
                  <input
                    value={c.name}
                    onChange={(e) => set(i, { name: e.target.value })}
                    aria-label={`Category ${i + 1} name`}
                    aria-invalid={!!nameIssue}
                    maxLength={LIMITS.name}
                    placeholder="Name, e.g. Hotel receipt"
                    className={`h-8 min-w-0 flex-1 rounded-lg px-2 font-medium field ${nameIssue ? "ring-2 ring-red-400" : ""}`}
                  />
                  <button
                    type="button"
                    disabled={categories.length === 1}
                    onClick={() => change(categories.filter((_, k) => k !== i))}
                    aria-label={`Remove category ${i + 1}`}
                    className="grid size-7 shrink-0 place-items-center rounded-lg text-ink-muted btn disabled:opacity-40"
                  >
                    <svg viewBox="0 0 16 16" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
                      <path d="M4 4l8 8M12 4l-8 8" />
                    </svg>
                  </button>
                </div>
                {nameIssue && <p className="text-xs text-red-300">{nameIssue}</p>}
                <textarea
                  rows={2}
                  value={c.description}
                  onChange={(e) => set(i, { description: e.target.value })}
                  aria-label={`Category ${i + 1} description`}
                  aria-invalid={!!descriptionIssue}
                  maxLength={LIMITS.description}
                  placeholder="Description, e.g. A bill from a hotel, with room charges and stay dates"
                  className={`block w-full resize-y rounded-lg px-2 py-1.5 field ${descriptionIssue ? "ring-2 ring-red-400" : ""}`}
                />
                {descriptionIssue && <p className="text-xs text-red-300">{descriptionIssue}</p>}
              </li>
            );
          })}
        </ol>
        {issue("/categories") && <p className="text-xs text-red-300">{issue("/categories")}</p>}
        <button
          type="button"
          disabled={categories.length >= LIMITS.categories}
          onClick={() => change([...categories, { name: "", description: "" }])}
          className="rounded-xl px-3 py-1.5 btn disabled:opacity-40"
        >
          Add category
        </button>
      </div>
      <SwitchRow
        id="split-uncategorized"
        title="Show pages that match no category"
        description={
          value.allow_uncategorized
            ? "They are listed as Uncategorized."
            : "Off: such pages go to the closest category, with low confidence."
        }
        on={value.allow_uncategorized}
        onToggle={() => onChange({ ...value, allow_uncategorized: !value.allow_uncategorized })}
      />
    </div>
  );
}

/** The refusal beside the button that sent it. */
export function SplitProblemNote({ problem }: { problem: SplitProblem | null }) {
  if (!problem) return null;
  return (
    <p role="alert" className="mb-2 text-xs text-red-300">
      {problem.issues.length > 0 ? "Some categories need a change: see above." : problem.message}
    </p>
  );
}
