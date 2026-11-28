# Seungsu Kim (DeceptiveRat)

Digital forensics, OS internals, and AI agent security.

The portfolio itself is at https://deceptiverat.github.io (Korean: https://deceptiverat.github.io/ko/).

---

## Maintaining this site

All page text, in English and Korean, lives in one file: `content/site.json`. The HTML pages are generated from it, so never edit them by hand.

Setup, once: `python3 -m pip install -r requirements-dev.txt` (tested on Python 3.14).

1. Edit `content/site.json`. Any text value can be a plain string (same in both languages) or `{"en": "...", "ko": "..."}`.
2. Run `python3 build.py`. It validates the content first; on an error it names the failing field (for example `projects[2].subtitle.ko`) and writes nothing. It also writes `sitemap.xml` and `robots.txt`.
3. Run the tests: `python3 -m pytest`.
4. Commit the content change together with the regenerated files. The GitHub Actions check (`.github/workflows/check.yml`) fails if you forget to rebuild, or if a test fails.

Generated (do not edit): `index.html`, `404.html`, `project.html`, `sitemap.xml`, `robots.txt`, `projects/`, `ko/`, `writing/`, `images/`. The build deletes and rebuilds those four folders every time.

Hand-edited: `style.css`, `site.js`, `favicon.svg`, `og.png`, `fonts/`, `content/`, `build.py`, `import_posts.py`, `tests/`.

### Posts

A Writing entry with a `slug` is published as a page from `content/posts/<slug>/index.md`. The posts are copies of Study_Blog write-ups, managed by `import_posts.py`:

- `content/posts/manifest.json` lists each post's source file and the edits to re-apply on every import (removed download links, spelling fixes). Each edit's `find` text must match exactly once, or the import stops without changing anything.
- To refresh the copies after editing posts in Study_Blog: `python3 import_posts.py ../Study_Blog`, then `python3 build.py`. Images are stored as lossless WebP no wider than 1400px (needs ImageMagick); use `--no-webp` to copy them as they are.
- Long posts get a table of contents automatically, and code blocks in a programming language are syntax-highlighted.

### Projects

- Project links and card links can point at a post instead of a URL: `{"label": ..., "post": "<slug>"}`.
- `"featured": true` shows a project in the wide row at the top of the Projects section, with its image as a thumbnail.
- Project images: add `"image": {"src": "<file>.webp", "alt": ..., "caption": ...}` and put the file in `content/images/` (PNG, SVG or WebP). Diagrams are drawn as SVG in `content/diagrams/`; render one with `inkscape content/diagrams/<name>.svg --export-type=png --export-width=1600 --export-filename=/tmp/<name>.png`, then convert it with `magick /tmp/<name>.png -define webp:lossless=true content/images/<name>.webp`.

### Optional extras

- **CV:** put a PDF at `cv.pdf` in the repository root and rebuild. A CV button appears in the sidebar only while that file exists.
- **Introduction:** `site.intro` in `content/site.json` is the paragraph above the profile table.
- **Link preview image:** `og.png` is rendered from `content/og.svg` with `inkscape content/og.svg --export-type=png --export-filename=og.png`.

Fonts (IBM Plex Sans, JetBrains Mono) are self-hosted under the SIL Open Font License; see `fonts/OFL-*.txt`.

Commit messages follow the template in `.gitmessage`. Enable it once with `git config commit.template .gitmessage`.
