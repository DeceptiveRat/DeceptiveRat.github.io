# Seungsu Kim (DeceptiveRat)

Digital forensics, OS internals, and AI agent security.

The portfolio itself is at https://deceptiverat.github.io (Korean: https://deceptiverat.github.io/ko/).

---

## Maintaining this site

All page text, in English and Korean, lives in one file: `content/site.json`. The HTML pages are generated from it, so never edit them by hand.

Setup, once: `python3 -m pip install -r requirements-dev.txt` (tested on Python 3.14).

1. Edit `content/site.json`. Any text value can be a plain string (same in both languages) or `{"en": "...", "ko": "..."}`.
2. Run `python3 build.py`. It validates the content first; on an error it names the failing field (for example `projects[2].subtitle.ko`) and writes nothing. It also stops if a page or a post would show the address in `site.email`, as text or in a hex dump; it cannot read images, so check screenshots yourself. It writes `sitemap.xml` and `robots.txt`.
3. Run the tests: `python3 -m pytest`.
4. Commit the content change together with the regenerated files. The GitHub Actions check (`.github/workflows/check.yml`) fails if you forget to rebuild, or if a test fails.

Generated (do not edit): `index.html`, `about.html`, `resume.html`, `writing.html`, `feed.xml`, `404.html`, `project.html`, `sitemap.xml`, `robots.txt`, `projects/`, `ko/`, `writing/`, `images/`. The build deletes and rebuilds those four folders and the optional top-level pages (`about.html`, `resume.html`, `writing.html`, `feed.xml`) every time.

Hand-edited: `style.css`, `site.js`, `favicon.svg`, `og.png`, `fonts/`, `content/`, `build.py`, `import_posts.py`, `draw_previews.py`, `tests/`.

### Posts

A Writing entry with a `slug` is published as a page from `content/posts/<slug>/index.md`. The posts are copies of Study_Blog write-ups, managed by `import_posts.py`:

- `content/posts/manifest.json` lists each post's source file and the edits to re-apply on every import (removed download links, spelling fixes). Each edit's `find` text must match exactly once, or the import stops without changing anything.
- To refresh the copies after editing posts in Study_Blog: `python3 import_posts.py ../Study_Blog`, then `python3 build.py`. Images are stored as lossless WebP no wider than 1400px (needs ImageMagick); use `--no-webp` to copy them as they are.
- Long posts get a table of contents automatically, and code blocks in a programming language are syntax-highlighted.
- A Writing entry can have a `date` (`YYYY-MM-DD`, a real date). It is shown on the lists and the post page, and dated entries go into the Atom feed `feed.xml`, newest first. Published posts also show a reading time: the words outside code blocks divided by 200, rounded up.
- `site.writingOnHome` (a number) shows only the first N entries on the home page, with a link to `writing.html`, which lists every entry with a topic filter. Leave it out to show everything on the home page (and build no `writing.html`).
- Link preview: `"ogImage": "<slug>-og.png"` on a Writing entry is the picture shown when the post is shared. `python3 draw_previews.py` draws it in `content/images/` from the post's title and topic (needs Inkscape); run it again after changing either one, then rebuild. It only draws files with that exact name, so a picture you made yourself is safe under any other name.
- To add one new post without re-importing the others, add it to the manifest and import a one-entry copy of the manifest (see `import_posts.import_posts`).

### Projects

- Project links and card links can point at a post instead of a URL: `{"label": ..., "post": "<slug>"}`.
- `"featured": true` puts a project in the featured grid at the top of the Projects section, with its image as a thumbnail. Keep the number of featured projects even: the grid has two columns, and an odd last card stretches across the row.
- Project images: add `"image": {"src": "<file>.webp", "alt": ..., "caption": ...}` and put the file in `content/images/` (PNG, SVG or WebP). Diagrams are drawn as SVG in `content/diagrams/`; render one with `inkscape content/diagrams/<name>.svg --export-type=png --export-width=1600 --export-filename=/tmp/<name>.png`, then convert it with `magick /tmp/<name>.png -define webp:lossless=true content/images/<name>.webp`.
- Who did what: `"contribution": {"mine": [...], "team": [...]}` shows a "My part" box (and a "Team's part" box when `team` is given) under the project's table. Use it on team projects; leave out names.
- Metric tiles: `"metrics": [{"value": "1,273", "label": "tests"}, ...]` shows a row of number tiles at the top of the project page.
- Link preview: `"ogImage": "<id>-og.png"` is the picture shown when the project page is shared (PNG only, about 1200x630, in `content/images/`). Pages without one use `og.png`. The current ones are the card thumbnails padded to that shape, for example `magick content/images/<name>-thumb.webp -background '#0f172a' -gravity center -extent 1200x630 content/images/<id>-og.png` (use the image's own background colour).
- Card thumbnails: add `"thumb": "<file>-thumb.webp"` to `image` to show a 2:1 crop on the featured card instead of the full image; the project page keeps the full image. The current thumbnails were cut from the full images, then converted to WebP as above:
  - diagrams: `inkscape content/diagrams/<name>.svg --export-type=png --export-area=<x0>:<y0>:<x1>:<y1> --export-width=1200 --export-filename=/tmp/<name>-thumb.png` (AISI: `296:28:896:328`, with the diagram's title line removed first; agent-board: `330:70:1170:490`);
  - screenshots: `magick content/images/<name>.webp -crop <w>x<h>+<x>+<y> +repage /tmp/<name>-thumb.png` (Antigravity-Rewinder: `875x437+0+0`; Notepad VAD layout: `652x326+300+30`).

### Optional extras

- **Résumé:** `resume` (a `summary` and a list of `achievements`) builds `resume.html` (and the Korean copy). Experience, projects, skills and the profile rows are pulled from the rest of `content/site.json`, so they stay in sync. The page has a Print / Save as PDF button that prints a compact A4 version. Remove `resume` to remove the page.
- **CV:** put a PDF at `cv.pdf` in the repository root and rebuild. A CV button appears in the sidebar only while that file exists. Saving the résumé page as PDF is one way to make it; note that the PDF then contains your email address as plain text.
- **About page:** `about` builds `about.html` (and the Korean copy), linked from the home sidebar and every footer. It has a `title`, an optional `lede`, and `sections`; each section has a `heading`, a `layout` (`"cards"`, the default, or `"timeline"`) and `items` with a `title`, a `text` and an optional `label` (the date column on a timeline). Remove `about` to remove the page.
- **Headline:** `site.tagline` is the large headline at the top of the home page. Without it, the section keeps its plain title.
- **Introduction:** `site.intro` in `content/site.json` is the paragraph under the headline.
- **Highlights:** `site.highlights` is a list of `{"value": ..., "label": ...}` tiles shown under the introduction, for example `{"value": "1st", "label": "..."}`. Leave it out to show no tiles.
- **Link preview image:** `og.png` is rendered from `content/og.svg` with `inkscape content/og.svg --export-type=png --export-filename=og.png`.

Fonts (IBM Plex Sans, JetBrains Mono) are self-hosted under the SIL Open Font License; see `fonts/OFL-*.txt`.

Commit messages follow the template in `.gitmessage`. Enable it once with `git config commit.template .gitmessage`.
