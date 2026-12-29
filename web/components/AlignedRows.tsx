/** Table rows that fast mode writes as text, their columns lined up with spaces. */
export const isAligned = (text: string) => text.includes("\n") && / {2,}/.test(text);

/** Such rows on one line each, in a fixed-width face. `cut`: the first few only. */
export function AlignedRows({ text, cut = false }: { text: string; cut?: boolean }) {
  return (
    <pre className={`whitespace-pre font-mono text-xs leading-relaxed ${cut ? "line-clamp-4" : "overflow-x-auto"}`}>{text}</pre>
  );
}
