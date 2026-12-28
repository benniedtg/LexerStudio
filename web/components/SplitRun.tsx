"use client";

import { useEffect, useState } from "react";

import { ParsedWith } from "@/components/ParseModeField";
import { type RunTab, RunTabs } from "@/components/RunTabs";
import { SplitCategories, SplitProblemNote } from "@/components/SplitCategories";
import { SplitResults } from "@/components/SplitResults";
import { ApiError, getSplit, isActive, jobProgress, newestSplit, stageLabel, startSplit } from "@/lib/api";
import { isComplete, NEW_SPLIT, problemOf, type SplitProblem } from "@/lib/split";
import type { DocumentInfo, SplitOut, SplitSettings } from "@/lib/types";

const POLL_MS = 1500;

const settingsOf = ({ categories, allow_uncategorized }: SplitOut): SplitSettings => ({ categories, allow_uncategorized });

/** A document's split, `runId` or its newest, beside its pages. Configuration: its categories, to look at or to run
 *  again changed. Results: the wait, then the result. */
export function SplitRun({ doc, runId, onPage }: { doc: DocumentInfo; runId?: string; onPage: (page: number) => void }) {
  const docId = doc.id;
  const [splitId, setSplitId] = useState<string | null>(runId ?? null);
  const [split, setSplit] = useState<SplitOut | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [tab, setTab] = useState<RunTab>("results");
  const [draft, setDraft] = useState<SplitSettings | null>(null); // under Configuration; null until the split is loaded
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<SplitProblem | null>(null);

  useEffect(() => {
    if (runId) return;
    let live = true;
    newestSplit(docId).then(
      (newest) => {
        if (!live) return;
        if (newest) {
          setSplitId(newest.split_id);
          return;
        }
        setDraft(NEW_SPLIT);
        setTab("configuration");
      },
      (e) => live && setLoadError(e instanceof Error ? e.message : String(e)),
    );
    return () => {
      live = false;
    };
  }, [docId, runId]);

  // Load the split, and look again until it is done. A failed look is tried again, unless the split is gone.
  useEffect(() => {
    if (splitId === null) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const look = async () => {
      try {
        const out = await getSplit(splitId);
        if (!live) return;
        setSplit(out);
        setDraft((d) => d ?? settingsOf(out));
        if (!isActive(out.status)) return;
      } catch (e) {
        if (!live) return;
        if (e instanceof ApiError && e.status === 404) {
          setLoadError(e.message);
          return;
        }
      }
      timer = setTimeout(look, POLL_MS);
    };
    look();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [splitId]);

  const run = async (settings: SplitSettings) => {
    setSending(true);
    setProblem(null);
    setLoadError(null);
    try {
      const { split: started } = await startSplit(docId, settings);
      if (started.split_id !== splitId) setSplit(null); // the same one: its result still stands
      setSplitId(started.split_id);
      // The address still names the split it opened: a reload should now show this one, the newest.
      if (runId) window.history.replaceState(null, "", `/split?document=${encodeURIComponent(docId)}`);
      setTab("results");
    } catch (e) {
      setProblem(problemOf(e));
    } finally {
      setSending(false);
    }
  };

  if (!draft) {
    return loadError
      ? <p role="alert" className="p-4 text-sm text-red-300">Could not load the split: {loadError}</p>
      : <p className="p-4 text-sm text-ink-muted">Loading…</p>;
  }
  const waiting = splitId !== null && !loadError && (!split || isActive(split.status));
  return (
    <RunTabs
      tab={tab}
      onTab={setTab}
      noResults={splitId === null}
      configuration={
        <>
          <fieldset disabled={sending} className="min-h-0 flex-1 space-y-4 overflow-auto p-4 text-sm">
            {doc.job && <ParsedWith mode={doc.parsing.mode} />}
            <SplitCategories
              value={draft}
              problem={problem}
              onChange={(next) => {
                setProblem(null);
                setDraft(next);
              }}
            />
          </fieldset>
          <div className="shrink-0 border-t border-edge p-4 text-sm">
            <SplitProblemNote problem={problem} />
            <button type="button" onClick={() => run(draft)} disabled={!isComplete(draft) || sending || waiting}
              className="h-9 w-full rounded-xl font-medium btn-primary">
              {sending ? "Starting…" : waiting ? "A split is running" : "Run split"}
            </button>
          </div>
        </>
      }
      results={
        loadError ? <p role="alert" className="p-4 text-sm text-red-300">Could not load the split: {loadError}</p>
        : !split ? <p className="p-4 text-sm text-ink-muted">Loading…</p>
        : isActive(split.status) ? <Waiting doc={doc} split={split} />
        : (
          <Finished doc={doc} split={split} problem={problem} sending={sending} onPage={onPage} onChange={setSplit}
            onAgain={() => run(settingsOf(split))} />
        )
      }
    />
  );
}

/** A split that is done: its result, or why there is none, and a way to run it again as it was. */
function Finished({ doc, split, problem, sending, onPage, onChange, onAgain }: {
  doc: DocumentInfo;
  split: SplitOut;
  problem: SplitProblem | null;
  sending: boolean;
  onPage: (page: number) => void;
  onChange: (split: SplitOut) => void;
  onAgain: () => void;
}) {
  const again = (
    <button type="button" onClick={onAgain} disabled={sending} className="shrink-0 rounded-xl px-2.5 py-1 font-medium btn">
      {sending ? "Starting…" : "Run again"}
    </button>
  );
  if (split.status === "failed") {
    return (
      <div className="space-y-3 p-4 text-sm">
        <div className="rounded-2xl border border-red-400/30 bg-red-400/15 p-4 text-red-300">
          <p className="font-medium">The split failed</p>
          {split.error && <p className="mt-1">{split.error.message}</p>}
        </div>
        <SplitProblemNote problem={problem} />
        {again}
      </div>
    );
  }
  return (
    <>
      {split.stale && (
        <div className="shrink-0 border-b border-warn/30 bg-warn/15 px-4 py-2 text-sm text-warn">
          <div className="flex items-center justify-between gap-3">
            <span>The document was parsed again after this split, so its page numbers may differ.</span>
            {again}
          </div>
          <SplitProblemNote problem={problem} />
        </div>
      )}
      <SplitResults key={split.split_id} split={split} filename={doc.filename} onPage={onPage} onChange={onChange} />
    </>
  );
}

/** What the split is waiting for or doing, and its estimated time left. */
function Waiting({ doc, split }: { doc: DocumentInfo; split: SplitOut }) {
  const parse = jobProgress(doc.job);
  const running = split.status === "running";
  return (
    <div className="p-4 text-sm">
      <div role="status" className="rounded-2xl p-4 edged">
        <p className="flex items-center gap-2 font-medium">
          <span className="size-1.5 animate-pulse rounded-full bg-ink" />
          {running ? "Splitting the document" : parse ? "Reading the document first" : "Queued"}
        </p>
        <p className="mt-1 text-ink-muted">
          {running ? stageLabel(split.job.stage ?? "preparing", split.job.eta_s) : (parse ?? stageLabel("queued"))}
        </p>
        <p className="mt-3 text-xs text-ink-muted">You can close this page. The result is here when you open the document again.</p>
      </div>
    </div>
  );
}
