import { memo, type ReactNode } from "react";

import { AlignedRows, isAligned } from "@/components/AlignedRows";
import { Formula, formulaLatex, MathText } from "@/components/Formula";
import { TableGrid } from "@/components/TableGrid";
import { badgeStyle } from "@/lib/blockStyles";
import type { Block } from "@/lib/types";

const HEADINGS = { 1: "text-2xl font-bold", 2: "text-xl font-semibold", 3: "text-lg font-semibold", 4: "font-semibold" } as const;
const SIGNATURE = /(\[Signature(?:: [^\]]+)?\])/; // backend/lexer_studio/signatures writes it
const NUMBERED = /^(\d{1,3}[.)]|\([a-z\d]{1,3}\))\s/; // a list item that brings its own number

/**
 * The parse's Markdown as it reads once rendered (backend/lexer_studio/markdown.py writes it from the same blocks). A
 * block is chosen here as in the Blocks tab: its place on the page is shown, and a click on the page comes back to it.
 */
export function MarkdownPreview({ blocks, selectedId, hoveredId, onHover, onSelect }: {
  blocks: Block[];
  selectedId: string | null;
  hoveredId: string | null;
  onHover: (id: string | null) => void;
  onSelect: (id: string) => void;
}) {
  return (
    <div data-scroll-anchor className="relative min-h-0 flex-1 overflow-auto p-5" onMouseLeave={() => onHover(null)}>
      {blocks.filter((b) => b.content.trim()).map((b) => (
        <Rendered key={b.id} block={b} selected={b.id === selectedId} hovered={b.id === hoveredId} onHover={onHover} onSelect={onSelect} />
      ))}
    </div>
  );
}

const Rendered = memo(function Rendered({ block, selected, hovered, onHover, onSelect }: {
  block: Block;
  selected: boolean;
  hovered: boolean;
  onHover: (id: string | null) => void;
  onSelect: (id: string) => void;
}) {
  return (
    // Off-screen blocks skip layout, as the Blocks tab's cards do.
    <div
      id={`card-${block.id}`}
      onMouseEnter={() => onHover(block.id)}
      onClick={() => onSelect(block.id)}
      className={`cursor-pointer rounded-lg px-2.5 py-1.5 text-sm leading-relaxed text-ink wrap-anywhere [contain-intrinsic-size:auto_60px] [content-visibility:auto] ${
        selected ? "selected" : hovered ? "bg-shade" : ""
      }`}
    >
      {content(block)}
    </div>
  );
});

function content(block: Block): ReactNode {
  const text = <MathText text={block.content} />;
  if (block.type === "Title" || block.type === "Section Header") {
    const level = block.type === "Title" ? 1 : Math.min((block.level ?? 1) + 1, 6);
    const Heading = `h${level}` as "h1";
    return <Heading className={HEADINGS[Math.min(level, 4) as 1]}>{text}</Heading>;
  }
  if (block.type === "List Item") {
    return <ul className={`pl-5 marker:text-ink-muted ${NUMBERED.test(block.content) ? "list-none" : "list-disc"}`}><li>{text}</li></ul>;
  }
  if (block.type === "Signature") {
    return (
      <p>
        {block.content.split(SIGNATURE).map((part, i) =>
          i % 2 ? <span key={i} className="rounded px-1.5 py-0.5" style={badgeStyle("Signature")}>{part}</span> : part)}
      </p>
    );
  }
  if (block.cells) return <TableGrid cells={block.cells} />;
  if (isAligned(block.content)) return <AlignedRows text={block.content} />;
  const latex = formulaLatex(block.content);
  if (latex) return <Formula latex={latex} />;
  const furniture = block.type === "Header" || block.type === "Footer";
  return <p className={`whitespace-pre-line ${furniture ? "text-xs text-ink-muted" : ""}`}>{text}</p>;
}
