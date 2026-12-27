import { Suspense } from "react";

import { SplitForm } from "@/components/SplitForm";
import { Viewer } from "@/components/Viewer";

export default function SplitPage({ searchParams }: PageProps<"/split">) {
  // The selected document is only known at request time.
  return (
    <Suspense fallback={<p className="p-6 text-sm text-ink-muted">Loading…</p>}>
      <Split searchParams={searchParams} />
    </Suspense>
  );
}

/** No document yet: upload it. Otherwise the document's pages beside its newest split. */
async function Split({ searchParams }: Pick<PageProps<"/split">, "searchParams">) {
  const { document } = await searchParams;
  if (typeof document === "string") return <Viewer key={document} id={document} split />;
  return <SplitForm />;
}
