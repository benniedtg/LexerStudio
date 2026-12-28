import { Suspense } from "react";

import { BatchProcessForm } from "@/components/BatchProcessForm";
import { BatchProcessView } from "@/components/BatchProcessView";
import { Viewer } from "@/components/Viewer";

export default function ParsePage({ searchParams }: PageProps<"/parse">) {
  // The selected batch or document is only known at request time.
  return (
    <Suspense fallback={<p className="p-6 text-sm text-ink-muted">Loading…</p>}>
      <Parse searchParams={searchParams} />
    </Suspense>
  );
}

/** No document yet: upload and configure. Once its parse has started: its result, in the same two panels. */
async function Parse({ searchParams }: Pick<PageProps<"/parse">, "searchParams">) {
  const { batch, document } = await searchParams;
  if (typeof batch === "string") return <BatchProcessView key={batch} id={batch} />;
  if (typeof document === "string") return <Viewer id={document} process />;
  return <BatchProcessForm kind="parse" />;
}
