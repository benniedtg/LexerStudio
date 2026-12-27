"use client";

import Image from "next/image";
import { useState } from "react";

import { resultPageImageUrl } from "@/lib/api";
import { saveFile } from "@/lib/saveFile";
import { byCategory, defaultCut, FIXED_CUT, pagesOf, percentOf, splitCsv, splitJson, UNCATEGORIZED } from "@/lib/split";
import type { SplitOut, SplitPage } from "@/lib/types";

const count = (n: number, noun: string) => `${n} ${noun}${n === 1 ? "" : "s"}`;

const WHY = {
  boundary: "Least certain: where this document starts or ends",
  category: "Least certain: its category",
};

/**
 * A finished split: one container per category, its documents' pages in a row. The slider only marks pages high or
 * low here; the files always use the API's own cut.
 */
export function SplitResults({ split, filename, onPage, onEdit }: {
  split: SplitOut;
  filename: string;
  /** Show this page of the document. */
  onPage: (page: number) => void;
  onEdit: () => void;
}) {
  const segments = split.segments ?? [];
  const pages = pagesOf(segments);
  const [cut, setCut] = useState(() => defaultCut(segments));
  const isLow = (p: SplitPage) => (percentOf(p) ?? -1) < cut;
  const low = pages.filter(isLow).length;
  const name = `${filename.replace(/\.[^.]+$/, "")}-split`;
  return (
    <>
      <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-2 border-b border-edge px-3 py-2 text-xs">
        <label className="flex items-center gap-2 text-ink-muted">
          Min. confidence
          <input
            type="range"
            min={0}
            max={100}
            step={1}
            value={cut}
            onChange={(e) => setCut(Number(e.target.value))}
            className="w-28 cursor-pointer accent-accent"
          />
          <span className="w-9 font-medium tabular-nums text-ink">{cut}%</span>
        </label>
        <span className={low > 0 ? "font-medium text-warn" : "text-ink-muted"}>
          {low} of {count(pages.length, "page")} low
        </span>
        <span className="ml-auto flex items-center gap-1.5">
          <button type="button" onClick={onEdit} className="rounded-lg px-2 py-1 btn">Edit categories</button>
          <button
            type="button"
            aria-label="Download as JSON"
            onClick={() => saveFile(`${name}.json`, splitJson(split, filename), "application/json")}
            className="rounded-lg px-2 py-1 btn"
          >
            ↓ JSON
          </button>
          <button
            type="button"
            aria-label="Download as CSV"
            onClick={() => saveFile(`${name}.csv`, splitCsv(split), "text/csv")}
            className="rounded-lg px-2 py-1 btn"
          >
            ↓ CSV
          </button>
        </span>
        {cut !== FIXED_CUT && (
          <p className="w-full text-ink-muted">The files mark pages under {FIXED_CUT}% as low, wherever the slider is.</p>
        )}
      </div>
      <div className="min-h-0 flex-1 space-y-3 overflow-auto p-3">
        {byCategory(split).map((category) => {
          const found = category.segments;
          const lowHere = pagesOf(found).filter(isLow).length;
          const title = category.name === UNCATEGORIZED ? "Uncategorized" : category.name;
          return (
            <section key={category.name} aria-label={title} className="rounded-2xl edged">
              <h3 className="flex flex-wrap items-baseline gap-x-3 px-3 py-2 text-sm">
                <span className="min-w-0 break-words font-medium">{title}</span>
                <span className="text-xs text-ink-muted">
                  {found.length ? `${count(pagesOf(found).length, "page")}, ${count(found.length, "document")}` : "No pages found"}
                </span>
                {lowHere > 0 && <span className="ml-auto text-xs font-medium text-warn">{lowHere} low</span>}
              </h3>
              {found.length > 0 && (
                <div className="flex overflow-x-auto border-t border-edge py-2">
                  {found.map((segment, i) => (
                    <div key={segment.pages[0].page} className={`shrink-0 px-2 ${i > 0 ? "border-l border-edge-strong" : ""}`}>
                      {found.length > 1 && <p className="mb-1 px-1 text-xs text-ink-muted">Document {i + 1}</p>}
                      <div className="flex">
                        {segment.pages.map((p) => (
                          <PageTile key={p.page} page={p} low={isLow(p)} image={resultPageImageUrl(split.parse_result_id!, p.page)} onPage={onPage} />
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          );
        })}
      </div>
    </>
  );
}

function PageTile({ page: p, low, image, onPage }: { page: SplitPage; low: boolean; image: string; onPage: (page: number) => void }) {
  const why = p.weakest ? WHY[p.weakest] : "The parse could not read this page";
  return (
    <button
      type="button"
      onClick={() => onPage(p.page)}
      title={p.original_page === undefined ? why : `${why}. Page ${p.original_page} of the uploaded file`}
      className="w-22 shrink-0 rounded-lg p-1 text-center text-xs hover:bg-shade"
    >
      <span className={`relative block h-26 overflow-hidden bg-white ${low ? "ring-2 ring-warn" : "ring-1 ring-edge"}`}>
        {/* The viewer's own page image, fetched once the tile comes near the view. */}
        <Image src={image} alt="" fill unoptimized sizes="80px" className="object-contain" />
      </span>
      <span className="mt-1.5 block text-ink">Page {p.page}</span>
      <span className={`block ${low ? "font-medium text-warn" : "text-ink-muted"}`}>
        {low ? "Low" : "High"} · {p.score === null ? "not read" : `${percentOf(p)}%`}
      </span>
    </button>
  );
}
