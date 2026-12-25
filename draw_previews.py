#!/usr/bin/env python3
"""Draw the link preview images of the posts.

A Writing entry in content/site.json with "ogImage": "<slug>-og.png" gets that
file drawn in content/images/: the post's title and topic, in the post's own
language. An entry that names any other file is left alone, so a hand-made
picture is never overwritten.

Usage:
    python3 draw_previews.py      # needs Inkscape
Then run python3 build.py.

Nothing is drawn unless every title fits.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from build import ContentError, _text, _xml

# The title goes in this box, in pixels of the 1200x630 image.
BOX_TOP, BOX_WIDTH, BOX_HEIGHT = 185, 1000, 300
LINE_HEIGHT = 1.2
# Upper bounds for the letter widths of bold Liberation Sans, in units of the font size. Other characters: 1.
WIDTHS = {
    0.28: " ',./I\\ijl|",
    0.39: "!()*-:;[]`frt{}",
    0.56: '"#$0123456789J_aceksvxyz',
    0.62: "+<=>^~?FLTZbdghnopqu",
    0.78: "&ABCDEGHKNOPQRSUVXYw",
}


def _width(text):
    return sum(next((width for width, chars in WIDTHS.items() if ch in chars), 1) for ch in text)


def _wrap(words, limit):
    """Lines no wider than limit, or None when a word alone is wider."""
    lines = [""]
    for word in words:
        longer = f"{lines[-1]} {word}".strip()
        if _width(longer) <= limit:
            lines[-1] = longer
        else:
            lines.append(word)
    return lines if max(map(_width, lines)) <= limit else None


def _fit(title, path):
    """The largest font size at which the title fits the box, and its lines at that size."""
    words = title.split()
    for size in range(80, 23, -4):
        limit = BOX_WIDTH / size
        lines = _wrap(words, limit)
        if lines and len(lines) * LINE_HEIGHT * size <= BOX_HEIGHT:
            # Narrow the lines while their number stays the same, so that no word is left alone at the end.
            while (evened := _wrap(words, limit)) and len(evened) == len(lines):
                lines = evened
                limit -= 0.25
            return size, lines
    raise ContentError(path, "is too long for a preview image")


def _svg(title, topic, handle, path):
    """The picture as SVG, in the style of content/og.svg."""
    size, lines = _fit(title, path)
    spans = "".join(
        f'<tspan x="98" y="{BOX_TOP + size * (0.8 + LINE_HEIGHT * i):.0f}">{_xml(line)}</tspan>'
        for i, line in enumerate(lines)
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
  <rect width="1200" height="630" fill="#0f172a"/>
  <rect x="40" y="40" width="1120" height="550" fill="none" stroke="#334155" stroke-width="2"/>
  <rect x="40" y="40" width="6" height="550" fill="#22d3ee"/>
  <g font-family="DejaVu Sans Mono, Noto Sans CJK KR, monospace" font-size="30">
    <text x="100" y="125" fill="#22d3ee">{_xml(handle)}</text>
    <text x="100" y="545" fill="#94a3b8">{_xml(topic)}</text>
  </g>
  <text font-family="Liberation Sans, Noto Sans CJK KR, sans-serif" font-size="{size}" font-weight="700" fill="#e2e8f0">{spans}</text>
</svg>
"""


def draw_previews(content_file, images_root, render) -> list[str]:
    """Draw the preview of every post that asks for one, with render(svg, png_path). Returns the file names."""
    raw = json.loads(Path(content_file).read_text(encoding="utf-8"))
    pictures = {}
    for i, entry in enumerate(raw["writing"]):
        name = entry.get("ogImage")
        if name and "slug" in entry and name == f"{entry['slug']}-og.png":
            title, topic = (_text(entry[key], f"writing[{i}].{key}")[entry["postLang"]] for key in ("title", "topic"))
            pictures[name] = _svg(title, topic, raw["site"]["handle"], f"writing[{i}].title")
    for name, svg in pictures.items():
        render(svg, Path(images_root) / name)
    return list(pictures)


def render_with_inkscape(svg, png_path):
    with tempfile.TemporaryDirectory() as tmp:
        source, drawn = Path(tmp) / "preview.svg", Path(tmp) / "preview.png"
        source.write_text(svg, encoding="utf-8")
        subprocess.run(["inkscape", str(source), "--export-type=png", f"--export-filename={drawn}"], check=True)
        shutil.move(drawn, png_path)


def main() -> int:
    content = Path(__file__).resolve().parent / "content"
    try:
        drawn = draw_previews(content / "site.json", content / "images", render_with_inkscape)
    except ContentError as exc:
        print(f"nothing was drawn: content/site.json: {exc}", file=sys.stderr)
        return 1
    print(f"Drew {len(drawn)} images. Now run: python3 build.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
