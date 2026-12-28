"use client";

import Image from "next/image";
import { type DragEvent, useState } from "react";

import { resultPageImageUrl } from "@/lib/api";
import { pageRanges } from "@/lib/passes";
import { byCategory, pagesOf, percentOf, UNCATEGORIZED } from "@/lib/split";
import type { MoveTo, SplitOut, SplitPage, SplitSegment } from "@/lib/types";

const count = (n: number, noun: string) => `${n} ${noun}${n === 1 ? "" : "s"}`;
const titleOf = (category: string) => (category === UNCATEGORIZED ? "Uncategorized" : category);

const WHY = {
  boundary: "Least certain: where this document starts or ends",
  category: "Least certain: its category",
};

/**
 * One container per category, its documents' pages in a row. While `moving`, a page can be dragged onto a document to
 * join it, or elsewhere in a category to become a document of its own; its menu does the same without a mouse.
 */
export function SplitPages({ split, isLow, onPage, moving, busy, onMove }: {
  split: SplitOut;
  isLow: (p: SplitPage) => boolean;
  /** Show this page of the document. */
  onPage: (page: number) => void;
  moving: boolean;
  /** The page whose move is being saved. */
  busy: number | null;
  onMove: (page: number, to: MoveTo) => void;
}) {
  const [dragged, setDragged] = useState<number | null>(null);
  const [over, setOver] = useState<string | null>(null); // the target under the dragged page
  const categories = byCategory(split, moving);

  const stop = () => {
    setDragged(null);
    setOver(null);
  };
  /** Handlers of a drop target; `to` null: the dragged page is there already. */
  const target = (key: string, to: MoveTo | null) => {
    const allow = (e: DragEvent) => {
      if (dragged === null) return;
      e.stopPropagation();
      if (to) e.preventDefault(); // this is what allows the drop
      setOver(to ? key : null);
    };
    return {
      onDragEnter: allow, // a quick drop can come before the first dragover
      onDragOver: allow,
      onDrop: (e: DragEvent) => {
        if (dragged === null || !to) return;
        e.preventDefault();
        e.stopPropagation();
        stop();
        onMove(dragged, to);
      },
    };
  };

  return (
    <div className="min-h-0 flex-1 space-y-3 overflow-auto p-3" onDragOver={() => dragged !== null && setOver(null)}>
      {categories.map(({ name, segments }) => {
        const pages = pagesOf(segments);
        const low = pages.filter(isLow).length;
        const title = titleOf(name);
        return (
          <section key={name} aria-label={title} className="rounded-2xl edged" {...target(name, { category: name })}>
            <h3 className="flex flex-wrap items-baseline gap-x-3 px-3 py-2 text-sm">
              <span className="min-w-0 break-words font-medium">{title}</span>
              <span className="text-xs text-ink-muted">
                {segments.length ? `${count(pages.length, "page")}, ${count(segments.length, "document")}` : "No pages found"}
              </span>
              <span className="ml-auto flex items-baseline gap-3 text-xs">
                {low > 0 && <span className="font-medium text-warn">{low} low</span>}
                {moving && (
                  <span className={`rounded-lg border border-dashed px-2 py-1 ${over === name ? "border-accent bg-shade text-ink" : "border-edge-strong text-ink-muted"}`}>
                    Drop here for a new document
                  </span>
                )}
              </span>
            </h3>
            {segments.length > 0 && (
              <div className="flex overflow-x-auto border-t border-edge py-2">
                {segments.map((segment, i) => {
                  const key = `${name}/${segment.pages[0].page}`;
                  const holds = segment.pages.some((p) => p.page === dragged);
                  return (
                    <div
                      key={segment.pages[0].page}
                      {...target(key, holds ? null : { with_page: segment.pages[0].page })}
                      className={`shrink-0 px-2 ${i > 0 ? "border-l border-edge-strong" : ""} ${over === key ? "bg-shade ring-2 ring-accent ring-inset" : ""}`}
                    >
                      {(segments.length > 1 || moving) && <p className="mb-1 px-1 text-xs text-ink-muted">Document {i + 1}</p>}
                      <div className="flex">
                        {segment.pages.map((p) => (
                          <div
                            key={p.page}
                            draggable={moving && busy === null}
                            onDragStart={(e) => {
                              e.dataTransfer.effectAllowed = "move";
                              e.dataTransfer.setData("text/plain", `Page ${p.page}`); // Firefox drags nothing without it
                              setDragged(p.page);
                            }}
                            onDragEnd={stop}
                            className={`w-34 shrink-0 ${moving ? "cursor-grab" : ""} ${p.page === busy || p.page === dragged ? "opacity-40" : ""}`}
                          >
                            <PageTile page={p} low={isLow(p)} image={resultPageImageUrl(split.parse_result_id!, p.page)} onPage={onPage} />
                            {moving && <MoveMenu page={p.page} categories={categories} disabled={busy !== null} onMove={onMove} />}
                          </div>
                        ))}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        );
      })}
    </div>
  );
}

/** Not a <button>: Firefox drags nothing that holds one. */
function PageTile({ page: p, low, image, onPage }: { page: SplitPage; low: boolean; image: string; onPage: (page: number) => void }) {
  const why = p.moved ? "Placed by hand" : p.weakest ? WHY[p.weakest] : "The parse could not read this page";
  return (
    <div
      role="button"
      tabIndex={0}
      onClick={() => onPage(p.page)}
      onKeyDown={(e) => {
        if (e.key !== "Enter" && e.key !== " ") return;
        e.preventDefault();
        onPage(p.page);
      }}
      title={p.original_page === undefined ? why : `${why}. Page ${p.original_page} of the uploaded file`}
      className="rounded-lg p-1 text-center text-xs hover:bg-shade"
    >
      <span className={`relative block h-41 overflow-hidden bg-white ${low ? "ring-2 ring-warn" : "ring-1 ring-edge"}`}>
        {/* The viewer's own page image, fetched once the tile comes near the view. */}
        <Image src={image} alt="" fill unoptimized sizes="128px" draggable={false} className="object-contain" />
      </span>
      <span className="mt-1.5 block text-ink">Page {p.page}</span>
      <span className={`block ${low ? "font-medium text-warn" : "text-ink-muted"}`}>
        {p.moved ? "Moved by hand" : `${low ? "Low" : "High"} · ${p.score === null ? "not read" : `${percentOf(p)}%`}`}
      </span>
    </div>
  );
}

function MoveMenu({ page, categories, disabled, onMove }: {
  page: number;
  categories: { name: string; segments: SplitSegment[] }[];
  disabled: boolean;
  onMove: (page: number, to: MoveTo) => void;
}) {
  return (
    <div className="px-1 pt-1">
      <select
        aria-label={`Move page ${page}`}
        value=""
        disabled={disabled}
        onChange={(e) => onMove(page, JSON.parse(e.target.value) as MoveTo)}
        className="w-full rounded-lg px-1 py-1 text-xs field"
      >
        <option value="" disabled>Move to…</option>
        {categories.map(({ name, segments }) => (
          <optgroup key={name} label={titleOf(name)}>
            {segments.map((s, i) => s.pages.every((p) => p.page !== page) && (
              <option key={s.pages[0].page} value={JSON.stringify({ with_page: s.pages[0].page })}>
                Document {i + 1} (page {pageRanges(s.pages.map((p) => p.page))})
              </option>
            ))}
            <option value={JSON.stringify({ category: name })}>New document</option>
          </optgroup>
        ))}
      </select>
    </div>
  );
}
