"use client";

import Image from "next/image";
import { type ReactNode, memo, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

import { PageToolbar } from "@/components/PageToolbar";
import { resultPageImageUrl } from "@/lib/api";
import { restoreAll } from "@/lib/scrollAnchor";
import type { PageInfo } from "@/lib/types";

const GAP = 24; // pixels kept above a page that is gone to

/**
 * A document's pages as images under their toolbar, with a list of small ones beside them. `children` draws one page:
 * a section with the id `page-<number>`. `onOpen`: a page was chosen in the list or the toolbar.
 */
export function DocumentPages({ resultId, pages, onOpen, onDownload, children }: {
  resultId: string;
  pages: PageInfo[];
  onOpen?: (page: number) => void;
  onDownload?: () => void;
  children: (page: PageInfo, at: number) => ReactNode;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const goneTo = useRef<number | null>(null); // where a jump left the scroller: its scroll event is not the reader's
  const [page, setPage] = useState(1);
  const [zoom, setZoom] = useState(100);
  const [listed, setListed] = useState(pages.length > 1);

  // Both change the pages' size: stay on the same place in the document.
  useLayoutEffect(() => restoreAll(), [zoom, listed]);

  const open = useCallback((number: number) => {
    const el = scroller.current;
    const section = document.getElementById(`page-${number}`);
    if (!el || !section) return;
    el.scrollTop = section.offsetTop - GAP;
    goneTo.current = el.scrollTop; // less than asked for near the end
    setPage(number);
    onOpen?.(number);
  }, [onOpen]);

  /** The page a third of the way down the view is the one being read. */
  function onScroll() {
    const el = scroller.current!;
    if (el.scrollTop === goneTo.current) return;
    goneTo.current = null;
    const line = el.scrollTop + el.clientHeight / 3;
    const at = Array.from(el.children).findLastIndex((child) => (child as HTMLElement).offsetTop <= line);
    setPage(pages[Math.max(0, at)].page);
  }

  return (
    <>
      <PageToolbar page={page} pages={pages.length} onPage={open} zoom={zoom} onZoom={setZoom} listed={listed}
        onList={() => setListed((v) => !v)} onDownload={onDownload} />
      <div className="flex min-h-0 flex-1">
        {listed && <PageList resultId={resultId} pages={pages} current={page} onOpen={open} />}
        <div ref={scroller} data-scroll-anchor onScroll={onScroll} className="relative [overflow-anchor:none] min-h-0 min-w-0 flex-1 overflow-auto bg-well px-6 pt-6">
          {pages.map((p, i) => (
            <div key={p.page} className="mx-auto" style={{ width: `${zoom}%` }}>{children(p, i)}</div>
          ))}
        </div>
      </div>
    </>
  );
}

const PageList = memo(function PageList({ resultId, pages, current, onOpen }: {
  resultId: string;
  pages: PageInfo[];
  current: number;
  onOpen: (page: number) => void;
}) {
  const shown = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    shown.current?.scrollIntoView({ block: "nearest" }); // a promise in newer Chrome: not for React to get
  }, [current]);
  return (
    <nav aria-label="Pages" className="w-28 shrink-0 space-y-3 overflow-y-auto border-r border-edge p-3">
      {pages.map((p) => (
        <button key={p.page} ref={p.page === current ? shown : undefined} type="button" onClick={() => onOpen(p.page)}
          aria-current={p.page === current ? "page" : undefined} aria-label={`Page ${p.page}`}
          className={`block w-full scroll-my-3 text-center text-xs tabular-nums ${p.page === current ? "font-medium text-accent" : "text-ink-muted hover:text-ink"}`}>
          <span className={`relative mb-1 block bg-white ring-2 ${p.page === current ? "ring-accent" : "ring-edge"}`} style={{ aspectRatio: `${p.width} / ${p.height}` }}>
            <Image src={resultPageImageUrl(resultId, p.page)} alt="" fill unoptimized loading="lazy" sizes="88px" />
          </span>
          {p.page}
        </button>
      ))}
    </nav>
  );
});
