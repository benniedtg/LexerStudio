import { ApiError } from "@/lib/api";
import type { SplitCategory, SplitOut, SplitPage, SplitSegment, SplitSettings } from "@/lib/types";

import templates from "./split-templates.json";

export const UNCATEGORIZED = "uncategorized";

/** Limits on categories (backend/lexer_studio/split/request.py); the server has the final say. */
export const LIMITS = { categories: 20, name: 60, description: 500 };

/** The API's fixed cut between a high and a low page, in percent (backend/lexer_studio/split/confidence.py). */
export const FIXED_CUT = 90;

export const NEW_SPLIT: SplitSettings = { categories: [{ name: "", description: "" }], allow_uncategorized: true };

/** Every category has a name and a description. */
export const isComplete = ({ categories }: SplitSettings) =>
  categories.length > 0 && categories.every((c) => c.name.trim() !== "" && c.description.trim() !== "");

/** Ready-made categories to start from (backend/tests/test_split_templates.py checks them against the API's rules). */
export type SplitTemplate = { id: string; name: string; description: string; categories: SplitCategory[] };

export const SPLIT_TEMPLATES: SplitTemplate[] = templates;

/** The categories as the JSON view shows them: the list the API takes. */
export const categoriesText = (categories: SplitCategory[]) =>
  JSON.stringify(categories.map(({ name, description }) => ({ name, description })), null, 2);

/** The categories in the JSON view's text, or what is wrong with it. Limits are left to the server, as in the table. */
export function readCategories(text: string): SplitCategory[] | string {
  let list: unknown;
  try {
    list = JSON.parse(text);
  } catch (e) {
    return `This is not valid JSON: ${e instanceof Error ? e.message : String(e)}`;
  }
  if (!Array.isArray(list)) return "Write a list: [ { \"name\": …, \"description\": … }, … ]";
  const wrong = list.findIndex(
    (c) => typeof c?.name !== "string" || typeof c.description !== "string" || Object.keys(c).length !== 2,
  );
  if (wrong >= 0) return `Category ${wrong + 1} must have a "name" and a "description", both text, and nothing else.`;
  return list;
}

/** Why a split was refused. An issue's path is a JSON pointer into the request, like `/categories/1/name`. */
export type SplitProblem = { message: string; issues: { path: string; message: string }[] };

export const problemOf = (e: unknown): SplitProblem => ({
  message: e instanceof Error ? e.message : String(e),
  issues: e instanceof ApiError ? (e.issues ?? []) : [],
});

/** A page's score in whole percent, or null when the parse could not read it. */
export const percentOf = (p: SplitPage) => (p.score === null ? null : Math.round(p.score * 100));

export const pagesOf = (segments: SplitSegment[]) => segments.flatMap((s) => s.pages);

/** 90% when the pages average 90% or more, else 80%, as Extract's slider starts. */
export function defaultCut(segments: SplitSegment[]) {
  const scores = pagesOf(segments).map(percentOf).filter((s) => s !== null);
  return scores.length && scores.reduce((a, b) => a + b, 0) / scores.length < 90 ? 80 : 90;
}

/** The documents found of each category: in the order the categories were typed, uncategorized last and only if any, or
 *  `all` the categories a page may be in. */
export function byCategory(split: SplitOut, all = false): { name: string; segments: SplitSegment[] }[] {
  const of = (name: string) => ({ name, segments: (split.segments ?? []).filter((s) => s.category === name) });
  const none = of(UNCATEGORIZED);
  return [...split.categories.map((c) => of(c.name)), ...(none.segments.length || (all && split.allow_uncategorized) ? [none] : [])];
}

const jsonLine = (fields: object) =>
  `{${Object.entries(fields)
    .map(([key, value]) => `${JSON.stringify(key)}: ${JSON.stringify(value)}`)
    .join(", ")}}`;

/** The JSON file: the segments with the API's names, one page per line, and the categories no page matched. */
export function splitJson(split: SplitOut, filename: string): string {
  const segments = (split.segments ?? []).map((s) => {
    const pages = s.pages.map(
      ({ page, original_page, confidence, score }) =>
        `        ${jsonLine({ page, ...(original_page === undefined ? {} : { original_page }), confidence, score })}`,
    );
    return `    {\n      "category": ${JSON.stringify(s.category)},\n      "pages": [\n${pages.join(",\n")}\n      ]\n    }`;
  });
  const missing = byCategory(split).filter((c) => !c.segments.length).map((c) => JSON.stringify(c.name));
  return [
    "{",
    `  "split_id": ${JSON.stringify(split.split_id)},`,
    `  "filename": ${JSON.stringify(filename)},`,
    `  "segments": [\n${segments.join(",\n")}\n  ],`,
    `  "not_found": [${missing.join(", ")}]`,
    "}\n",
  ].join("\n");
}

/** Text as a CSV value: never run as a formula by a spreadsheet, quoted where it has to be. */
function csvText(text: string) {
  const safe = /^[=+\-@]/.test(text) ? `'${text}` : text;
  return /[",\r\n]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
}

/** The CSV file: one row per page, in page order. `document` counts the documents of the row's category. */
export function splitCsv(split: SplitOut): string {
  const segments = split.segments ?? [];
  const renumbered = pagesOf(segments).some((p) => p.original_page !== undefined);
  const seen = new Map<string, number>();
  const rows = segments.flatMap((s) => {
    const document = (seen.get(s.category) ?? 0) + 1;
    seen.set(s.category, document);
    return s.pages.map((p) => [
      p.page, csvText(s.category), document, p.confidence, p.score?.toFixed(2) ?? "",
      ...(renumbered ? [p.original_page ?? p.page] : []),
    ]);
  });
  rows.sort((a, b) => Number(a[0]) - Number(b[0])); // a document can have pages of another between its own, moved by hand
  const header = `page,category,document,confidence,score${renumbered ? ",original_page" : ""}`;
  return `\uFEFF${[header, ...rows.map((r) => r.join(","))].join("\r\n")}\r\n`; // the mark at the start tells Excel that the text is UTF-8
}
