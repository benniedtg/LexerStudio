"""Read one PDF and print it: python -m lexer_studio.fastmode FILE.pdf [--page N] [--markdown]"""

import argparse
from pathlib import Path

from lexer_studio.fastmode.parser import FastParser
from lexer_studio.markdown import markdown
from lexer_studio.parse import ingest


def main() -> None:
    args = argparse.ArgumentParser(description="Read a PDF's text by rules alone and print each page as laid out.")
    args.add_argument("file", type=Path)
    args.add_argument("--page", type=int, help="only this page")
    args.add_argument("--markdown", action="store_true", help="print the blocks as Markdown instead")
    asked = args.parse_args()
    pages = FastParser.read(ingest.open_pdf(asked.file.read_bytes()))
    blocks, spatial = FastParser.arrange(pages)
    for page, text in zip(pages, spatial):
        if asked.page in (None, page.number):
            found = [b for b in blocks if b.bbox.page == page.number]
            print(f"--- page {page.number}\n{page.problem or (markdown(found) if asked.markdown else text)}\n")


if __name__ == "__main__":
    main()
