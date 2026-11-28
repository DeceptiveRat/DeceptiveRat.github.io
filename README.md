# Seungsu Kim (DeceptiveRat)

Digital forensics, OS internals, and AI agent security.

The portfolio itself is at https://deceptiverat.github.io (Korean: https://deceptiverat.github.io/ko/).

---

## Maintaining this site

All page text, in English and Korean, lives in one file: `content/site.json`. The HTML pages are generated from it, so never edit them by hand.

1. Edit `content/site.json`. Any text value can be a plain string (same in both languages) or `{"en": "...", "ko": "..."}`.
2. Run `python3 build.py`. It validates the content first, and on an error it names the failing field (for example `projects[2].subtitle.ko`) and writes nothing.
3. Run the tests: `python3 -m pytest` (needs `pytest` and `hypothesis`).

Generated (do not edit): `index.html`, `404.html`, `project.html`, `projects/`, `ko/`, `writing/`, `images/`. The build deletes and rebuilds those four folders every time.

Hand-edited: `style.css`, `site.js`, `favicon.svg`, `og.png`, `fonts/`, `content/`, `build.py`, `tests/`.

Posts and images:

- **Posts:** a Writing entry with a `slug` is published as a page from `content/posts/<slug>/index.md`, with its embedded images in the same folder. The posts are copies of Study_Blog write-ups; `content/posts/SOURCES.md` records where each came from and what was changed.
- **Project images:** add `"image": {"src": "<file>.png", "alt": ..., "caption": ...}` to a project and put the file in `content/images/`. Diagrams are drawn as SVG in `content/diagrams/` and rendered with `inkscape content/diagrams/<name>.svg --export-type=png --export-width=1600 --export-filename=content/images/<name>.png`.

Optional extras:

- **CV:** put a PDF at `cv.pdf` in the repository root and rebuild. A CV button appears in the sidebar only while that file exists.
- **Introduction:** set `site.intro` in `content/site.json` to show a short paragraph above the profile table.
- **Link preview image:** `og.png` is rendered from `content/og.svg` with `inkscape content/og.svg --export-type=png --export-filename=og.png`.

Fonts (IBM Plex Sans, JetBrains Mono) are self-hosted under the SIL Open Font License; see `fonts/OFL-*.txt`.

Commit messages follow the template in `.gitmessage`. Enable it once with `git config commit.template .gitmessage`.
