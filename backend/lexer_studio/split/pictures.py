"""The page pictures that Split's prompts show, at the sizes the model was measured with (docs/m6-eval.md)."""

import base64
import io
from collections.abc import Callable
from functools import lru_cache

from PIL import Image


class PagePictures:
    """A file's page images as parts of a message. `page_image` gives the image the parse stored of a page, by its
    number from 1; it is called from several threads."""

    SIDE, QUALITY = 1024, 72  # the longer side in pixels, and the JPEG quality
    SMALL_SIDE, SMALL_QUALITY = 640, 80  # the same for the pictures in the windows
    KEPT = 32  # the questions about a page are neighbours in the queue, so a few pictures kept are enough

    def __init__(self, page_image: Callable[[int], bytes]):
        self._page_image = page_image
        self.sheet = lru_cache(maxsize=self.KEPT)(self._sheet)

    def _sheet(self, k: int) -> dict:
        """The picture of page index `k` for a question about single sheets."""
        with Image.open(io.BytesIO(self._page_image(k + 1))) as page:
            scale = self.SIDE / max(page.size)
            picture = page.convert("RGB").resize((round(page.width * scale), round(page.height * scale)))
        return self._part(picture, self.QUALITY)

    def small(self, k: int) -> dict:
        """The smaller one for a window of pages."""
        with Image.open(io.BytesIO(self._page_image(k + 1))) as page:
            picture = page.convert("RGB")
        picture.thumbnail((self.SMALL_SIDE, self.SMALL_SIDE), Image.Resampling.LANCZOS)
        return self._part(picture, self.SMALL_QUALITY)

    @staticmethod
    def _part(picture: Image.Image, quality: int) -> dict:
        out = io.BytesIO()
        picture.save(out, "JPEG", quality=quality)
        url = "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()
        return {"type": "image_url", "image_url": {"url": url}}
