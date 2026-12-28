"use client";

import { useState } from "react";

import { SwitchRow } from "@/components/ConfigPanel";
import { Modal } from "@/components/ConfirmDialog";
import { categoriesText, LIMITS, readCategories, SPLIT_TEMPLATES, type SplitProblem, type SplitTemplate } from "@/lib/split";
import type { SplitCategory, SplitSettings } from "@/lib/types";

const isBlank = (c: SplitCategory) => !c.name.trim() && !c.description.trim();

/** What to look for in the document: the categories, as a table or as JSON, and whether pages may match none of them. */
export function SplitCategories({ value, onChange, problem }: {
  value: SplitSettings;
  onChange: (value: SplitSettings) => void;
  /** The server's answer to these settings, when it refused them: each issue is shown at its field. */
  problem: SplitProblem | null;
}) {
  const { categories } = value;
  const [text, setText] = useState<string | null>(null); // the JSON view's text; null: the table is shown
  const [picking, setPicking] = useState(false);
  const read = text === null ? null : readCategories(text);
  const textError = typeof read === "string" ? read : null;
  const change = (next: SplitCategory[]) => onChange({ ...value, categories: next });

  const type = (next: string) => {
    setText(next);
    const list = readCategories(next);
    change(typeof list === "string" ? [] : list); // no categories while the text is wrong, so it can't be run
  };
  const pick = (template: SplitTemplate) => {
    setPicking(false);
    const now = categoriesText(categories);
    const typed = textError !== null || (!categories.every(isBlank) && !SPLIT_TEMPLATES.some((t) => categoriesText(t.categories) === now));
    if (typed && !window.confirm("Replace your categories with this template?")) return;
    change(template.categories);
    if (text !== null) setText(categoriesText(template.categories));
  };

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <div>
          <p className="font-medium">Categories</p>
          <p className="text-xs text-ink-muted">
            The kinds of document inside the PDF. Say what each looks like, and how it differs from the others.
          </p>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div role="radiogroup" aria-label="Category view" className="inline-flex gap-0.5 rounded-xl p-1 text-xs edged">
            {(["Table", "JSON"] as const).map((view) => {
              const on = (view === "JSON") === (text !== null);
              return (
                <button
                  key={view}
                  type="button"
                  role="radio"
                  aria-checked={on}
                  disabled={!on && textError !== null}
                  onClick={() => !on && setText(view === "JSON" ? categoriesText(categories) : null)}
                  className={`rounded-lg px-2.5 py-1 font-medium disabled:opacity-40 ${on ? "bg-accent/15 text-accent" : "text-ink-muted hover:text-ink"}`}
                >
                  {view}
                </button>
              );
            })}
          </div>
          <button type="button" onClick={() => setPicking(true)} className="rounded-xl px-3 py-1.5 btn">
            Browse templates
          </button>
        </div>
        {text === null ? (
          <CategoryTable categories={categories} onChange={change} problem={problem} />
        ) : (
          <>
            <textarea
              value={text}
              onChange={(e) => type(e.target.value)}
              aria-label="Categories as JSON"
              aria-invalid={textError !== null}
              spellCheck={false}
              autoCapitalize="off"
              autoCorrect="off"
              rows={16}
              className={`block w-full resize-y rounded-xl p-3 font-mono text-xs leading-relaxed field ${textError ? "ring-2 ring-red-400" : ""}`}
            />
            {textError && <p className="text-xs text-red-300">{textError}</p>}
            {problem?.issues.map((x) => {
              const place = /^\/categories\/(\d+)\//.exec(x.path);
              return (
                <p key={x.path + x.message} className="text-xs text-red-300">
                  {place && `Category ${Number(place[1]) + 1}: `}{x.message}
                </p>
              );
            })}
          </>
        )}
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
      {picking && (
        <Modal title="Browse templates" onClose={() => setPicking(false)}>
          <p className="text-xs text-ink-muted">A template fills in the categories. Change, add or remove any of them afterwards.</p>
          <ul className="mt-3 divide-y divide-edge rounded-xl text-sm well">
            {SPLIT_TEMPLATES.map((t) => (
              <li key={t.id} className="flex items-center gap-3 px-3 py-2.5">
                <div className="min-w-0 flex-1">
                  <p className="font-medium">{t.name}</p>
                  <p className="text-xs text-ink-muted">{t.description}</p>
                  <p className="mt-1 text-xs">{t.categories.map((c) => c.name).join(" · ")}</p>
                </div>
                <button type="button" onClick={() => pick(t)} aria-label={`Use template ${t.name}`} className="shrink-0 rounded-lg px-2.5 py-1 text-xs font-medium btn">
                  Use template
                </button>
              </li>
            ))}
          </ul>
        </Modal>
      )}
    </div>
  );
}

/** One row per category, its name and description typed in place. */
function CategoryTable({ categories, onChange, problem }: {
  categories: SplitCategory[];
  onChange: (categories: SplitCategory[]) => void;
  problem: SplitProblem | null;
}) {
  const issue = (path: string) => problem?.issues.find((x) => x.path === path)?.message;
  const cell = (i: number, field: keyof SplitCategory, placeholder: string) => {
    const wrong = issue(`/categories/${i}/${field}`);
    return (
      <td className="py-1.5 pl-1.5">
        <textarea
          rows={field === "name" ? 1 : 2}
          value={categories[i][field]}
          onChange={(e) => onChange(categories.map((c, k) => (k === i ? { ...c, [field]: e.target.value.replace(/\n/g, " ") } : c)))}
          aria-label={`Category ${i + 1} ${field}`}
          aria-invalid={!!wrong}
          maxLength={LIMITS[field]}
          placeholder={placeholder}
          className={`block field-sizing-content w-full resize-none rounded-lg px-2 py-1.5 field ${field === "name" ? "font-medium" : "text-xs"} ${wrong ? "ring-2 ring-red-400" : ""}`}
        />
        {wrong && <p className="mt-1 text-xs text-red-300">{wrong}</p>}
      </td>
    );
  };
  return (
    <>
      <div className="overflow-hidden rounded-xl edged">
        <table className="w-full table-fixed text-left">
          <thead className="border-b border-edge text-xs text-ink-muted">
            <tr>
              <th scope="col" className="w-[36%] px-3 py-2 font-medium">Name</th>
              <th scope="col" className="px-3 py-2 font-medium">Description</th>
              <th scope="col" className="w-10"><span className="sr-only">Remove</span></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-edge">
            {categories.map((_, i) => (
              <tr key={i} className="align-top">
                {cell(i, "name", "e.g. Hotel receipt")}
                {cell(i, "description", "e.g. A bill from a hotel, with room charges and stay dates")}
                <td className="px-1.5 py-2">
                  <button
                    type="button"
                    disabled={categories.length === 1}
                    onClick={() => onChange(categories.filter((_, k) => k !== i))}
                    aria-label={`Remove category ${i + 1}`}
                    className="grid size-7 place-items-center rounded-lg text-ink-muted btn disabled:opacity-40"
                  >
                    <svg viewBox="0 0 16 16" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
                      <path d="M4 4l8 8M12 4l-8 8" />
                    </svg>
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {issue("/categories") && <p className="text-xs text-red-300">{issue("/categories")}</p>}
      <button
        type="button"
        disabled={categories.length >= LIMITS.categories}
        onClick={() => onChange([...categories, { name: "", description: "" }])}
        className="rounded-xl px-3 py-1.5 btn disabled:opacity-40"
      >
        Add category
      </button>
    </>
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
