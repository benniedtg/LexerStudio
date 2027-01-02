"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import { getSheets } from "@/lib/api";
import type { Block, Sheet, SheetCell } from "@/lib/types";

/** A table that has a place in the spreadsheet: as the API decides (sheets/book.py), for the tab to show without asking it. */
export const isSheetTable = (b: Block) => b.type === "Table" && !!b.cells && b.cells.some((c) => c.col + c.col_span > 1);

/** A row of a sheet: the table block it is from, and its cells. */
export type SheetRow = { blockId: string; page: number; cells: SheetCell[] };

/** A result's tables as a spreadsheet: one sheet at a time, all of them in the strip under it. */
export function SpreadsheetView({ resultId, selectedId, onRow }: {
  resultId: string;
  /** The selected block: when it is a table, its sheet opens. */
  selectedId: string | null;
  onRow: (row: SheetRow) => void;
}) {
  const [sheets, setSheets] = useState<Sheet[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(0);
  const [row, setRow] = useState<number | null>(null);
  const [followed, setFollowed] = useState<string | null>(null); // the selected block that `open` was last set for
  const tab = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    let live = true;
    getSheets(resultId).then(
      (found) => { if (live) setSheets(found); },
      (e: unknown) => { if (live) setError(e instanceof Error ? e.message : String(e)); },
    );
    return () => { live = false; };
  }, [resultId]);

  if (sheets && selectedId !== followed) {
    setFollowed(selectedId);
    const at = sheets.findIndex((s) => s.parts.some((p) => p.block_id === selectedId));
    if (at !== -1 && at !== open) {
      setOpen(at);
      setRow(null);
    }
  }
  const sheet = sheets?.[open];
  useEffect(() => {
    tab.current?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [sheet]);

  if (error) return <p role="alert" className="p-4 text-sm text-red-300">The spreadsheet could not be loaded: {error}</p>;
  if (!sheets || !sheet) return <p className="p-4 text-sm text-ink-muted">{sheets ? "No tables found." : "Loading…"}</p>;

  const choose = (at: number) => {
    const part = sheet.parts.findLast((p) => p.row <= at)!;
    setRow(at);
    setFollowed(part.block_id);
    onRow({ blockId: part.block_id, page: part.page, cells: sheet.cells.filter((c) => c.row <= at && at < c.row + c.row_span) });
  };
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div key={open} data-scroll-anchor className="relative min-h-0 flex-1 overflow-auto bg-well">
        <SheetGrid sheet={sheet} row={row} onRow={choose} />
      </div>
      <div role="tablist" aria-label="Sheets" className="flex shrink-0 gap-1 overflow-x-auto border-t border-edge px-2 py-1.5">
        {sheets.map((s, i) => (
          <button
            key={s.name}
            ref={i === open ? tab : undefined}
            type="button"
            role="tab"
            aria-selected={i === open}
            title={s.parts.length > 1 ? `${s.name}: pages ${s.parts[0].page}–${s.parts.at(-1)!.page}` : s.name}
            onClick={() => {
              setOpen(i);
              setRow(null);
            }}
            className={`shrink-0 whitespace-nowrap rounded-md px-2 py-1 text-xs ${
              i === open ? "bg-accent/15 font-medium text-accent" : "text-ink-muted hover:bg-shade hover:text-ink"
            }`}
          >
            {s.name}
          </button>
        ))}
      </div>
    </div>
  );
}

const ALIGN = { left: "", right: "text-right tabular-nums", center: "text-center" };

/** A column's name in a spreadsheet: A to Z, then AA. */
const letters = (col: number): string => (col < 26 ? "" : letters(Math.floor(col / 26) - 1)) + String.fromCharCode(65 + (col % 26));

function SheetGrid({ sheet, row, onRow }: { sheet: Sheet; row: number | null; onRow: (row: number) => void }) {
  const { rows, cols } = useMemo(() => layout(sheet.cells), [sheet]);
  const partAt = new Map(sheet.parts.map((p) => [p.row, p.block_id]));
  const margin = "sticky bg-shade px-2 py-1 text-center text-[11px]";
  const plain = "font-normal text-ink-muted";
  return (
    // Separate borders: the sticky cells would leave collapsed ones behind.
    <table className="w-max border-separate border-spacing-0 text-xs [&_td]:border-b [&_td]:border-r [&_td]:border-edge [&_th]:border-b [&_th]:border-r [&_th]:border-edge">
      <thead>
        <tr>
          <th className={`${margin} left-0 top-0 z-20`} />
          {Array.from({ length: cols }, (_, k) => (
            <th key={k} scope="col" className={`${margin} top-0 z-10 ${plain}`}>{letters(k)}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((cells, r) => (
          <tr key={r} id={partAt.has(r) ? `card-${partAt.get(r)}` : undefined} onClick={() => onRow(r)} className="group cursor-pointer">
            <th scope="row" className={`${margin} left-0 z-10 ${r === row ? "font-medium text-accent" : plain}`}>
              <button type="button" aria-label={`Row ${r + 1}: show it on the page`}>{r + 1}</button>
            </th>
            {cells.map((cell, k) =>
              cell === "covered" ? null : (
                <td
                  key={k}
                  rowSpan={cell?.row_span}
                  colSpan={cell?.col_span}
                  style={cell?.indent ? { paddingLeft: `${0.5 + cell.indent}rem` } : undefined}
                  className={`min-w-16 px-2 py-1 align-top whitespace-pre-line break-words ${cols > 4 ? "max-w-48" : "max-w-80"} ${
                    r === row ? "bg-accent/15" : cell?.is_column_header ? "bg-shade font-medium" : "bg-panel group-hover:bg-shade/50"
                  } ${cell ? ALIGN[cell.align] : ""}`}
                >
                  {cell?.text}
                </td>
              ),
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** The grid row by row: the cell that begins at each place, null where none is, or "covered" by a merged one. */
function layout(cells: SheetCell[]): { rows: (SheetCell | "covered" | null)[][]; cols: number } {
  const cols = Math.max(...cells.map((c) => c.col + c.col_span));
  const rows = Array.from({ length: Math.max(...cells.map((c) => c.row + c.row_span)) }, () => Array<SheetCell | "covered" | null>(cols).fill(null));
  for (const c of cells) {
    for (let r = c.row; r < c.row + c.row_span; r++) for (let k = c.col; k < c.col + c.col_span; k++) rows[r][k] ??= "covered";
    rows[c.row][c.col] = c;
  }
  return { rows, cols };
}
