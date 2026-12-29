"""Rule-based text reader for PDFs with a text layer: no AI model runs over the page (docs/fast-mode.md).

The characters' own positions give the words, the lines, the reading order and the page as fixed-width text. Scans have
no characters to read, so their pages come back with an error instead. This is parse mode "fast":
lexer_studio/parse/pipeline.py hands it the documents."""
