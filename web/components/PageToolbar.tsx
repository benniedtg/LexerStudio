import type { ReactNode } from "react";

// Percent of the width that fits the pane.
const ZOOMS = [25, 50, 75, 100, 125, 150, 200, 300];

/** The bar over a document's pages: show or hide the page list, page number, zoom, and download where there is one. */
export function PageToolbar({ page, pages, onPage, zoom, onZoom, listed, onList, onDownload }: {
  page: number;
  pages: number;
  onPage: (page: number) => void;
  zoom: number;
  onZoom: (zoom: number) => void;
  /** Whether the page list is open. */
  listed: boolean;
  onList: () => void;
  onDownload?: () => void;
}) {
  const go = (input: HTMLInputElement) => {
    const wanted = Math.min(pages, Math.max(1, Math.round(Number(input.value)) || page));
    input.value = String(wanted);
    if (wanted !== page) onPage(wanted);
  };
  return (
    <div className="flex shrink-0 justify-center border-b border-edge px-3 py-1.5">
      <div role="toolbar" aria-label="Pages" className="flex items-center gap-1 rounded-xl bg-panel max-sm:gap-0 px-1.5 py-1 text-sm text-ink edged">
        <Tool label={listed ? "Hide pages" : "Show pages"} onClick={onList} pressed={listed}>
          <rect x="2" y="2.5" width="12" height="11" rx="1.5" />
          <path d={listed ? "M6 2.5v11M11 6 9 8l2 2" : "M6 2.5v11M9 6l2 2-2 2"} />
        </Tool>
        <Divider />
        <Tool label="Previous page" onClick={() => onPage(page - 1)} disabled={page <= 1}><path d="M10 4 6 8l4 4" /></Tool>
        <input
          key={page}
          type="text"
          inputMode="numeric"
          aria-label="Page number"
          defaultValue={page}
          onFocus={(e) => e.target.select()}
          onBlur={(e) => go(e.target)}
          onKeyDown={(e) => e.key === "Enter" && go(e.currentTarget)}
          className="w-10 rounded-lg bg-transparent py-0.5 text-center tabular-nums hover:bg-shade focus:bg-well"
        />
        <span className="whitespace-nowrap tabular-nums text-ink-muted">/ {pages}</span>
        <Tool label="Next page" onClick={() => onPage(page + 1)} disabled={page >= pages}><path d="m6 4 4 4-4 4" /></Tool>
        <Divider />
        <Tool label="Zoom out" onClick={() => onZoom(ZOOMS.findLast((z) => z < zoom) ?? zoom)} disabled={zoom <= ZOOMS[0]}>
          <path d="M3.5 8h9" />
        </Tool>
        <button type="button" title="Fit to width" aria-label={`Zoom ${zoom}%. Fit to width`} onClick={() => onZoom(100)} className="w-12 rounded-lg py-0.5 text-center tabular-nums hover:bg-shade">
          {zoom}%
        </button>
        <Tool label="Zoom in" onClick={() => onZoom(ZOOMS.find((z) => z > zoom) ?? zoom)} disabled={zoom >= ZOOMS[ZOOMS.length - 1]}>
          <path d="M3.5 8h9M8 3.5v9" />
        </Tool>
        {onDownload && (
          <>
            <Divider />
            <Tool label="Download" onClick={onDownload}><path d="M8 2.5v7.5M4.5 7 8 10.5 11.5 7M3 13.5h10" /></Tool>
          </>
        )}
      </div>
    </div>
  );
}

function Tool({ label, onClick, disabled, pressed, children }: {
  label: string;
  onClick: () => void;
  disabled?: boolean;
  pressed?: boolean;
  children: ReactNode;
}) {
  return (
    <button type="button" title={label} aria-label={label} aria-pressed={pressed} onClick={onClick} disabled={disabled}
      className="rounded-lg p-1.5 text-ink-muted hover:bg-shade hover:text-ink disabled:pointer-events-none disabled:opacity-40">
      <svg viewBox="0 0 16 16" className="size-4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        {children}
      </svg>
    </button>
  );
}

const Divider = () => <span aria-hidden className="mx-1 h-5 w-px bg-edge" />;
