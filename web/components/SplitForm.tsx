"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { ParseModeField } from "@/components/ParseModeField";
import { SplitCategories, SplitProblemNote } from "@/components/SplitCategories";
import { parseWithMode, startSplit, uploadFile } from "@/lib/api";
import { isComplete, NEW_SPLIT, problemOf, type SplitProblem } from "@/lib/split";
import type { ParseMode, SplitSettings } from "@/lib/types";

/** The PDF: being uploaded until it has a `documentId` or an `error`. */
type Upload = { file: File; progress: number; documentId?: string; error?: string };

/** Split's start page: one PDF, how to parse it, and the categories to look for. */
export function SplitForm() {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const latest = useRef(0); // the newest upload: an older one's answer is dropped
  const [upload, setUpload] = useState<Upload | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [mode, setMode] = useState<ParseMode>("standard");
  const [settings, setSettings] = useState<SplitSettings>(NEW_SPLIT);
  const [starting, setStarting] = useState(false);
  const [problem, setProblem] = useState<SplitProblem | null>(null);
  const documentId = upload?.documentId;

  async function send(file: File) {
    const mine = ++latest.current;
    const update = (next: Omit<Upload, "file">) => mine === latest.current && setUpload({ file, ...next });
    update({ progress: 0 });
    try {
      const out = await uploadFile(file, (progress) => update({ progress }));
      update({ progress: 100, documentId: out.document.id });
    } catch (e) {
      update({ progress: 0, error: e instanceof Error ? e.message : String(e) });
    }
  }

  function choose(files: FileList) {
    if (starting || !files.length) return;
    if (files.length > 1 || !/\.pdf$/i.test(files[0].name)) {
      setFileError("Split takes one PDF at a time.");
      return;
    }
    setFileError(null);
    setProblem(null);
    void send(files[0]);
  }

  async function start() {
    if (!documentId) return;
    setStarting(true);
    setProblem(null);
    try {
      // The split first: it waits for the parse, and refused categories then cost no parse.
      await startSplit(documentId, settings);
      await parseWithMode(documentId, mode);
      router.replace(`/split?document=${encodeURIComponent(documentId)}`);
    } catch (e) {
      setProblem(problemOf(e));
      setStarting(false);
    }
  }

  return (
    <div className="flex h-full flex-col">
      <header className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 border-b border-edge px-4 py-2.5">
        <h1 className="font-semibold">New split</h1>
        <Link href="/split/history" className="ml-auto rounded-xl px-3 py-1.5 text-sm font-medium btn">History</Link>
      </header>

      <div className="grid min-h-0 flex-1 grid-rows-[minmax(0,1fr)_minmax(0,2fr)] md:grid-cols-2 md:grid-rows-1">
        <section
          aria-label="File"
          className="flex min-h-0 flex-col gap-4 overflow-auto p-4 md:p-6"
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
          }}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            choose(event.dataTransfer.files);
          }}
        >
          <button
            type="button"
            disabled={starting}
            onClick={() => input.current?.click()}
            className={"flex min-h-32 shrink-0 flex-col items-center justify-center gap-1 rounded-2xl border-2 border-dashed px-4 py-5 text-center transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:opacity-50 " +
              (dragging ? "border-accent bg-accent/15" : "border-edge-strong bg-well hover:border-accent")}
          >
            <span className="text-sm font-medium">{upload ? "Drag another PDF here to replace it" : "Drag a PDF here to upload"}</span>
            <span className="text-xs text-ink-muted">or click to browse</span>
          </button>
          <input ref={input} type="file" accept=".pdf" hidden aria-label="Choose a PDF"
            onChange={(event) => {
              if (event.target.files) choose(event.target.files);
              event.target.value = "";
            }} />
          {fileError && <p role="alert" className="text-xs text-red-300">{fileError}</p>}
          {upload && (
            <div className="rounded-xl p-3 edged">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="min-w-0 break-all text-sm font-medium">{upload.file.name}</span>
                <span className={"text-xs " + (upload.error ? "text-red-300" : "text-ink-muted")}>
                  {upload.error ? "Upload failed" : documentId ? "Ready" : "Uploading"}
                </span>
              </div>
              {!upload.error && !documentId && (
                <progress max={100} value={upload.progress} aria-label={"Uploading " + upload.file.name} className="mt-2 w-full accent-accent" />
              )}
              {upload.error && (
                <div className="mt-1 flex items-start justify-between gap-3 text-xs">
                  <p role="alert" className="text-red-300">{upload.error}</p>
                  <button type="button" onClick={() => void send(upload.file)} className="shrink-0 text-accent hover:underline">Retry upload</button>
                </div>
              )}
            </div>
          )}
        </section>

        <section aria-label="Configuration" className="flex min-h-0 flex-col border-t border-edge bg-panel md:border-l md:border-t-0">
          <h2 className="border-b border-edge px-4 py-3 font-semibold">Configuration</h2>
          <fieldset disabled={starting} className="min-h-0 flex-1 space-y-4 overflow-auto p-4 text-sm">
            <ParseModeField id="split-mode" name="parse-mode" mode={mode} onChange={setMode} />
            <SplitCategories
              value={settings}
              problem={problem}
              onChange={(next) => {
                setSettings(next);
                setProblem(null);
              }}
            />
          </fieldset>
          <div className="border-t border-edge p-4">
            <SplitProblemNote problem={problem} />
            <button type="button" onClick={start} disabled={!documentId || !isComplete(settings) || starting}
              className="h-9 w-full rounded-xl text-sm font-medium btn-primary">
              {starting ? "Starting…" : "Run split"}
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
