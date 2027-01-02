import { tidyResponse } from "@/components/ExtractResults";
import { getExtraction, getJobResult, getParseResult, getSplit, saveExcel } from "@/lib/api";
import { saveFile } from "@/lib/saveFile";
import { splitCsv, splitJson } from "@/lib/split";
import type { Feature, Run } from "@/lib/types";

type Download = { label: string; save: () => Promise<void> };

/** The files a finished run can be saved as: those its own result page offers. */
export function downloadsOf(feature: Feature, run: Run): Download[] {
  const { result_id: id, job_id: jobId, filename } = run;
  if (id === null || jobId === null || (run.status !== "succeeded" && run.status !== "partial")) return [];
  const name = filename.replace(/\.[^.]+$/, "");
  const json = (file: string, value: unknown) => saveFile(file, JSON.stringify(value, null, 2), "application/json");
  if (feature === "parse") {
    return [
      {
        label: "Markdown",
        save: async () => saveFile(`${name}.md`, (await getParseResult(id)).result.chunks.map((c) => c.content).join("\n\n"), "text/markdown"),
      },
      { label: "JSON", save: async () => json(`${name}.json`, await getJobResult(jobId)) },
      ...(run.has_table ? [{ label: "Excel", save: () => saveExcel("parse_results", id) }] : []),
    ];
  }
  if (feature === "extract") {
    return [
      { label: "JSON", save: async () => json(`${id}.json`, tidyResponse(await getExtraction(id))) },
      { label: "Excel", save: () => saveExcel("extractions", id) },
    ];
  }
  return [
    { label: "JSON", save: async () => saveFile(`${name}-split.json`, splitJson(await getSplit(id), filename), "application/json") },
    { label: "CSV", save: async () => saveFile(`${name}-split.csv`, splitCsv(await getSplit(id)), "text/csv") },
  ];
}
