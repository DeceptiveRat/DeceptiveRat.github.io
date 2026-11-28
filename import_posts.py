#!/usr/bin/env python3
"""Copy posts from the Study_Blog repository into content/posts/.

content/posts/manifest.json lists which posts to copy and the edits to re-apply
each time (for example, removing download links). Images a post embeds are
copied too; with --webp (the default) they are stored as lossless WebP no wider
than the manifest's image_max_width, and the embeds are rewritten to match.

Usage:
    python3 import_posts.py ../Study_Blog          # copy, converting images to WebP
    python3 import_posts.py ../Study_Blog --no-webp
Then run python3 build.py.

Nothing is written unless every post imports cleanly.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
EMBED_RE = re.compile(r"!\[\[([^\]\n]+?)\]\]")
FENCE_OPEN_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")


class PostImportError(ValueError):
    """Raised when a post cannot be imported. `slug` names the post."""

    def __init__(self, slug: str, reason: str):
        super().__init__(f"{slug}: {reason}")
        self.slug = slug
        self.reason = reason


def _outside_fences(text):
    """Yield (line_index, line, in_code) for each line of text."""
    fence = None
    for i, line in enumerate(text.split("\n")):
        stripped = line.strip()
        if fence:
            if stripped.startswith(fence) and set(stripped) == {fence[0]}:
                fence = None
            yield i, line, True
            continue
        opening = FENCE_OPEN_RE.match(line)
        if opening:
            fence = opening.group(1)
            yield i, line, True
            continue
        yield i, line, False


def _embeds(text):
    """Embed targets (without |size) outside code fences, in order, unique."""
    found = []
    for _, line, in_code in _outside_fences(text):
        if in_code:
            continue
        for match in EMBED_RE.finditer(line):
            target = match.group(1).split("|", 1)[0].strip()
            if target not in found:
                found.append(target)
    return found


def _rewrite_embeds(text, renames):
    """Replace embed targets according to renames {target: new_name}, outside code fences."""
    lines = text.split("\n")

    def swap(match):
        target, _, size = match.group(1).partition("|")
        new = renames.get(target.strip())
        if new is None:
            return match.group(0)
        return f"![[{new}|{size}]]" if size else f"![[{new}]]"

    for i, line, in_code in _outside_fences(text):
        if not in_code:
            lines[i] = EMBED_RE.sub(swap, line)
    return "\n".join(lines)


def _find_image(target, source_root, slug, index):
    name = target.replace("\\", "/").rsplit("/", 1)[-1]
    candidates = index.get(name, [])
    if "/" in target.replace("\\", "/"):
        wanted = target.replace("\\", "/")
        candidates = [c for c in candidates if c.relative_to(source_root).as_posix().endswith(wanted)] or candidates
    if not candidates:
        raise PostImportError(slug, f"embedded image not found under the source: {target}")
    if len(candidates) > 1:
        raise PostImportError(slug, f"embedded image name is ambiguous, add its folder: {target}")
    return candidates[0]


def _apply_edits(text, edits, slug):
    for k, edit in enumerate(edits):
        find, replace = edit.get("find"), edit.get("replace", "")
        if not isinstance(find, str) or not find:
            raise PostImportError(slug, f"edit {k}: 'find' is empty or missing")
        if not isinstance(replace, str):
            raise PostImportError(slug, f"edit {k}: 'replace' must be text")
        count = text.count(find)
        if count != 1:
            raise PostImportError(slug, f"edit {k}: 'find' text found {count} times (must be exactly once)")
        text = text.replace(find, replace, 1)
    return text


def import_posts(manifest_file, source_root, posts_root, convert_image=None) -> list[str]:
    """Import every post in the manifest. Returns the relative paths written."""
    source_root = Path(source_root).resolve()
    posts_root = Path(posts_root)
    manifest = json.loads(Path(manifest_file).read_text(encoding="utf-8"))
    posts = manifest.get("posts")
    if not isinstance(posts, list):
        raise PostImportError("manifest", "'posts' must be a list")

    image_index: dict[str, list[Path]] = {}
    for path in sorted(source_root.rglob("*")):
        if path.is_file() and ".git" not in path.relative_to(source_root).parts:
            image_index.setdefault(path.name, []).append(path)

    staging = Path(tempfile.mkdtemp(prefix=".import-", dir=posts_root))
    written = []
    try:
        seen = set()
        for post in posts:
            slug = post.get("slug") if isinstance(post, dict) else None
            if not isinstance(slug, str) or not SLUG_RE.match(slug) or slug in seen:
                raise PostImportError(str(slug), "slug must be a unique lowercase slug such as 'notepad-memory'")
            seen.add(slug)
            source = (source_root / str(post.get("source", ""))).resolve()
            if not source.is_relative_to(source_root) or not source.is_file():
                raise PostImportError(slug, f"source not found inside {source_root}: {post.get('source')}")
            text = _apply_edits(source.read_text(encoding="utf-8"), post.get("edits", []), slug)

            out_dir = staging / slug
            out_dir.mkdir()
            renames = {}
            for target in _embeds(text):
                image = _find_image(target, source_root, slug, image_index)
                if convert_image is None:
                    new_name = image.name
                    shutil.copy2(image, out_dir / new_name)
                else:
                    new_name = convert_image(image, out_dir)
                if new_name != image.name:
                    renames[target] = new_name
                written.append(f"{slug}/{new_name}")
            text = _rewrite_embeds(text, renames)
            (out_dir / "index.md").write_text(text, encoding="utf-8")
            written.append(f"{slug}/index.md")

        for slug in seen:
            target = posts_root / slug
            if target.exists():
                shutil.rmtree(target)
            (staging / slug).rename(target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return written


def make_webp_converter(max_width: int):
    """Converter that stores an image as lossless WebP no wider than max_width (needs ImageMagick)."""

    def convert(src_path, dest_dir):
        name = Path(src_path).stem + ".webp"
        subprocess.run(
            ["magick", str(src_path), "-resize", f"{max_width}x>", "-define", "webp:lossless=true", str(Path(dest_dir) / name)],
            check=True,
        )
        return name

    return convert


def main(argv=None) -> int:
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("source_root", nargs="?", default=str(root.parent / "Study_Blog"), help="path to the Study_Blog checkout")
    parser.add_argument("--no-webp", action="store_true", help="copy images as they are instead of converting to WebP")
    args = parser.parse_args(argv)
    manifest = root / "content" / "posts" / "manifest.json"
    max_width = json.loads(manifest.read_text(encoding="utf-8")).get("image_max_width", 1400)
    converter = None if args.no_webp else make_webp_converter(max_width)
    try:
        written = import_posts(manifest, args.source_root, root / "content" / "posts", converter)
    except PostImportError as exc:
        print(f"import failed, nothing was changed: {exc}", file=sys.stderr)
        return 1
    print(f"Imported {len(written)} files. Now run: python3 build.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
