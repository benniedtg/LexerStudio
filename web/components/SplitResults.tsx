"use client";

import { useState } from "react";

import { SplitPages } from "@/components/SplitPages";
import { movePage, undoMoves } from "@/lib/api";
import { saveFile } from "@/lib/saveFile";
import { defaultCut, FIXED_CUT, pagesOf, percentOf, splitCsv, splitJson } from "@/lib/split";
import type { MoveTo, SplitOut, SplitPage } from "@/lib/types";

/**
 * A finished split: its pages by category, and its files. The slider only marks pages high or low here; the files always
 * use the API's own cut. "Move pages" puts pages where they belong by hand: each move is saved as it is made.
 */
export function SplitResults({ split, filename, onPage, onChange }: {
  split: SplitOut;
  filename: string;
  /** Show this page of the document. */
  onPage: (page: number) => void;
  /** The split after a page was moved. */
  onChange: (split: SplitOut) => void;
}) {
  const segments = split.segments ?? [];
  const pages = pagesOf(segments);
  const [cut, setCut] = useState(() => defaultCut(segments));
  const [moving, setMoving] = useState(false);
  const [busy, setBusy] = useState<number | null>(null); // the page being moved; 0: all of them back
  const [error, setError] = useState<string | null>(null);
  const isLow = (p: SplitPage) => (percentOf(p) ?? -1) < cut;
  const low = pages.filter(isLow).length;
  const name = `${filename.replace(/\.[^.]+$/, "")}-split`;

  const save = async (page: number, change: () => Promise<SplitOut>) => {
    setBusy(page);
    setError(null);
    try {
      onChange(await change());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };
  const move = (page: number, to: MoveTo) => save(page, () => movePage(split.split_id, page, to));
  const undo = () => {
    if (window.confirm("Put every page back where the split had it?")) save(0, () => undoMoves(split.split_id));
  };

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
          {low} of {pages.length} {pages.length === 1 ? "page" : "pages"} low
        </span>
        <span className="ml-auto flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setMoving(!moving)}
            className={`rounded-lg px-2 py-1 ${moving ? "btn-primary" : "btn"}`}
          >
            {moving ? "Done" : "Move pages"}
          </button>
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
        {moving && (
          <p className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 text-ink-muted">
            Drag a page to where it belongs, or use its “Move to…” menu. Each move is saved, also in the JSON and CSV files.
            {pages.some((p) => p.moved) && (
              <button type="button" onClick={undo} disabled={busy !== null} className="rounded-lg px-2 py-1 btn">Undo all moves</button>
            )}
          </p>
        )}
        {error && <p role="alert" className="w-full text-red-300">Not saved: {error}</p>}
        {cut !== FIXED_CUT && (
          <p className="w-full text-ink-muted">The files mark pages under {FIXED_CUT}% as low, wherever the slider is.</p>
        )}
      </div>
      <SplitPages split={split} isLow={isLow} onPage={onPage} moving={moving} busy={busy} onMove={move} />
    </>
  );
}
