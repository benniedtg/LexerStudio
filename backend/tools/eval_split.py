"""Splitting a PDF into its documents (M6): the run mode and the scorer (docs/m6-plan.md §6).

usage (from backend/; --run needs LEXER_STUDIO_SPLIT_URL and LEXER_STUDIO_MODEL_API_KEY exported, and the VLM's settings too for
a bundle not parsed yet, see docs/model-server.md):
  uv run python tools/eval_split.py --half tuning|checking|gate|fresh --results DIR [--run] [--bundles DIR]

--bundles is the folder of test bundles, kept outside the repository. Its label files make the two halves and the gate:
  labels.json          the first real bundles, all checking; the single files listed there only feed the joined ones
  joined/labels.json   the bundles made by joining those single files, all tuning
  real/labels.json     the later real bundles, each with its own `half`
  gate/labels.json     the new bundles for the final check, in neither half whatever their `half` says
  fresh/labels.json    ten more for the launch check, since the ones in gate/ were looked at; in neither half either
--results holds one <bundle>.json per bundle of the half, with the split response's `segments` (docs/m6-plan.md §2).
A missing bundle stops the scoring, since leaving one out would change the figure.

--run splits each bundle first and writes those files, then scores them. Each bundle is parsed once, as a job does it:
Docling on this machine, then the figures read on the model server (without it a page scanned as one picture has no
text). Both parses and the page images are kept in ~/datasets/split-eval. All parsing comes before the first split, so
that Split's own server isn't kept waiting. A bundle that already has a result is not run again, so an
interrupted run carries on; give each new setting its own --results folder. The result files hold pages, categories and
scores, no page text.

Measures, as counts:
  right       labelled documents found with the same category and exactly the same pages
  sure        segments scoring CUT or more, and how many of those are right
  breaks      page breaks the labels have, those missed, and those invented
  high pages  pages scoring CUT or more, and how many have the right category and the right break before them

Only bundle names and numbers are printed, never document text. The scorer imports nothing from lexer_studio, so it stays
independent of what it measures; only --run does.
"""

import argparse
import json
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CUT = 0.90
PARSES = Path.home() / "datasets" / "split-eval"
MEASURES = ("labelled", "right", "found", "sure", "sure_right", "breaks", "missed", "invented", "high", "high_right")


def load_half(root: Path, half: str) -> dict[str, dict]:
    """The label entries of one half, `gate` or `fresh`, by file name, each with its PDF's `path` and `categories`."""
    folders = (root, root / "joined", root / "real", root / "gate", root / "fresh")
    labels = {folder: json.loads((folder / "labels.json").read_text()) for folder in folders}
    singles = {
        document["from"] for entry in labels[root / "joined"]["files"].values() for document in entry["documents"]
    }
    files = {}
    for folder, held in labels.items():
        for name, entry in held["files"].items():
            own_half = entry.get("half") or ("tuning" if folder.name == "joined" else "checking")
            if folder.name in ("gate", "fresh"):
                own_half = folder.name
            if own_half == half and not (folder == root and name in singles):
                categories = held["category_sets"][entry["category_set"]]
                files[name] = entry | {"path": folder / name, "categories": categories}
    return files


def base_parse(pdf: Path):
    """(the parse before the model server, whether it was made now). Its PDF and page images stay in PARSES/work."""
    from lexer_studio.parse import ingest
    from lexer_studio.parse.pipeline import parse_document
    from tools.eval_extract import cached_parse

    def parse(path: Path):
        work = PARSES / "work" / path.stem
        shutil.rmtree(work, ignore_errors=True)
        data = path.read_bytes()
        return parse_document(
            data, ingest.sniff(data[:2048]), work, document_id="eval", job_id="eval", classify_figures=True
        )

    response, how, _ = cached_parse({"stem": pdf.stem, "pdf": pdf}, PARSES, parse)
    return response, how == "parsed"


def final_parse(pdf: Path):
    """The parse a split job would read."""
    from lexer_studio.parse import vlm_pass
    from lexer_studio.parse.budget import Deadline
    from lexer_studio.schema import EnhanceConfig, ParseResponse

    response, new = base_parse(pdf)
    kept = PARSES / "final" / f"{pdf.stem}.json"
    if kept.exists() and not new:
        return ParseResponse.model_validate_json(kept.read_text())
    shutil.rmtree(PARSES / "storage" / pdf.stem, ignore_errors=True)
    vlm_pass._available(vlm_pass.probe, Deadline(1, time.monotonic()), 5.0)  # the server sleeps when idle
    deadline = Deadline(response.usage.num_pages, time.monotonic())
    with ThreadPoolExecutor(1) as warm:
        normalized = PARSES / "work" / pdf.stem / "normalized.pdf"
        vlm_pass.run(response, normalized, pdf.stem, EnhanceConfig(), deadline, warm.submit(vlm_pass.probe))
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(response.model_dump_json())
    return response


def wake_split_server() -> None:
    """Split's server sleeps when idle and takes minutes to start."""
    from lexer_studio.config import settings
    from lexer_studio.gpu import models

    give_up = time.monotonic() + settings.vlm_wait_s
    while True:
        try:
            models.chat(
                None, "Reply with 1.", server=settings.split_url, model=settings.split_model, max_tokens=1, timeout_s=5
            )
            return
        except models.ModelServerUnavailable:
            if time.monotonic() > give_up:
                raise
            time.sleep(5)


def run_half(files: dict[str, dict], results: Path) -> None:
    """Split each bundle that has no result yet."""
    from tools.eval_search import EVAL_DB

    os.environ["LEXER_STUDIO_DATABASE_URL"] = EVAL_DB  # before lexer_studio reads its settings; nothing here opens it
    os.environ["LEXER_STUDIO_STORAGE_DIR"] = str(PARSES / "storage")
    from lexer_studio.split.result import Category
    from lexer_studio.split.run import Splitter

    results.mkdir(parents=True, exist_ok=True)
    waiting = {name: entry for name, entry in files.items() if not (results / name).with_suffix(".json").exists()}
    parses = {name: final_parse(entry["path"]) for name, entry in waiting.items()}
    if waiting:
        wake_split_server()
    for name, entry in waiting.items():
        images = PARSES / "work" / entry["path"].stem / "pages"
        started = time.perf_counter()
        split = Splitter(
            parses[name], lambda page, images=images: (images / f"{page}.webp").read_bytes(),
            [Category(**category) for category in entry["categories"]],
        ).split()
        result = {
            "seconds": round(time.perf_counter() - started, 1),
            "usage": split.usage,
            "segments": [
                {
                    "category": segment.category,
                    "score": segment.score,
                    "pages": [{"page": p.page, "score": p.score, "weakest": p.weakest} for p in segment.pages],
                }
                for segment in split.segments
            ],
        }
        (results / name).with_suffix(".json").write_text(json.dumps(result, indent=1))
        print(f"{name}: {entry['pages']} pages, {result['seconds']} s, {split.usage['calls']} calls", flush=True)


def is_sure(score: float | None) -> bool:
    return score is not None and score >= CUT


def score_bundle(entry: dict, segments: list[dict]) -> dict[str, int]:
    pages = [page["page"] for segment in segments for page in segment["pages"]]
    if pages != list(range(1, entry["pages"] + 1)):
        raise ValueError("the segments must hold every page once, in order")

    truth = {(*document["pages"], document["category"]) for document in entry["documents"]}
    found = [(s["pages"][0]["page"], s["pages"][-1]["page"], s["category"]) for s in segments]
    sure = [span for span, segment in zip(found, segments, strict=True) if is_sure(segment["score"])]

    breaks = {first for first, _, _ in truth if first > 1}
    found_breaks = {first for first, _, _ in found if first > 1}
    category = {page: name for first, last, name in truth for page in range(first, last + 1)}
    high = [(page["page"], s["category"]) for s in segments for page in s["pages"] if is_sure(page["score"])]
    high_right = [p for p, name in high if name == category[p] and (p in breaks) == (p in found_breaks)]

    return {
        "labelled": len(truth),
        "right": len(truth.intersection(found)),
        "found": len(found),
        "sure": len(sure),
        "sure_right": len(truth.intersection(sure)),
        "breaks": len(breaks),
        "missed": len(breaks - found_breaks),
        "invented": len(found_breaks - breaks),
        "high": len(high),
        "high_right": len(high_right),
    }


def passes(total: dict[str, int]) -> tuple[bool, bool]:
    """The bar to ship (D11): 85% of documents right, and 95% of the sure segments. Never being sure is no pass."""
    return (
        total["right"] * 100 >= 85 * total["labelled"],
        total["sure"] > 0 and total["sure_right"] * 100 >= 95 * total["sure"],
    )


def report(rows: dict[str, dict[str, int]]) -> str:
    total = {measure: sum(row[measure] for row in rows.values()) for measure in MEASURES}
    width = max(len(name) for name in rows)
    lines = [f"{'bundle':{width}}  {'right':>9}  {'sure right':>10}  {'breaks missed':>13}  invented  high pages right"]
    for name, row in [*rows.items(), ("all", total)]:
        lines.append(
            f"{name:{width}}  {row['right']:>4}/{row['labelled']:<4}  {row['sure_right']:>5}/{row['sure']:<4}"
            f"  {row['missed']:>8}/{row['breaks']:<4}  {row['invented']:>8}  {row['high_right']:>11}/{row['high']}"
        )

    def share(part: int, whole: int) -> str:
        return f"{part} of {whole}" + (f" ({100 * part / whole:.1f}%)" if whole else "")

    right, sure = ("pass" if ok else "MISS" for ok in passes(total))
    return "\n".join(
        [
            *lines,
            "",
            f"documents right, bar 85%: {share(total['right'], total['labelled'])}: {right}",
            f"right among those scoring {CUT:.2f} or more, bar 95%: {share(total['sure_right'], total['sure'])}: {sure}",
            f"segments scoring {CUT:.2f} or more: {share(total['sure'], total['found'])}",
        ]
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Score split results against the labelled bundles.")
    parser.add_argument("--half", choices=["tuning", "checking", "gate", "fresh"], required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--run", action="store_true", help="split the bundles first")
    parser.add_argument("--bundles", type=Path, default=Path.home() / "dataset" / "split-bundles")
    args = parser.parse_args(argv)

    files = load_half(args.bundles, args.half)
    if args.run:
        run_half(files, args.results)
    rows, seconds = {}, 0.0
    for name, entry in files.items():
        result = json.loads((args.results / name).with_suffix(".json").read_text())
        rows[name] = score_bundle(entry, result["segments"])
        seconds += result.get("seconds", 0.0)
    print(report(rows))
    if seconds:
        print(f"seconds per page, after the parse: {seconds / sum(entry['pages'] for entry in files.values()):.2f}")


if __name__ == "__main__":
    main()
