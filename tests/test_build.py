"""Tests for build.py, the static generator for DeceptiveRat.github.io.

Specification under test (build_site(content_file, out_dir)):
- Reads one JSON content file and writes static HTML into out_dir:
  index.html, ko/index.html, projects/<id>.html, ko/projects/<id>.html,
  404.html and project.html (a redirect shim for old ?id= links).
- Every text value is either a plain string (same in both languages) or
  {"en": str, "ko": str}. Blank, NUL/control-character, or wrongly shaped
  values raise ContentError whose .path names the failing field.
- All content is validated before anything is written; a failing build
  leaves out_dir untouched. The generator owns projects/ and ko/, so pages
  for removed projects disappear on the next build.
- Each page links to its counterpart in the other language, loads no
  third-party resources, sets the theme from <head> before the stylesheet,
  and renders a CV link only when out_dir/cv.pdf exists.
"""

import json
import re
import shutil
import socket
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from build import ContentError, build_site

REPO = Path(__file__).resolve().parent.parent
REAL_CONTENT = REPO / "content" / "site.json"
STATIC_ASSETS = ["style.css", "site.js", "favicon.svg", "og.png", "fonts"]
GENERATED_PAGES = {
    "index.html",
    "404.html",
    "project.html",
    "projects/alpha.html",
    "projects/beta.html",
    "ko/index.html",
    "ko/projects/alpha.html",
    "ko/projects/beta.html",
}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise OSError("network access is blocked in tests")

    monkeypatch.setattr(socket.socket, "connect", refuse)


# ---------------------------------------------------------------------------
# Independent HTML reader used as the oracle. It knows nothing about build.py.
# ---------------------------------------------------------------------------

VOID_TAGS = {"meta", "link", "img", "br", "hr", "input", "source", "area", "base", "col", "wbr"}


class Element:
    def __init__(self, tag, attrs, order, in_head):
        self.tag = tag
        self.attrs = dict(attrs)
        self.order = order
        self.in_head = in_head
        self.parts = []

    @property
    def text(self):
        return "".join(self.parts)


class Page(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.elements = []
        self._stack = []
        self._in_head = False
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "head":
            self._in_head = True
        el = Element(tag, attrs, len(self.elements), self._in_head)
        self.elements.append(el)
        if tag not in VOID_TAGS:
            self._stack.append(el)

    def handle_startendtag(self, tag, attrs):
        self.elements.append(Element(tag, attrs, len(self.elements), self._in_head))

    def handle_endtag(self, tag):
        if tag == "head":
            self._in_head = False
        if any(el.tag == tag for el in self._stack):
            while self._stack:
                if self._stack.pop().tag == tag:
                    break

    def handle_data(self, data):
        for el in self._stack:
            el.parts.append(data)

    def find(self, tag=None, **attrs):
        out = []
        for el in self.elements:
            if tag is not None and el.tag != tag:
                continue
            if all(
                (value is True and key in el.attrs)
                or (key == "class_" and value in el.attrs.get("class", "").split())
                or (key != "class_" and el.attrs.get(key) == value)
                for key, value in attrs.items()
            ):
                out.append(el)
        return out


def read_page(path):
    return Page(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Content factory: the smallest content file the specification accepts.
# ---------------------------------------------------------------------------


def make_project(pid, title="Title", **overrides):
    project = {
        "id": pid,
        "categories": ["forensics"],
        "status": "public",
        "domain": "DOMAIN",
        "title": title,
        "summary": "Summary",
        "subtitle": "Subtitle",
        "tags": ["Python"],
        "meta": [{"label": "Role", "value": "Author"}],
        "sections": [{"heading": "Heading", "bullets": ["Bullet"]}],
        "links": [{"label": "repo", "url": "https://github.com/x/y"}],
    }
    project.update(overrides)
    return project


def make_content(projects=None, **overrides):
    content = {
        "site": {
            "url": "https://example.github.io",
            "name": {"en": "Name", "ko": "이름"},
            "handle": "example.github.io",
            "role": "Role",
            "description": "Description",
            "meta": [{"label": "LOC", "value": "Seoul"}],
            "github": "https://github.com/x",
            "linkedin": "https://www.linkedin.com/in/x/",
            "email": {"user": "a", "domain": "b.com"},
            "intro": None,
        },
        "filters": [{"key": "forensics", "label": {"en": "forensics", "ko": "포렌식"}}],
        "profile": [{"label": "Focus", "text": "DFIR"}],
        "projects": projects if projects is not None else [make_project("alpha"), make_project("beta", title="Beta")],
        "writing": [
            {"title": "Post", "desc": "D", "topic": "MEM", "postLang": "en", "url": "https://github.com/x/p.md"}
        ],
        "capabilities": [{"heading": "FS", "tags": ["NTFS"]}],
        "background": [{"date": "2026", "title": "BoB", "desc": "Track"}],
    }
    content.update(overrides)
    return content


def write_content(directory, content):
    path = Path(directory) / "site.json"
    path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    return path


def build_minimal(tmp_path, content=None, out_name="out"):
    out = tmp_path / out_name
    out.mkdir(exist_ok=True)
    build_site(write_content(tmp_path, content or make_content()), out)
    return out


def file_set(root):
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def card_links(page):
    return [(a.attrs["href"], a.text) for a in page.find("a", class_="title-link")]


@pytest.fixture
def real_site(tmp_path):
    out = tmp_path / "site"
    out.mkdir()
    for name in STATIC_ASSETS:
        src = REPO / name
        if src.is_dir():
            shutil.copytree(src, out / name)
        else:
            shutil.copy2(src, out / name)
    build_site(REAL_CONTENT, out)
    return out


# ---------------------------------------------------------------------------
# Output structure
# ---------------------------------------------------------------------------


def test_generates_exactly_the_expected_pages(tmp_path):
    out = build_minimal(tmp_path)
    assert file_set(out) == GENERATED_PAGES


def test_pages_have_correct_language_and_link_to_their_counterpart(tmp_path):
    out = build_minimal(tmp_path)
    langs = {}
    switches = {}
    for rel in sorted(GENERATED_PAGES - {"404.html", "project.html"}):
        page = read_page(out / rel)
        langs[rel] = page.find("html")[0].attrs.get("lang")
        (switch,) = page.find("a", **{"data-lang-switch": True})
        target = (out / rel).parent / switch.attrs["href"]
        switches[rel] = target.resolve().relative_to(out.resolve()).as_posix()
    assert langs == {
        "index.html": "en",
        "projects/alpha.html": "en",
        "projects/beta.html": "en",
        "ko/index.html": "ko",
        "ko/projects/alpha.html": "ko",
        "ko/projects/beta.html": "ko",
    }
    assert switches == {
        "index.html": "ko/index.html",
        "projects/alpha.html": "ko/projects/alpha.html",
        "projects/beta.html": "ko/projects/beta.html",
        "ko/index.html": "index.html",
        "ko/projects/alpha.html": "projects/alpha.html",
        "ko/projects/beta.html": "projects/beta.html",
    }


def test_cards_and_detail_pages_share_one_title_source(tmp_path):
    content = make_content(
        projects=[
            make_project("alpha", title={"en": "Alpha EN", "ko": "알파"}),
            make_project("beta", title="Beta"),
        ]
    )
    out = build_minimal(tmp_path, content)
    assert card_links(read_page(out / "index.html")) == [
        ("projects/alpha.html", "Alpha EN"),
        ("projects/beta.html", "Beta"),
    ]
    assert card_links(read_page(out / "ko/index.html")) == [
        ("projects/alpha.html", "알파"),
        ("projects/beta.html", "Beta"),
    ]
    assert read_page(out / "projects/alpha.html").find("h1")[0].text == "Alpha EN"
    assert read_page(out / "ko/projects/alpha.html").find("h1")[0].text == "알파"


def test_project_page_metadata_points_to_its_own_url(tmp_path):
    out = build_minimal(tmp_path)
    page = read_page(out / "projects/alpha.html")
    alternates = {el.attrs["hreflang"]: el.attrs["href"] for el in page.find("link", rel="alternate")}
    assert alternates == {
        "en": "https://example.github.io/projects/alpha.html",
        "ko": "https://example.github.io/ko/projects/alpha.html",
        "x-default": "https://example.github.io/projects/alpha.html",
    }
    assert [el.attrs["href"] for el in page.find("link", rel="canonical")] == [
        "https://example.github.io/projects/alpha.html"
    ]
    assert [el.attrs["content"] for el in page.find("meta", property="og:url")] == [
        "https://example.github.io/projects/alpha.html"
    ]
    assert page.find("title")[0].text == "Title — DeceptiveRat"


def test_writing_section_lists_every_post_in_order(tmp_path):
    writing = [
        {"title": "One", "desc": "d1", "topic": "T", "postLang": "en", "url": "https://github.com/x/1.md"},
        {"title": "Two", "desc": "d2", "topic": "T", "postLang": "ko", "url": "https://github.com/x/2.md"},
    ]
    out = build_minimal(tmp_path, make_content(writing=writing))
    hrefs = [a.attrs["href"] for a in read_page(out / "index.html").find("a", class_="writing-link")]
    assert hrefs == ["https://github.com/x/1.md", "https://github.com/x/2.md"]


@pytest.mark.parametrize(
    "intro, expected",
    [
        (None, {"index.html": [], "ko/index.html": []}),
        ({"en": "Hello.", "ko": "안녕하세요."}, {"index.html": ["Hello."], "ko/index.html": ["안녕하세요."]}),
    ],
)
def test_intro_renders_only_when_present(tmp_path, intro, expected):
    content = make_content()
    content["site"]["intro"] = intro
    out = build_minimal(tmp_path, content)
    found = {rel: [p.text for p in read_page(out / rel).find("p", class_="intro")] for rel in expected}
    assert found == expected


@pytest.mark.parametrize("cv_present, expected", [(False, (0, 0)), (True, (1, 1))])
def test_cv_link_appears_only_when_cv_pdf_exists(tmp_path, cv_present, expected):
    out = tmp_path / "out"
    out.mkdir()
    if cv_present:
        (out / "cv.pdf").write_bytes(b"%PDF-1.4\n")
    build_site(write_content(tmp_path, make_content()), out)
    counts = (
        len(read_page(out / "index.html").find("a", href="cv.pdf")),
        len(read_page(out / "ko/index.html").find("a", href="../cv.pdf")),
    )
    assert counts == expected


def test_removed_projects_lose_their_pages(tmp_path):
    out = build_minimal(tmp_path)
    build_minimal(tmp_path, make_content(projects=[make_project("alpha")]))
    assert file_set(out) == GENERATED_PAGES - {"projects/beta.html", "ko/projects/beta.html"}


def test_old_query_links_have_a_shim_with_a_plain_fallback_link(tmp_path):
    out = build_minimal(tmp_path)
    page = read_page(out / "project.html")
    assert [a.attrs["href"] for a in page.find("a")] == ["index.html#projects"]
    assert [s.attrs.get("src") for s in page.find("script")] == [None]


# ---------------------------------------------------------------------------
# Escaping, ordering, and properties
# ---------------------------------------------------------------------------

HOSTILE_BUT_VALID = ["<script>alert(1)</script>", '"quoted" & \'single\'', "a < b > c", "&amp; literal", "한국어 제목 — ok"]


@pytest.mark.parametrize("title", HOSTILE_BUT_VALID)
def test_titles_are_escaped_not_interpreted(tmp_path, title):
    out = build_minimal(tmp_path, make_content(projects=[make_project("alpha", title=title)]))
    page = read_page(out / "projects/alpha.html")
    assert [el.text for el in page.find("h1")] == [title]
    assert [el for el in page.elements if el.tag == "script" and "alert(1)" in el.text] == []


TEXT = st.text(alphabet=st.characters(blacklist_categories=("Cc", "Cs")), min_size=1, max_size=40).filter(
    lambda s: s.strip()
)


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(title=TEXT)
def test_title_round_trips_through_rendered_html(title):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        out = tmp / "out"
        out.mkdir()
        build_site(write_content(tmp, make_content(projects=[make_project("alpha", title=title)])), out)
        page = read_page(out / "projects/alpha.html")
        observed = (
            [el.text for el in page.find("h1")],
            page.find("title")[0].text,
            card_links(read_page(out / "index.html")),
        )
        assert observed == ([title], f"{title} — DeceptiveRat", [("projects/alpha.html", title)])


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(order=st.permutations(["alpha", "beta", "gamma", "delta"]))
def test_card_order_follows_content_order_and_page_set_is_invariant(order):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        out = tmp / "out"
        out.mkdir()
        projects = [make_project(pid, title=pid.upper()) for pid in order]
        build_site(write_content(tmp, make_content(projects=projects)), out)
        hrefs = [href for href, _ in card_links(read_page(out / "index.html"))]
        pages = {p for p in file_set(out) if "/" in p}
        assert (hrefs, pages) == (
            [f"projects/{pid}.html" for pid in order],
            {f"projects/{pid}.html" for pid in order} | {f"ko/projects/{pid}.html" for pid in order} | {"ko/index.html"},
        )


# ---------------------------------------------------------------------------
# Validation: adversarial corpus and anti-swallowing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value, expected_path",
    [
        ("", "projects[1].title"),
        ("   ", "projects[1].title"),
        ("\t\n", "projects[1].title"),
        ("\x00", "projects[1].title"),
        ("a\x00b", "projects[1].title"),
        ("bell\x07", "projects[1].title"),
        (5, "projects[1].title"),
        (None, "projects[1].title"),
        ([], "projects[1].title"),
        ({}, "projects[1].title.en"),
        ({"en": "x"}, "projects[1].title.ko"),
        ({"ko": "x"}, "projects[1].title.en"),
        ({"en": "x", "ko": ""}, "projects[1].title.ko"),
        ({"en": "x", "ko": "  "}, "projects[1].title.ko"),
        ({"en": "x", "ko": "\x00"}, "projects[1].title.ko"),
        ({"en": "x", "ko": "y", "de": "z"}, "projects[1].title.de"),
        ({"en": 1, "ko": "y"}, "projects[1].title.en"),
    ],
)
def test_bad_text_values_are_rejected_with_their_path(tmp_path, value, expected_path):
    content = make_content(projects=[make_project("alpha"), make_project("beta", title=value)])
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, content), tmp_path)
    assert info.value.path == expected_path


@pytest.mark.parametrize("bad_id", ["", " ", "Alpha", "../evil", "a b", "a/b", "-a", "a-", "a--b", "a\x00", "é", 7, None])
def test_bad_project_ids_are_rejected(tmp_path, bad_id):
    content = make_content(projects=[make_project(bad_id)])
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, content), tmp_path)
    assert info.value.path == "projects[0].id"


@pytest.mark.parametrize(
    "project, expected_path",
    [
        (make_project("beta", categories=["nonexistent"]), "projects[1].categories[0]"),
        (make_project("beta", status="secret"), "projects[1].status"),
        (make_project("beta", links=[{"label": "x", "url": "http://insecure.example"}]), "projects[1].links[0].url"),
        (make_project("beta", links=[{"label": "x", "url": "javascript:alert(1)"}]), "projects[1].links[0].url"),
        (make_project("beta", links=[{"label": "x", "url": ""}]), "projects[1].links[0].url"),
        (make_project("alpha"), "projects[1].id"),
        ({k: v for k, v in make_project("beta").items() if k != "subtitle"}, "projects[1].subtitle"),
    ],
)
def test_bad_project_fields_are_rejected_with_their_path(tmp_path, project, expected_path):
    content = make_content(projects=[make_project("alpha"), project])
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, content), tmp_path)
    assert info.value.path == expected_path


def test_one_malformed_project_fails_the_whole_build_and_writes_nothing(tmp_path):
    out = build_minimal(tmp_path)
    before = snapshot(out)
    content = make_content(
        projects=[make_project("alpha"), make_project("beta"), make_project("gamma", subtitle={"en": "only english"})]
    )
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, content), out)
    assert (info.value.path, snapshot(out)) == ("projects[2].subtitle.ko", before)


# ---------------------------------------------------------------------------
# The real site: links, third-party resources, theme, 404
# ---------------------------------------------------------------------------

EXTERNAL = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)


def internal_refs(page):
    refs = []
    for el in page.elements:
        for attr in ("href", "src"):
            value = el.attrs.get(attr)
            if value and not EXTERNAL.match(value) and not value.startswith("//"):
                refs.append(value)
    return refs


def html_pages(root):
    return sorted(p for p in root.rglob("*.html"))


def test_real_site_has_no_broken_internal_links(real_site):
    broken = []
    for page_path in html_pages(real_site):
        if page_path.name == "404.html":
            continue
        page = read_page(page_path)
        ids = {el.attrs["id"] for el in page.elements if "id" in el.attrs}
        for ref in internal_refs(page):
            parts = urlsplit(ref)
            if not parts.path:
                if parts.fragment and parts.fragment not in ids:
                    broken.append((page_path.relative_to(real_site).as_posix(), ref))
                continue
            target = (page_path.parent / unquote(parts.path)).resolve()
            if not target.is_file():
                broken.append((page_path.relative_to(real_site).as_posix(), ref))
            elif parts.fragment:
                target_ids = {el.attrs["id"] for el in read_page(target).elements if "id" in el.attrs}
                if parts.fragment not in target_ids:
                    broken.append((page_path.relative_to(real_site).as_posix(), ref))
    assert broken == []


def test_real_site_loads_no_third_party_resources(real_site):
    hosts = set()
    for page_path in html_pages(real_site):
        page = read_page(page_path)
        for el in page.elements:
            if el.tag == "link" or (el.tag in ("script", "img", "iframe", "source") and "src" in el.attrs):
                if el.tag == "link" and el.attrs.get("rel") in ("canonical", "alternate"):
                    continue
                url = el.attrs.get("href") or el.attrs.get("src") or ""
                if url.startswith("//") or EXTERNAL.match(url):
                    hosts.add(urlsplit(url if not url.startswith("//") else "https:" + url).hostname)
    css_urls = re.findall(r"url\(\s*['\"]?([^'\")]+)", (real_site / "style.css").read_text(encoding="utf-8"))
    css_hosts = {urlsplit(u).hostname for u in css_urls if EXTERNAL.match(u) or u.startswith("//")}
    css_imports = re.findall(r"@import", (real_site / "style.css").read_text(encoding="utf-8"))
    assert (hosts, css_hosts, css_imports) == (set(), set(), [])


def test_real_site_css_fonts_exist(real_site):
    css = (real_site / "style.css").read_text(encoding="utf-8")
    font_urls = re.findall(r"url\(\s*['\"]?([^'\")]+\.woff2)", css)
    missing = [u for u in font_urls if not (real_site / u).is_file()]
    assert (len(font_urls) >= 2, missing) == (True, [])


def test_theme_is_set_in_head_before_the_stylesheet_on_every_page(real_site):
    failures = []
    for page_path in html_pages(real_site):
        page = read_page(page_path)
        html_el = page.find("html")[0]
        inline_head_scripts = [el for el in page.find("script") if el.in_head and "src" not in el.attrs]
        stylesheets = [el for el in page.find("link", rel="stylesheet") if el.in_head]
        ok = (
            "data-theme" not in html_el.attrs
            and bool(inline_head_scripts)
            and bool(stylesheets)
            and inline_head_scripts[0].order < stylesheets[0].order
        )
        if not ok:
            failures.append(page_path.relative_to(real_site).as_posix())
    assert failures == []


def test_404_page_uses_root_relative_paths_and_links_both_homes(real_site):
    page = read_page(real_site / "404.html")
    refs = internal_refs(page)
    not_rooted = [r for r in refs if not r.startswith("/")]
    unresolved = [r for r in refs if r.startswith("/") and not (real_site / unquote(urlsplit(r).path.lstrip("/") or "index.html")).exists()]
    homes = sorted(a.attrs["href"] for a in page.find("a") if a.attrs.get("href") in ("/", "/ko/"))
    assert (not_rooted, unresolved, homes) == ([], [], ["/", "/ko/"])


def test_real_content_produces_both_pages_for_every_project(real_site):
    content = json.loads(REAL_CONTENT.read_text(encoding="utf-8"))
    ids = [p["id"] for p in content["projects"]]
    expected = {f"projects/{i}.html" for i in ids} | {f"ko/projects/{i}.html" for i in ids}
    actual = {p for p in file_set(real_site) if p.startswith(("projects/", "ko/projects/"))}
    assert actual == expected


# ---------------------------------------------------------------------------
# Published posts (writing entries with a "slug" and content/posts/<slug>/index.md)
#
# Specification:
# - A writing entry with "slug" gets writing/<slug>.html and ko/writing/<slug>.html
#   (UI in the page language, body in the post's own language). Only images the
#   post embeds are copied, to writing/<slug>/.
# - Obsidian embeds ![[name.png]] / ![[folder/name.png|300]] resolve by file name
#   inside the post folder; alt text is the file name without its extension.
# - [[note]] and [[note|label]] become plain text.
# - Raw HTML is escaped, except <sup>...</sup> outside code blocks.
# - Fenced blocks with no info string or a shell/output info string longer than 40
#   lines keep their first 25 and last 10 lines around a "[... N lines trimmed ...]"
#   marker. Code blocks in a programming language are never trimmed.
# - Missing posts, missing images, and non-embedded (external) images raise
#   ContentError at writing[i].slug.
# ---------------------------------------------------------------------------

PNG_A = b"\x89PNG\r\n\x1a\nfake-image-a"
PNG_B = b"\x89PNG\r\n\x1a\nfake-image-b"


def make_post_site(tmp_path, body, slug="post", images=None, extra_writing=None):
    posts = tmp_path / "posts" / slug
    posts.mkdir(parents=True, exist_ok=True)
    (posts / "index.md").write_text(body, encoding="utf-8")
    for name, data in (images or {}).items():
        (posts / name).write_bytes(data)
    writing = [
        {"title": {"en": "Post EN", "ko": "글 KO"}, "desc": "d", "topic": "T", "postLang": "en",
         "url": "https://github.com/x/post.md", "slug": slug}
    ] + (extra_writing or [])
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    build_site(write_content(tmp_path, make_content(writing=writing)), out)
    return out


def prose(page):
    (container,) = page.find("div", class_="prose")
    start = container.order
    depth_end = next(
        (el.order for el in page.elements[start + 1:] if el.tag == "nav" and "detail-pager" in el.attrs.get("class", "")),
        len(page.elements),
    )
    return container, [el for el in page.elements[start + 1:depth_end]]


def test_published_post_gets_both_pages_and_only_its_embedded_images(tmp_path):
    out = make_post_site(
        tmp_path, "Text\n\n![[a b.png]]\n", images={"a b.png": PNG_A, "unused.png": PNG_B}
    )
    assert file_set(out) == GENERATED_PAGES | {"writing/post.html", "ko/writing/post.html", "writing/post/a b.png"}


def test_writing_list_links_published_posts_locally_and_others_to_github(tmp_path):
    other = {"title": "Two", "desc": "d", "topic": "T", "postLang": "ko", "url": "https://github.com/x/2.md"}
    out = make_post_site(tmp_path, "Text\n", extra_writing=[other])
    hrefs = {
        rel: [a.attrs["href"] for a in read_page(out / rel).find("a", class_="writing-link")]
        for rel in ("index.html", "ko/index.html")
    }
    assert hrefs == {
        "index.html": ["writing/post.html", "https://github.com/x/2.md"],
        "ko/index.html": ["writing/post.html", "https://github.com/x/2.md"],
    }


def test_post_page_header_original_link_language_and_switch(tmp_path):
    out = make_post_site(tmp_path, "Text\n")
    observed = {}
    for rel, other in (("writing/post.html", "ko/writing/post.html"), ("ko/writing/post.html", "writing/post.html")):
        page = read_page(out / rel)
        (switch,) = page.find("a", **{"data-lang-switch": True})
        target = ((out / rel).parent / switch.attrs["href"]).resolve().relative_to(out.resolve()).as_posix()
        (container,) = page.find("div", class_="prose")
        observed[rel] = (
            page.find("html")[0].attrs["lang"],
            [el.text for el in page.find("h1")],
            [a.attrs["href"] for a in page.find("a", class_="original-link")],
            container.attrs.get("lang"),
            target == other,
        )
    assert observed == {
        "writing/post.html": ("en", ["Post EN"], ["https://github.com/x/post.md"], "en", True),
        "ko/writing/post.html": ("ko", ["글 KO"], ["https://github.com/x/post.md"], "en", True),
    }


def test_post_body_renders_headings_paragraphs_and_code(tmp_path):
    body = "## Scenario\n\nFirst paragraph.\n\n### Detail\n\n```python\nprint(1)\n```\n"
    out = make_post_site(tmp_path, body)
    _, elements = prose(read_page(out / "writing/post.html"))
    structure = [(el.tag, el.text) for el in elements if el.tag in ("h2", "h3", "p", "pre")]
    assert structure == [("h2", "Scenario"), ("p", "First paragraph."), ("h3", "Detail"), ("pre", "print(1)\n")]


@pytest.mark.parametrize("embed", ["![[a b.png]]", "![[Some Folder/a b.png]]", "![[a b.png|300]]"])
def test_image_embed_points_at_a_copy_of_the_original_bytes(tmp_path, embed):
    out = make_post_site(tmp_path, f"Intro\n\n{embed}\n", images={"a b.png": PNG_A})
    observed = []
    for rel in ("writing/post.html", "ko/writing/post.html"):
        _, elements = prose(read_page(out / rel))
        imgs = [el for el in elements if el.tag == "img"]
        observed.append(
            [(img.attrs["alt"], ((out / rel).parent / unquote(img.attrs["src"])).resolve().read_bytes()) for img in imgs]
        )
    assert observed == [[("a b", PNG_A)], [("a b", PNG_A)]]


def test_wikilinks_become_plain_text(tmp_path):
    out = make_post_site(tmp_path, "See [[Other note]] and [[Target|the label]].\n")
    _, elements = prose(read_page(out / "writing/post.html"))
    assert ([el.text for el in elements if el.tag == "p"], [el for el in elements if el.tag == "a"]) == (
        ["See Other note and the label."],
        [],
    )


def test_raw_html_is_escaped_but_sup_footnotes_render(tmp_path):
    body = "Claim<sup>[1]</sup> and <script>alert(1)</script> <b>bold</b>\n\n```sh\necho <sup>x</sup>\n```\n"
    out = make_post_site(tmp_path, body)
    _, elements = prose(read_page(out / "writing/post.html"))
    observed = (
        [el.text for el in elements if el.tag == "sup"],
        [el.tag for el in elements if el.tag in ("script", "b")],
        [el.text for el in elements if el.tag == "p"],
        [el.text for el in elements if el.tag == "pre"],
    )
    assert observed == (
        ["[1]"],
        [],
        ["Claim[1] and <script>alert(1)</script> <b>bold</b>"],
        ["echo <sup>x</sup>\n"],
    )


def expected_block(lines, info):
    """Brute-force oracle for the trimming rule."""
    trimmable = info in ("", "sh", "shell", "bash", "console", "text", "txt", "data", "hex", "output", "log", "plaintext")
    if not trimmable or len(lines) <= 40:
        return "\n".join(lines) + "\n"
    kept = lines[:25] + [f"[... {len(lines) - 35} lines trimmed ...]"] + lines[-10:]
    return "\n".join(kept) + "\n"


@pytest.mark.parametrize(
    "count, info",
    [(1, "sh"), (39, "sh"), (40, "sh"), (41, "sh"), (91, "sh"), (41, ""), (60, "text"), (91, "python"), (50, "C")],
)
def test_long_output_blocks_are_trimmed_and_code_is_not(tmp_path, count, info):
    lines = [f"line {i:03d}" for i in range(count)]
    body = "Intro\n\n```" + info + "\n" + "\n".join(lines) + "\n```\n"
    out = make_post_site(tmp_path, body)
    _, elements = prose(read_page(out / "writing/post.html"))
    assert [el.text for el in elements if el.tag == "pre"] == [expected_block(lines, info)]


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture])
@given(count=st.integers(min_value=1, max_value=200))
def test_trimming_keeps_ends_and_never_exceeds_36_lines(count):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        lines = [f"row {i}" for i in range(count)]
        out = make_post_site(tmp, "```sh\n" + "\n".join(lines) + "\n```\n")
        _, elements = prose(read_page(out / "writing/post.html"))
        (pre,) = [el.text for el in elements if el.tag == "pre"]
        shown = pre.rstrip("\n").split("\n")
        assert (shown[0], shown[-1], len(shown)) == (lines[0], lines[-1], min(count, 36) if count > 40 else count)


@pytest.mark.parametrize(
    "body, images, slug",
    [
        (None, {}, "post"),
        ("![[missing.png]]\n", {}, "post"),
        ("![[../../secret.png]]\n", {}, "post"),
        ("![remote](https://example.com/x.png)\n", {}, "post"),
        ("![local](x.png)\n", {"x.png": PNG_A}, "post"),
        ("Text\n", {}, "../escape"),
        ("Text\n", {}, "Bad Slug"),
    ],
)
def test_bad_posts_are_rejected_at_the_slug(tmp_path, body, images, slug):
    safe_dir = tmp_path / "posts" / "post"
    safe_dir.mkdir(parents=True)
    if body is not None:
        (safe_dir / "index.md").write_text(body, encoding="utf-8")
    for name, data in images.items():
        (safe_dir / name).write_bytes(data)
    (tmp_path / "secret.png").write_bytes(PNG_B)
    writing = [{"title": "P", "desc": "d", "topic": "T", "postLang": "en", "url": "https://github.com/x/p.md", "slug": slug}]
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, make_content(writing=writing)), out)
    assert (info.value.path, file_set(out)) == ("writing[0].slug", set())


def test_real_content_produces_both_pages_for_every_published_post(real_site):
    content = json.loads(REAL_CONTENT.read_text(encoding="utf-8"))
    slugs = [w["slug"] for w in content["writing"] if "slug" in w]
    actual = {p for p in file_set(real_site) if p.endswith(".html") and p.startswith(("writing/", "ko/writing/"))}
    assert (len(slugs) >= 1, actual) == (True, {f"writing/{s}.html" for s in slugs} | {f"ko/writing/{s}.html" for s in slugs})


# ---------------------------------------------------------------------------
# Project images
#
# Specification:
# - A project may have "image": {"src": "<file>.png|.svg", "alt": text, "caption": text?}.
#   The file lives in content/images/ (a bare file name, no folders) and is copied
#   to images/ in the output; the generator owns images/.
# - The project page shows it in a <figure> with the alt text and caption in the
#   page language, and width/height attributes equal to the image's real size.
# - Missing files, other formats, and folder paths fail at projects[i].image.src.
# ---------------------------------------------------------------------------

import struct


def png_bytes(width, height):
    """Smallest byte string that is a structurally valid PNG header (independent oracle)."""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + ihdr + b"\x00\x00\x00\x00"


def build_with_image(tmp_path, image, files=None, out_name="out"):
    images = tmp_path / "images"
    images.mkdir(exist_ok=True)
    for name, data in (files or {}).items():
        (images / name).write_bytes(data)
    projects = [make_project("alpha", image=image), make_project("beta")] if image is not None else None
    out = tmp_path / out_name
    out.mkdir(exist_ok=True)
    build_site(write_content(tmp_path, make_content(projects=projects)), out)
    return out


def figures(out, rel):
    page = read_page(out / rel)
    result = []
    for fig in page.find("figure", class_="project-figure"):
        imgs = [el for el in page.elements[fig.order + 1:] if el.tag == "img"][:1]
        caps = [el.text for el in page.find("figcaption") if el.order > fig.order][:1]
        img = imgs[0]
        target = ((out / rel).parent / unquote(img.attrs["src"])).resolve()
        result.append((img.attrs["alt"], img.attrs["width"], img.attrs["height"], caps, target.read_bytes()))
    return result


def test_project_image_renders_with_real_size_and_localized_text(tmp_path):
    data = png_bytes(1600, 900)
    image = {"src": "diagram.png", "alt": {"en": "Pipeline", "ko": "파이프라인"}, "caption": {"en": "How it fits", "ko": "구성"}}
    out = build_with_image(tmp_path, image, {"diagram.png": data, "unused.png": png_bytes(1, 1)})
    observed = (
        figures(out, "projects/alpha.html"),
        figures(out, "ko/projects/alpha.html"),
        figures(out, "projects/beta.html"),
        sorted(p for p in file_set(out) if p.startswith("images/")),
    )
    assert observed == (
        [("Pipeline", "1600", "900", ["How it fits"], data)],
        [("파이프라인", "1600", "900", ["구성"], data)],
        [],
        ["images/diagram.png"],
    )


def test_svg_project_image_uses_its_declared_size(tmp_path):
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360" viewBox="0 0 640 360"></svg>'
    out = build_with_image(tmp_path, {"src": "d.svg", "alt": "Diagram"}, {"d.svg": svg})
    assert figures(out, "projects/alpha.html") == [("Diagram", "640", "360", [], svg)]


def test_removing_an_image_removes_its_copy(tmp_path):
    out = build_with_image(tmp_path, {"src": "d.png", "alt": "A"}, {"d.png": png_bytes(2, 2)})
    build_site(write_content(tmp_path, make_content()), out)
    assert sorted(p for p in file_set(out) if p.startswith("images/")) == []


@pytest.mark.parametrize(
    "image, files, expected_path",
    [
        ({"src": "missing.png", "alt": "A"}, {}, "projects[0].image.src"),
        ({"src": "anim.gif", "alt": "A"}, {"anim.gif": b"GIF89a"}, "projects[0].image.src"),
        ({"src": "../secret.png", "alt": "A"}, {}, "projects[0].image.src"),
        ({"src": "sub/x.png", "alt": "A"}, {}, "projects[0].image.src"),
        ({"src": "fake.png", "alt": "A"}, {"fake.png": b"not a png at all"}, "projects[0].image.src"),
        ({"src": "d.png", "alt": {"en": "only english"}}, {"d.png": png_bytes(2, 2)}, "projects[0].image.alt.ko"),
        ({"src": "d.png"}, {"d.png": png_bytes(2, 2)}, "projects[0].image.alt"),
        ("d.png", {"d.png": png_bytes(2, 2)}, "projects[0].image"),
    ],
)
def test_bad_project_images_are_rejected(tmp_path, image, files, expected_path):
    (tmp_path / "secret.png").write_bytes(png_bytes(3, 3))
    with pytest.raises(ContentError) as info:
        build_with_image(tmp_path, image, files)
    assert (info.value.path, file_set(tmp_path / "out")) == (expected_path, set())


# ---------------------------------------------------------------------------
# Round 3: post links, image sizes, WebP, headings/TOC, highlighting,
# featured cards, sitemap.
#
# Specification:
# - A project link or cardLink may be {"label", "post": slug} instead of a URL;
#   it points at that published post's page in the current language. Unknown
#   or unpublished slugs fail at projects[i].links[j].post / cardLink.post.
# - Images embedded in posts get width/height (read from the file), plus
#   loading="lazy". Project and post images may be PNG, SVG or WebP.
# - Post headings get unique ids (lowercase, words joined by "-", Hangul kept,
#   duplicates numbered -2, -3). Posts with 4 or more h2/h3 headings get a table
#   of contents linking to them.
# - Code in a programming language is syntax-highlighted with Pygments (classes
#   prefixed "tok-"); shell/output blocks are not. The text is unchanged.
# - "featured": true moves a project into a featured row shown first, with its
#   image as a thumbnail. Only featured cards have thumbnails.
# - build_sitemap(content_file, out_dir) writes sitemap.xml (every page, with
#   language alternates, no 404/redirect) and robots.txt pointing at it.
# ---------------------------------------------------------------------------

import xml.etree.ElementTree as ET

from build import build_sitemap


def webp_bytes(kind, width, height):
    """Independent oracle: minimal WebP headers of the three container kinds."""
    if kind == "VP8X":
        payload = b"\x00\x00\x00\x00" + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    elif kind == "VP8L":
        bits = (width - 1) | ((height - 1) << 14)
        payload = b"\x2f" + bits.to_bytes(4, "little") + b"\x00"
    else:
        payload = b"\x00\x00\x00" + b"\x9d\x01\x2a" + width.to_bytes(2, "little") + height.to_bytes(2, "little")
    chunk = kind.encode().ljust(4, b" ") + len(payload).to_bytes(4, "little") + payload
    return b"RIFF" + (4 + len(chunk)).to_bytes(4, "little") + b"WEBP" + chunk


def post_content(tmp_path, body, images=None, slug="post", projects=None, extra=None):
    posts = tmp_path / "posts" / slug
    posts.mkdir(parents=True, exist_ok=True)
    (posts / "index.md").write_text(body, encoding="utf-8")
    for name, data in (images or {}).items():
        (posts / name).write_bytes(data)
    writing = [{"title": "Post", "desc": "d", "topic": "T", "postLang": "en",
                "url": "https://github.com/x/post.md", "slug": slug}]
    content = make_content(projects=projects, writing=writing, **(extra or {}))
    return write_content(tmp_path, content)


def test_project_links_can_point_at_published_posts(tmp_path):
    projects = [
        make_project("alpha", links=[{"label": "Read", "post": "post"}, {"label": "repo", "url": "https://github.com/x/y"}],
                     cardLink={"label": "write-up", "post": "post"}),
        make_project("beta"),
    ]
    out = tmp_path / "out"
    out.mkdir()
    build_site(post_content(tmp_path, "Text\n", projects=projects), out)
    observed = {}
    for rel in ("projects/alpha.html", "ko/projects/alpha.html", "index.html", "ko/index.html"):
        page = read_page(out / rel)
        hrefs = [a.attrs["href"] for a in page.find("a", class_="detail-link-btn")] + [
            a.attrs["href"] for a in page.find("a", class_="repo-link")
        ]
        observed[rel] = [((out / rel).parent / h).resolve().relative_to(out.resolve()).as_posix() if "://" not in h else h for h in hrefs]
    assert observed == {
        "projects/alpha.html": ["writing/post.html", "https://github.com/x/y"],
        "ko/projects/alpha.html": ["ko/writing/post.html", "https://github.com/x/y"],
        "index.html": ["writing/post.html"],
        "ko/index.html": ["ko/writing/post.html"],
    }


@pytest.mark.parametrize(
    "project, expected_path",
    [
        (make_project("alpha", links=[{"label": "x", "post": "nope"}]), "projects[0].links[0].post"),
        (make_project("alpha", cardLink={"label": "x", "post": "nope"}), "projects[0].cardLink.post"),
        (make_project("alpha", links=[{"label": "x", "post": "post", "url": "https://a.b/c"}]), "projects[0].links[0]"),
        (make_project("alpha", links=[{"label": "x"}]), "projects[0].links[0]"),
    ],
)
def test_bad_post_links_are_rejected(tmp_path, project, expected_path):
    with pytest.raises(ContentError) as info:
        build_site(post_content(tmp_path, "Text\n", projects=[project]), tmp_path)
    assert info.value.path == expected_path


def test_post_images_get_their_real_size_and_lazy_loading(tmp_path):
    images = {"shot.png": png_bytes(1200, 700), "wide.webp": webp_bytes("VP8L", 640, 480)}
    out = tmp_path / "out"
    out.mkdir()
    build_site(post_content(tmp_path, "![[shot.png]]\n\n![[wide.webp]]\n", images=images), out)
    _, elements = prose(read_page(out / "writing/post.html"))
    attrs = [(el.attrs["width"], el.attrs["height"], el.attrs["loading"]) for el in elements if el.tag == "img"]
    assert attrs == [("1200", "700", "lazy"), ("640", "480", "lazy")]


@pytest.mark.parametrize("kind, width, height", [("VP8X", 1600, 900), ("VP8L", 333, 222), ("VP8 ", 800, 600)])
def test_webp_project_images_report_their_size(tmp_path, kind, width, height):
    data = webp_bytes(kind.strip() if kind != "VP8 " else "VP8 ", width, height)
    out = build_with_image(tmp_path, {"src": "d.webp", "alt": "A"}, {"d.webp": data})
    assert figures(out, "projects/alpha.html") == [("A", str(width), str(height), [], data)]


def test_headings_get_unique_ids_and_a_table_of_contents(tmp_path):
    body = "## Scenario\n\ntext\n\n## Scenario\n\n### 1. Analysis!\n\n## 디지털 증거\n\n#### Deep\n"
    out = tmp_path / "out"
    out.mkdir()
    build_site(post_content(tmp_path, body), out)
    page = read_page(out / "writing/post.html")
    _, elements = prose(page)
    ids = [(el.tag, el.attrs.get("id")) for el in elements if el.tag in ("h2", "h3", "h4")]
    (toc,) = page.find("nav", class_="toc")
    toc_links = [(a.attrs["href"], a.text) for a in page.elements if a.tag == "a" and a.order > toc.order and a.attrs.get("class") == "toc-link"]
    assert (ids, toc_links) == (
        [("h2", "scenario"), ("h2", "scenario-2"), ("h3", "1-analysis"), ("h2", "디지털-증거"), ("h4", "deep")],
        [("#scenario", "Scenario"), ("#scenario-2", "Scenario"), ("#1-analysis", "1. Analysis!"), ("#디지털-증거", "디지털 증거")],
    )


def test_short_posts_have_no_table_of_contents(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    build_site(post_content(tmp_path, "## One\n\n## Two\n\n### Three\n"), out)
    assert read_page(out / "writing/post.html").find("nav", class_="toc") == []


def test_code_is_highlighted_but_output_is_not_and_text_is_unchanged(tmp_path):
    body = "```python\ndef f():\n    return '<script>'\n```\n\n```sh\n$ ls -la\n```\n"
    out = tmp_path / "out"
    out.mkdir()
    build_site(post_content(tmp_path, body), out)
    page = read_page(out / "writing/post.html")
    _, elements = prose(page)
    pres = [el for el in elements if el.tag == "pre"]
    keyword_spans = [
        [s.text for s in elements if s.tag == "span" and "tok-k" in s.attrs.get("class", "").split() and pre.order < s.order]
        for pre in pres
    ]
    observed = (
        [pre.text for pre in pres],
        keyword_spans[0][:2],
        [s for s in elements if s.tag == "span" and s.order > pres[1].order],
        [el for el in page.elements if el.tag == "script" and "<script>" in el.text],
    )
    assert observed == (["def f():\n    return '<script>'\n", "$ ls -la\n"], ["def", "return"], [], [])


def test_featured_projects_come_first_with_thumbnails(tmp_path):
    images = tmp_path / "images"
    images.mkdir()
    (images / "a.png").write_bytes(png_bytes(800, 400))
    (images / "c.png").write_bytes(png_bytes(800, 400))
    projects = [
        make_project("alpha", title="A", image={"src": "a.png", "alt": "A"}),
        make_project("beta", title="B"),
        make_project("gamma", title="C", featured=True, image={"src": "c.png", "alt": "C"}),
        make_project("delta", title="D", featured=True),
    ]
    out = tmp_path / "out"
    out.mkdir()
    build_site(write_content(tmp_path, make_content(projects=projects)), out)
    page = read_page(out / "index.html")
    cards = page.find("article", class_="project-card")
    summary = []
    for card in cards:
        nxt = [c.order for c in cards if c.order > card.order]
        end = nxt[0] if nxt else len(page.elements)
        inner = page.elements[card.order + 1:end]
        title = [a.text for a in inner if a.tag == "a" and a.attrs.get("class") == "title-link"][0]
        thumbs = [((out / unquote(i.attrs["src"])).read_bytes(), i.attrs["alt"]) for i in inner if i.tag == "img"]
        summary.append((title, "featured" in card.attrs["class"].split(), thumbs))
    assert summary == [
        ("C", True, [(png_bytes(800, 400), "")]),
        ("D", True, []),
        ("A", False, []),
        ("B", False, []),
    ]


@pytest.mark.parametrize("value", ["yes", 1, None, [], {}])
def test_featured_must_be_a_boolean(tmp_path, value):
    content = make_content(projects=[make_project("alpha", featured=value)])
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, content), tmp_path)
    assert info.value.path == "projects[0].featured"


SITEMAP_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9", "x": "http://www.w3.org/1999/xhtml"}


def test_sitemap_lists_every_page_with_alternates_and_robots_points_to_it(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    cfile = post_content(tmp_path, "Text\n")
    build_sitemap(cfile, out)
    root = ET.fromstring((out / "sitemap.xml").read_bytes())
    entries = {}
    for url in root.findall("sm:url", SITEMAP_NS):
        loc = url.find("sm:loc", SITEMAP_NS).text
        entries[loc] = {link.get("hreflang"): link.get("href") for link in url.findall("x:link", SITEMAP_NS)}
    base = "https://example.github.io"
    pairs = [("/", "/ko/"), ("/projects/alpha.html", "/ko/projects/alpha.html"),
             ("/projects/beta.html", "/ko/projects/beta.html"), ("/writing/post.html", "/ko/writing/post.html")]
    expected = {}
    for en, ko in pairs:
        alt = {"en": base + en, "ko": base + ko, "x-default": base + en}
        expected[base + en] = alt
        expected[base + ko] = alt
    assert (entries, (out / "robots.txt").read_text(encoding="utf-8"), sorted(file_set(out))) == (
        expected,
        "User-agent: *\nAllow: /\n\nSitemap: https://example.github.io/sitemap.xml\n",
        ["robots.txt", "sitemap.xml"],
    )


def test_sitemap_is_not_written_for_invalid_content(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    content = make_content(projects=[make_project("Bad Id")])
    with pytest.raises(ContentError):
        build_sitemap(write_content(tmp_path, content), out)
    assert file_set(out) == set()


# ---------------------------------------------------------------------------
# Cache busting
#
# Specification: GitHub Pages lets browsers cache files for 10 minutes, so new
# HTML could be shown with an old stylesheet. Every page links style.css and
# site.js with "?v=" plus the first 10 hex digits of the file's SHA-256, taken
# from the output folder. If the file is missing, the link has no version.
# ---------------------------------------------------------------------------

import hashlib


def asset_links(out):
    found = {}
    for page_path in sorted(out.rglob("*.html")):
        page = read_page(page_path)
        rel = page_path.relative_to(out).as_posix()
        css = [el.attrs["href"] for el in page.find("link", rel="stylesheet")]
        js = [el.attrs["src"] for el in page.find("script") if "src" in el.attrs]
        found[rel] = (css, js)
    return found


def test_asset_links_carry_a_content_version(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "style.css").write_text("body { color: red; }\n", encoding="utf-8")
    (out / "site.js").write_text("console.log(1);\n", encoding="utf-8")
    build_site(write_content(tmp_path, make_content()), out)
    css_v = hashlib.sha256((out / "style.css").read_bytes()).hexdigest()[:10]
    js_v = hashlib.sha256((out / "site.js").read_bytes()).hexdigest()[:10]
    links = asset_links(out)
    assert {
        "index.html": links["index.html"],
        "ko/projects/alpha.html": links["ko/projects/alpha.html"],
        "404.html": links["404.html"],
        "project.html": links["project.html"],
    } == {
        "index.html": ([f"style.css?v={css_v}"], [f"site.js?v={js_v}"]),
        "ko/projects/alpha.html": ([f"../../style.css?v={css_v}"], [f"../../site.js?v={js_v}"]),
        "404.html": ([f"/style.css?v={css_v}"], [f"/site.js?v={js_v}"]),
        "project.html": ([f"style.css?v={css_v}"], []),
    }


def test_changing_the_stylesheet_changes_its_version(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "style.css").write_text("a {}\n", encoding="utf-8")
    build_site(write_content(tmp_path, make_content()), out)
    first = asset_links(out)["index.html"][0]
    (out / "style.css").write_text("a { color: blue; }\n", encoding="utf-8")
    build_site(write_content(tmp_path, make_content()), out)
    second = asset_links(out)["index.html"][0]
    expected = hashlib.sha256(b"a { color: blue; }\n").hexdigest()[:10]
    assert (first != second, second) == (True, [f"style.css?v={expected}"])


def test_missing_assets_are_linked_without_a_version(tmp_path):
    out = build_minimal(tmp_path)
    assert asset_links(out)["index.html"] == (["style.css"], ["site.js"])


# ---------------------------------------------------------------------------
# Hero and card thumbnails
#
# Specification:
# - site.tagline (optional text) is the heading (h2) of the profile section on
#   both home pages, in the page language. Without it, the heading stays the
#   default section title ("Technical Scope" / "기술 범위").
# - site.highlights (optional; when present, a non-empty list of
#   {"value": text, "label": text}) is shown inside the profile section in
#   content order, each item with its value and its label in the page language.
#   Without it, no highlight list is rendered.
# - Bad taglines and highlights fail at site.tagline / site.highlights[i].<key>,
#   and nothing is written.
# - A project image may name a "thumb" file in content/images/. A featured card
#   shows the thumb, with the thumb's own width and height, instead of the full
#   image; the project page always shows the full image. The thumb is copied to
#   images/ only when a featured card shows it. Bad thumb names fail at
#   projects[i].image.thumb.
# ---------------------------------------------------------------------------

MISSING = object()


def has_class(el, name):
    return name in el.attrs.get("class", "").split()


def section_elements(page, section_id):
    """Elements inside <section id=section_id>, up to the next section or the footer."""
    (start,) = page.find("section", id=section_id)
    ends = [el.order for el in page.elements if el.order > start.order and el.tag in ("section", "footer")]
    return page.elements[start.order + 1 : ends[0] if ends else len(page.elements)]


def highlight_items(page):
    """For each highlight item in page order: (value texts, label texts)."""
    items = [el for el in page.elements if el.tag == "li" and has_class(el, "highlight")]
    pairs = []
    for i, item in enumerate(items):
        end = items[i + 1].order if i + 1 < len(items) else len(page.elements)
        inner = page.elements[item.order + 1 : end]
        pairs.append(
            (
                [el.text for el in inner if has_class(el, "highlight-value")],
                [el.text for el in inner if has_class(el, "highlight-label")],
            )
        )
    return pairs


def card_images(out, rel):
    """(card title, image bytes, width, height, alt) for every image inside a project card."""
    page = read_page(out / rel)
    found = []
    for card in page.find("article", class_="project-card"):
        ends = [
            el.order
            for el in page.elements
            if el.order > card.order and (el.tag == "section" or (el.tag == "article" and has_class(el, "project-card")))
        ]
        inner = page.elements[card.order + 1 : ends[0] if ends else len(page.elements)]
        title = [a.text for a in inner if a.tag == "a" and has_class(a, "title-link")][0]
        for img in (el for el in inner if el.tag == "img"):
            data = ((out / rel).parent / unquote(img.attrs["src"])).resolve().read_bytes()
            found.append((title, data, img.attrs["width"], img.attrs["height"], img.attrs["alt"]))
    return found


@pytest.mark.parametrize(
    "tagline, expected",
    [
        (MISSING, {"index.html": ["Technical Scope"], "ko/index.html": ["기술 범위"]}),
        (None, {"index.html": ["Technical Scope"], "ko/index.html": ["기술 범위"]}),
        (
            {"en": "From raw bytes up.", "ko": "원본 바이트부터."},
            {"index.html": ["From raw bytes up."], "ko/index.html": ["원본 바이트부터."]},
        ),
        ("<b>Same</b> & both", {"index.html": ["<b>Same</b> & both"], "ko/index.html": ["<b>Same</b> & both"]}),
    ],
)
def test_tagline_becomes_the_profile_heading(tmp_path, tagline, expected):
    content = make_content()
    if tagline is not MISSING:
        content["site"]["tagline"] = tagline
    out = build_minimal(tmp_path, content)
    found = {
        rel: [el.text for el in section_elements(read_page(out / rel), "profile") if el.tag == "h2"] for rel in expected
    }
    assert found == expected


def test_highlights_render_in_order_inside_the_profile_section(tmp_path):
    content = make_content()
    content["site"]["highlights"] = [
        {"value": "1st", "label": {"en": "CTF win", "ko": "CTF 우승"}},
        {"value": {"en": "4", "ko": "4종"}, "label": "file systems"},
        {"value": "2,300+", "label": {"en": "tests", "ko": "테스트"}},
    ]
    out = build_minimal(tmp_path, content)
    observed = {}
    for rel in ("index.html", "ko/index.html"):
        page = read_page(out / rel)
        in_profile = [el for el in section_elements(page, "profile") if el.tag == "li" and has_class(el, "highlight")]
        observed[rel] = (highlight_items(page), len(in_profile))
    assert observed == {
        "index.html": ([(["1st"], ["CTF win"]), (["4"], ["file systems"]), (["2,300+"], ["tests"])], 3),
        "ko/index.html": ([(["1st"], ["CTF 우승"]), (["4종"], ["file systems"]), (["2,300+"], ["테스트"])], 3),
    }


@pytest.mark.parametrize("highlights", [MISSING, None])
def test_no_highlight_list_without_highlights(tmp_path, highlights):
    content = make_content()
    if highlights is not MISSING:
        content["site"]["highlights"] = highlights
    out = build_minimal(tmp_path, content)
    observed = {}
    for rel in ("index.html", "ko/index.html"):
        page = read_page(out / rel)
        observed[rel] = (highlight_items(page), page.find("ul", class_="highlights"))
    assert observed == {"index.html": ([], []), "ko/index.html": ([], [])}


@pytest.mark.parametrize(
    "field, value, expected_path",
    [
        ("tagline", "", "site.tagline"),
        ("tagline", " \t", "site.tagline"),
        ("tagline", "a\x00b", "site.tagline"),
        ("tagline", 7, "site.tagline"),
        ("tagline", [], "site.tagline"),
        ("tagline", {"en": "x"}, "site.tagline.ko"),
        ("tagline", {"en": "x", "ko": "\x07"}, "site.tagline.ko"),
        ("highlights", [], "site.highlights"),
        ("highlights", "1st", "site.highlights"),
        ("highlights", {"value": "1st", "label": "CTF"}, "site.highlights"),
        ("highlights", ["1st"], "site.highlights[0]"),
        ("highlights", [{"value": "1st"}], "site.highlights[0].label"),
        ("highlights", [{"label": "CTF"}], "site.highlights[0].value"),
        ("highlights", [{"value": "", "label": "CTF"}], "site.highlights[0].value"),
        ("highlights", [{"value": "\x00", "label": "CTF"}], "site.highlights[0].value"),
        ("highlights", [{"value": "1st", "label": {"en": "CTF"}}], "site.highlights[0].label.ko"),
        ("highlights", [{"value": "1st", "label": {"en": "CTF", "ko": "  "}}], "site.highlights[0].label.ko"),
    ],
)
def test_bad_taglines_and_highlights_are_rejected_with_their_path(tmp_path, field, value, expected_path):
    content = make_content()
    content["site"][field] = value
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, content), out)
    assert (info.value.path, file_set(out)) == (expected_path, set())


def test_one_malformed_highlight_fails_the_build_and_leaves_the_site_untouched(tmp_path):
    out = build_minimal(tmp_path)
    before = snapshot(out)
    content = make_content()
    content["site"]["highlights"] = [
        {"value": "1st", "label": "CTF"},
        {"value": "4", "label": "file systems"},
        {"value": "2,300+", "label": {"en": "tests"}},
    ]
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, content), out)
    assert (info.value.path, snapshot(out)) == ("site.highlights[2].label.ko", before)


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(tagline=TEXT, value=TEXT, label=TEXT)
def test_tagline_and_highlight_text_round_trip(tagline, value, label):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        out = tmp / "out"
        out.mkdir()
        content = make_content()
        content["site"]["tagline"] = tagline
        content["site"]["highlights"] = [{"value": value, "label": label}]
        build_site(write_content(tmp, content), out)
        page = read_page(out / "index.html")
        heading = [el.text for el in section_elements(page, "profile") if el.tag == "h2"]
        assert (heading, highlight_items(page)) == ([tagline], [([value], [label])])


def test_featured_card_shows_the_thumbnail_and_the_project_page_keeps_the_full_image(tmp_path):
    full, thumb = png_bytes(1600, 750), png_bytes(800, 400)
    other, other_thumb = png_bytes(640, 360), png_bytes(320, 160)
    images = tmp_path / "images"
    images.mkdir()
    files = {
        "full.png": full,
        "full-thumb.png": thumb,
        "other.png": other,
        "other-thumb.png": other_thumb,
        "unused.png": png_bytes(1, 1),
    }
    for name, data in files.items():
        (images / name).write_bytes(data)
    projects = [
        make_project("alpha", title="A", featured=True, image={"src": "full.png", "thumb": "full-thumb.png", "alt": "A"}),
        make_project("beta", title="B", image={"src": "other.png", "thumb": "other-thumb.png", "alt": "B"}),
    ]
    out = tmp_path / "out"
    out.mkdir()
    build_site(write_content(tmp_path, make_content(projects=projects)), out)
    observed = (
        card_images(out, "index.html"),
        card_images(out, "ko/index.html"),
        figures(out, "projects/alpha.html"),
        figures(out, "ko/projects/beta.html"),
        sorted(p for p in file_set(out) if p.startswith("images/")),
    )
    assert observed == (
        [("A", thumb, "800", "400", "")],
        [("A", thumb, "800", "400", "")],
        [("A", "1600", "750", [], full)],
        [("B", "640", "360", [], other)],
        ["images/full-thumb.png", "images/full.png", "images/other.png"],
    )


@pytest.mark.parametrize(
    "thumb, files",
    [
        ("missing.png", {}),
        ("anim.gif", {"anim.gif": b"GIF89a"}),
        ("../secret.png", {}),
        ("sub/x.png", {}),
        ("fake.png", {"fake.png": b"not a png at all"}),
        ("fake.webp", {"fake.webp": b"RIFF\x00\x00\x00\x00WEBPjunk"}),
        ("", {}),
        ("   ", {}),
        (5, {}),
        (["d.png"], {}),
    ],
)
def test_bad_thumbnails_are_rejected(tmp_path, thumb, files):
    (tmp_path / "secret.png").write_bytes(png_bytes(3, 3))
    image = {"src": "d.png", "alt": "A", "thumb": thumb}
    with pytest.raises(ContentError) as info:
        build_with_image(tmp_path, image, {"d.png": png_bytes(2, 2), **files})
    assert (info.value.path, file_set(tmp_path / "out")) == ("projects[0].image.thumb", set())


# ---------------------------------------------------------------------------
# About page, project metrics, per-project link previews
#
# Specification:
# - "about" (optional) builds about.html and ko/about.html: an h1 title, an
#   optional lede, and sections in content order. Each section has a heading, a
#   layout ("cards" by default, or "timeline") and items with a title, a text
#   and an optional label. Both home pages link to the about page in their own
#   language. Without "about" there is no about page and no link to one. Bad
#   about content fails at about.<path>, and nothing is written. The sitemap
#   lists both about pages when they exist.
# - projects[i].metrics (optional; when present, a non-empty list of
#   {"value", "label"}) is shown on that project's pages as tiles in content
#   order. Home pages do not show metric tiles.
# - projects[i].ogImage (optional) names a PNG in content/images/. That
#   project's pages use it as og:image (an absolute URL) with its real width and
#   height, and the file is copied to images/. Every other page keeps og.png at
#   1200x630. Non-PNG, missing or unsafe names fail at projects[i].ogImage.
# ---------------------------------------------------------------------------

import copy


def target_of(out, rel, href):
    """The output file an href on page `rel` points to, relative to out ('' when outside it)."""
    target = ((out / rel).parent / unquote(urlsplit(href).path)).resolve()
    try:
        return target.relative_to(out.resolve()).as_posix()
    except ValueError:
        return ""


def tile_items(page, item_class, value_class, label_class):
    """For each tile in page order: (value texts, label texts)."""
    items = [el for el in page.elements if has_class(el, item_class)]
    pairs = []
    for i, item in enumerate(items):
        end = items[i + 1].order if i + 1 < len(items) else len(page.elements)
        inner = page.elements[item.order + 1 : end]
        pairs.append(([el.text for el in inner if has_class(el, value_class)], [el.text for el in inner if has_class(el, label_class)]))
    return pairs


def about_sections(page):
    """[(heading texts, layout, [(label texts, title texts, text texts)])] for each about section."""
    sections = [el for el in page.elements if el.tag == "section" and has_class(el, "about-section")]
    found = []
    for i, sec in enumerate(sections):
        end = sections[i + 1].order if i + 1 < len(sections) else len(page.elements)
        inner = page.elements[sec.order + 1 : end]
        items = [el for el in inner if has_class(el, "about-item")]
        rows = []
        for j, item in enumerate(items):
            item_end = items[j + 1].order if j + 1 < len(items) else end
            item_inner = page.elements[item.order + 1 : item_end]
            rows.append(
                (
                    [el.text for el in item_inner if has_class(el, "about-label")],
                    [el.text for el in item_inner if has_class(el, "about-title")],
                    [el.text for el in item_inner if has_class(el, "about-text")],
                )
            )
        layout = [name for name in ("cards", "timeline") if has_class(sec, f"about-{name}")]
        found.append(([el.text for el in inner if el.tag == "h2"], layout, rows))
    return found


ABOUT = {
    "title": {"en": "About", "ko": "소개"},
    "lede": {"en": "Lede.", "ko": "도입."},
    "sections": [
        {
            "heading": {"en": "Path", "ko": "경로"},
            "layout": "timeline",
            "items": [
                {"label": "2024", "title": {"en": "Start", "ko": "시작"}, "text": {"en": "First.", "ko": "처음."}},
                {"label": {"en": "Now", "ko": "현재"}, "title": "Agents", "text": "Second."},
            ],
        },
        {"heading": "Principles", "items": [{"title": {"en": "Bytes", "ko": "바이트"}, "text": {"en": "Verify.", "ko": "검증."}}]},
    ],
}


def about_variant(change):
    about = copy.deepcopy(ABOUT)
    change(about)
    return about


@pytest.mark.parametrize(
    "about, expected",
    [
        (MISSING, (set(), {"index.html": [], "ko/index.html": []})),
        (None, (set(), {"index.html": [], "ko/index.html": []})),
        (ABOUT, ({"about.html", "ko/about.html"}, {"index.html": ["about.html"], "ko/index.html": ["ko/about.html"]})),
    ],
)
def test_about_page_exists_only_with_about_content_and_home_links_to_it(tmp_path, about, expected):
    content = make_content()
    if about is not MISSING:
        content["about"] = about
    out = build_minimal(tmp_path, content)
    files = {p for p in file_set(out) if p.endswith("about.html")}
    links = {}
    for rel in ("index.html", "ko/index.html"):
        targets = {target_of(out, rel, a.attrs["href"]) for a in read_page(out / rel).find("a") if "href" in a.attrs}
        links[rel] = sorted(t for t in targets if t.endswith("about.html"))
    assert (files, links) == expected


def test_about_page_title_lede_and_language_switch(tmp_path):
    content = make_content()
    content["about"] = ABOUT
    out = build_minimal(tmp_path, content)
    observed = {}
    for rel in ("about.html", "ko/about.html"):
        page = read_page(out / rel)
        (switch,) = page.find("a", **{"data-lang-switch": True})
        observed[rel] = (
            page.find("html")[0].attrs["lang"],
            [el.text for el in page.find("h1")],
            [el.text for el in page.find("p", class_="detail-subtitle")],
            target_of(out, rel, switch.attrs["href"]),
            page.find("title")[0].text,
        )
    assert observed == {
        "about.html": ("en", ["About"], ["Lede."], "ko/about.html", "About — DeceptiveRat"),
        "ko/about.html": ("ko", ["소개"], ["도입."], "about.html", "소개 — DeceptiveRat"),
    }


def test_about_sections_and_items_render_in_content_order(tmp_path):
    content = make_content()
    content["about"] = ABOUT
    out = build_minimal(tmp_path, content)
    observed = {rel: about_sections(read_page(out / rel)) for rel in ("about.html", "ko/about.html")}
    assert observed == {
        "about.html": [
            (["Path"], ["timeline"], [(["2024"], ["Start"], ["First."]), (["Now"], ["Agents"], ["Second."])]),
            (["Principles"], ["cards"], [([], ["Bytes"], ["Verify."])]),
        ],
        "ko/about.html": [
            (["경로"], ["timeline"], [(["2024"], ["시작"], ["처음."]), (["현재"], ["Agents"], ["Second."])]),
            (["Principles"], ["cards"], [([], ["바이트"], ["검증."])]),
        ],
    }


@pytest.mark.parametrize(
    "about, expected_path",
    [
        ("About", "about"),
        ([], "about"),
        ({}, "about.title"),
        (about_variant(lambda a: a.update(title={"en": "About"})), "about.title.ko"),
        (about_variant(lambda a: a.update(lede=" ")), "about.lede"),
        (about_variant(lambda a: a.pop("sections")), "about.sections"),
        (about_variant(lambda a: a.update(sections=[])), "about.sections"),
        (about_variant(lambda a: a["sections"].append("x")), "about.sections[2]"),
        (about_variant(lambda a: a["sections"][0].pop("heading")), "about.sections[0].heading"),
        (about_variant(lambda a: a["sections"][0].update(layout="grid")), "about.sections[0].layout"),
        (about_variant(lambda a: a["sections"][1].update(items=[])), "about.sections[1].items"),
        (about_variant(lambda a: a["sections"][0]["items"][1].pop("text")), "about.sections[0].items[1].text"),
        (about_variant(lambda a: a["sections"][0]["items"][0].update(label="")), "about.sections[0].items[0].label"),
        (about_variant(lambda a: a["sections"][1]["items"][0].update(title={"en": "x", "ko": "\x00"})), "about.sections[1].items[0].title.ko"),
    ],
)
def test_bad_about_content_is_rejected_with_its_path(tmp_path, about, expected_path):
    content = make_content()
    content["about"] = about
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, content), out)
    assert (info.value.path, file_set(out)) == (expected_path, set())


def test_one_malformed_about_item_fails_the_build_and_leaves_the_site_untouched(tmp_path):
    out = build_minimal(tmp_path)
    before = snapshot(out)
    content = make_content()
    content["about"] = about_variant(lambda a: a["sections"][1]["items"].append({"title": "Ok", "text": {"en": "only en"}}))
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, content), out)
    assert (info.value.path, snapshot(out)) == ("about.sections[1].items[1].text.ko", before)


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(title=TEXT, item_title=TEXT, text=TEXT)
def test_about_text_round_trips(title, item_title, text):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        out = tmp / "out"
        out.mkdir()
        content = make_content()
        content["about"] = {"title": title, "sections": [{"heading": "H", "items": [{"title": item_title, "text": text}]}]}
        build_site(write_content(tmp, content), out)
        page = read_page(out / "about.html")
        assert ([el.text for el in page.find("h1")], about_sections(page)) == (
            [title],
            [(["H"], ["cards"], [([], [item_title], [text])])],
        )


def test_sitemap_lists_the_about_page_when_present(tmp_path):
    content = make_content()
    content["about"] = ABOUT
    out = tmp_path / "out"
    out.mkdir()
    build_sitemap(write_content(tmp_path, content), out)
    root = ET.fromstring((out / "sitemap.xml").read_bytes())
    entries = {}
    for url in root.findall("sm:url", SITEMAP_NS):
        loc = url.find("sm:loc", SITEMAP_NS).text
        if "about" in loc:
            entries[loc] = {link.get("hreflang"): link.get("href") for link in url.findall("x:link", SITEMAP_NS)}
    alternates = {
        "en": "https://example.github.io/about.html",
        "ko": "https://example.github.io/ko/about.html",
        "x-default": "https://example.github.io/about.html",
    }
    assert entries == {"https://example.github.io/about.html": alternates, "https://example.github.io/ko/about.html": alternates}


def test_project_metrics_render_on_project_pages_in_order(tmp_path):
    metrics = [
        {"value": "1,273", "label": {"en": "tests", "ko": "테스트"}},
        {"value": {"en": "4 days", "ko": "4일"}, "label": "build time"},
    ]
    out = build_minimal(tmp_path, make_content(projects=[make_project("alpha", metrics=metrics), make_project("beta")]))
    observed = {
        rel: tile_items(read_page(out / rel), "metric", "metric-value", "metric-label")
        for rel in ("projects/alpha.html", "ko/projects/alpha.html", "projects/beta.html", "index.html", "ko/index.html")
    }
    assert observed == {
        "projects/alpha.html": [(["1,273"], ["tests"]), (["4 days"], ["build time"])],
        "ko/projects/alpha.html": [(["1,273"], ["테스트"]), (["4일"], ["build time"])],
        "projects/beta.html": [],
        "index.html": [],
        "ko/index.html": [],
    }


@pytest.mark.parametrize(
    "metrics, expected_path",
    [
        ([], "projects[0].metrics"),
        ("1,273 tests", "projects[0].metrics"),
        (["1,273"], "projects[0].metrics[0]"),
        ([{"value": "1"}], "projects[0].metrics[0].label"),
        ([{"label": "tests"}], "projects[0].metrics[0].value"),
        ([{"value": " ", "label": "tests"}], "projects[0].metrics[0].value"),
        ([{"value": "1", "label": {"en": "tests"}}], "projects[0].metrics[0].label.ko"),
    ],
)
def test_bad_metrics_are_rejected_with_their_path(tmp_path, metrics, expected_path):
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, make_content(projects=[make_project("alpha", metrics=metrics)])), out)
    assert (info.value.path, file_set(out)) == (expected_path, set())


def og_image_meta(page):
    return {el.attrs["property"]: el.attrs["content"] for el in page.find("meta") if el.attrs.get("property", "").startswith("og:image")}


def test_project_link_preview_uses_its_own_png(tmp_path):
    images = tmp_path / "images"
    images.mkdir()
    preview = png_bytes(900, 470)
    (images / "alpha-og.png").write_bytes(preview)
    (images / "unused.png").write_bytes(png_bytes(1, 1))
    out = build_minimal(tmp_path, make_content(projects=[make_project("alpha", ogImage="alpha-og.png"), make_project("beta")]))
    own = {"og:image": "https://example.github.io/images/alpha-og.png", "og:image:width": "900", "og:image:height": "470"}
    default = {"og:image": "https://example.github.io/og.png", "og:image:width": "1200", "og:image:height": "630"}
    observed = (
        {rel: og_image_meta(read_page(out / rel)) for rel in ("projects/alpha.html", "ko/projects/alpha.html", "projects/beta.html", "index.html", "ko/index.html")},
        sorted(p for p in file_set(out) if p.startswith("images/")),
        (out / "images" / "alpha-og.png").read_bytes(),
    )
    assert observed == (
        {"projects/alpha.html": own, "ko/projects/alpha.html": own, "projects/beta.html": default, "index.html": default, "ko/index.html": default},
        ["images/alpha-og.png"],
        preview,
    )


@pytest.mark.parametrize(
    "name, files",
    [
        ("og.webp", {"og.webp": webp_bytes("VP8L", 10, 10)}),
        ("og.svg", {"og.svg": b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>'}),
        ("missing.png", {}),
        ("../secret.png", {}),
        ("sub/og.png", {}),
        ("fake.png", {"fake.png": b"not a png at all"}),
        ("", {}),
        (7, {}),
    ],
)
def test_bad_link_preview_images_are_rejected(tmp_path, name, files):
    (tmp_path / "secret.png").write_bytes(png_bytes(3, 3))
    images = tmp_path / "images"
    images.mkdir()
    for file_name, data in files.items():
        (images / file_name).write_bytes(data)
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, make_content(projects=[make_project("alpha", ogImage=name)])), out)
    assert (info.value.path, file_set(out)) == ("projects[0].ogImage", set())


def test_removing_about_content_removes_its_pages(tmp_path):
    content = make_content()
    content["about"] = ABOUT
    out = build_minimal(tmp_path, content)
    built = {p for p in file_set(out) if p.endswith("about.html")}
    build_minimal(tmp_path, make_content())
    assert (built, {p for p in file_set(out) if p.endswith("about.html")}) == ({"about.html", "ko/about.html"}, set())


@pytest.mark.parametrize("text", HOSTILE_BUT_VALID)
def test_about_metrics_and_highlights_escape_their_text(tmp_path, text):
    content = make_content(projects=[make_project("alpha", metrics=[{"value": text, "label": text}]), make_project("beta")])
    content["site"]["highlights"] = [{"value": text, "label": text}]
    item = {"label": text, "title": text, "text": text}
    content["about"] = {
        "title": text,
        "lede": text,
        "sections": [{"heading": text, "layout": "timeline", "items": [item]}, {"heading": text, "items": [item]}],
    }
    out = build_minimal(tmp_path, content)
    about, home, project = (read_page(out / rel) for rel in ("about.html", "index.html", "projects/alpha.html"))
    observed = (
        [el.text for el in about.find("h1")],
        [el.text for el in about.find("p", class_="detail-subtitle")],
        about_sections(about),
        highlight_items(home),
        tile_items(project, "metric", "metric-value", "metric-label"),
        [el.tag for page in (about, home, project) for el in page.elements if el.tag == "script" and "alert(1)" in el.text],
    )
    assert observed == (
        [text],
        [text],
        [([text], ["timeline"], [([text], [text], [text])]), ([text], ["cards"], [([text], [text], [text])])],
        [([text], [text])],
        [([text], [text])],
        [],
    )


# ---------------------------------------------------------------------------
# Résumé page
#
# Specification:
# - "resume" (optional) is {"summary": text, "achievements": non-empty list of
#   text}. It builds resume.html and ko/resume.html, a printable page with the
#   site name as h1, then: the summary, the achievements in order, experience
#   and education (every background entry: date and title), selected projects
#   (every project title, linking to its page in the same language), skills
#   (every capability heading) and additional information (every profile row
#   label). Both home pages link to it. The email address is assembled by
#   script from data attributes and never appears whole in the HTML.
# - Without "resume" there is no résumé page and no link to one; removing it
#   removes the pages. Bad résumé content fails at resume.<path>, and nothing
#   is written. The sitemap lists both résumé pages when they exist.
# ---------------------------------------------------------------------------

RESUME = {
    "summary": {"en": "Summary.", "ko": "요약."},
    "achievements": [{"en": "First win.", "ko": "첫 성과."}, "Second win."],
}


def resume_structure(out, rel):
    page = read_page(out / rel)

    def texts(cls, tag=None):
        return [el.text for el in page.elements if has_class(el, cls) and (tag is None or el.tag == tag)]

    entries = [el for el in page.elements if has_class(el, "resume-entry")]
    experience = []
    for i, entry in enumerate(entries):
        end = entries[i + 1].order if i + 1 < len(entries) else len(page.elements)
        inner = page.elements[entry.order + 1 : end]
        experience.append(
            (
                [el.text for el in inner if has_class(el, "resume-date")],
                [el.text for el in inner if has_class(el, "resume-entry-title")],
            )
        )
    projects = [(a.text, target_of(out, rel, a.attrs["href"])) for a in page.elements if a.tag == "a" and has_class(a, "resume-project")]
    return {
        "h1": [el.text for el in page.find("h1")],
        "summary": texts("resume-summary"),
        "achievements": texts("resume-achievement"),
        "experience": experience,
        "projects": projects,
        "skills": texts("resume-skill-heading"),
        "extra": texts("resume-extra-label"),
    }


@pytest.mark.parametrize(
    "resume, expected",
    [
        (MISSING, (set(), {"index.html": [], "ko/index.html": []})),
        (None, (set(), {"index.html": [], "ko/index.html": []})),
        (RESUME, ({"resume.html", "ko/resume.html"}, {"index.html": ["resume.html"], "ko/index.html": ["ko/resume.html"]})),
    ],
)
def test_resume_page_exists_only_with_resume_content_and_home_links_to_it(tmp_path, resume, expected):
    content = make_content()
    if resume is not MISSING:
        content["resume"] = resume
    out = build_minimal(tmp_path, content)
    files = {p for p in file_set(out) if p.endswith("resume.html")}
    links = {}
    for rel in ("index.html", "ko/index.html"):
        targets = {target_of(out, rel, a.attrs["href"]) for a in read_page(out / rel).find("a") if "href" in a.attrs}
        links[rel] = sorted(t for t in targets if t.endswith("resume.html"))
    assert (files, links) == expected


def test_resume_collects_summary_achievements_and_site_content(tmp_path):
    content = make_content(
        projects=[make_project("alpha", title={"en": "Alpha", "ko": "알파"}), make_project("beta", title="Beta")],
        background=[
            {"date": "2026", "title": {"en": "BoB", "ko": "비오비"}, "desc": "Track"},
            {"date": {"en": "2021 – Present", "ko": "2021 – 현재"}, "title": "University"},
        ],
        capabilities=[{"heading": {"en": "Disk", "ko": "디스크"}, "tags": ["NTFS"]}, {"heading": "Memory", "tags": ["Volatility"]}],
        profile=[{"label": {"en": "Focus", "ko": "분야"}, "text": "DFIR"}, {"label": "Languages", "text": "KR"}],
    )
    content["resume"] = RESUME
    out = build_minimal(tmp_path, content)
    observed = {rel: resume_structure(out, rel) for rel in ("resume.html", "ko/resume.html")}
    assert observed == {
        "resume.html": {
            "h1": ["Name"],
            "summary": ["Summary."],
            "achievements": ["First win.", "Second win."],
            "experience": [(["2026"], ["BoB"]), (["2021 – Present"], ["University"])],
            "projects": [("Alpha", "projects/alpha.html"), ("Beta", "projects/beta.html")],
            "skills": ["Disk", "Memory"],
            "extra": ["Focus", "Languages"],
        },
        "ko/resume.html": {
            "h1": ["이름"],
            "summary": ["요약."],
            "achievements": ["첫 성과.", "Second win."],
            "experience": [(["2026"], ["비오비"]), (["2021 – 현재"], ["University"])],
            "projects": [("알파", "ko/projects/alpha.html"), ("Beta", "ko/projects/beta.html")],
            "skills": ["디스크", "Memory"],
            "extra": ["분야", "Languages"],
        },
    }


def test_resume_title_language_switch_and_hidden_email(tmp_path):
    content = make_content()
    content["resume"] = RESUME
    out = build_minimal(tmp_path, content)
    observed = {}
    for rel in ("resume.html", "ko/resume.html"):
        source = (out / rel).read_text(encoding="utf-8")
        page = read_page(out / rel)
        (switch,) = page.find("a", **{"data-lang-switch": True})
        observed[rel] = (
            page.find("html")[0].attrs["lang"],
            page.find("title")[0].text,
            target_of(out, rel, switch.attrs["href"]),
            "a@b.com" in source,
            [(el.attrs["data-u"], el.attrs["data-d"]) for el in page.elements if "data-email" in el.attrs],
        )
    assert observed == {
        "resume.html": ("en", "Name — Résumé", "ko/resume.html", False, [("a", "b.com")]),
        "ko/resume.html": ("ko", "이름 — 이력서", "resume.html", False, [("a", "b.com")]),
    }


@pytest.mark.parametrize(
    "resume, expected_path",
    [
        ("Résumé", "resume"),
        ([], "resume"),
        ({}, "resume.summary"),
        ({"summary": " ", "achievements": ["x"]}, "resume.summary"),
        ({"summary": {"en": "S"}, "achievements": ["x"]}, "resume.summary.ko"),
        ({"summary": "S"}, "resume.achievements"),
        ({"summary": "S", "achievements": []}, "resume.achievements"),
        ({"summary": "S", "achievements": "x"}, "resume.achievements"),
        ({"summary": "S", "achievements": [""]}, "resume.achievements[0]"),
        ({"summary": "S", "achievements": ["ok", {"en": "x"}]}, "resume.achievements[1].ko"),
        ({"summary": "S", "achievements": ["ok", "a\x00b"]}, "resume.achievements[1]"),
    ],
)
def test_bad_resume_content_is_rejected_with_its_path(tmp_path, resume, expected_path):
    content = make_content()
    content["resume"] = resume
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, content), out)
    assert (info.value.path, file_set(out)) == (expected_path, set())


def test_one_malformed_achievement_fails_the_build_and_leaves_the_site_untouched(tmp_path):
    out = build_minimal(tmp_path)
    before = snapshot(out)
    content = make_content()
    content["resume"] = {"summary": "S", "achievements": ["one", "two", {"en": "three"}]}
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, content), out)
    assert (info.value.path, snapshot(out)) == ("resume.achievements[2].ko", before)


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(summary=TEXT, achievement=TEXT)
def test_resume_text_round_trips(summary, achievement):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        out = tmp / "out"
        out.mkdir()
        content = make_content()
        content["resume"] = {"summary": summary, "achievements": [achievement]}
        build_site(write_content(tmp, content), out)
        structure = resume_structure(out, "resume.html")
        assert (structure["summary"], structure["achievements"]) == ([summary], [achievement])


@pytest.mark.parametrize("text", HOSTILE_BUT_VALID)
def test_resume_escapes_its_text(tmp_path, text):
    content = make_content()
    content["resume"] = {"summary": text, "achievements": [text]}
    out = build_minimal(tmp_path, content)
    structure = resume_structure(out, "resume.html")
    scripts = [el for el in read_page(out / "resume.html").elements if el.tag == "script" and "alert(1)" in el.text]
    assert (structure["summary"], structure["achievements"], scripts) == ([text], [text], [])


def test_sitemap_lists_the_resume_when_present(tmp_path):
    content = make_content()
    content["resume"] = RESUME
    out = tmp_path / "out"
    out.mkdir()
    build_sitemap(write_content(tmp_path, content), out)
    root = ET.fromstring((out / "sitemap.xml").read_bytes())
    entries = {}
    for url in root.findall("sm:url", SITEMAP_NS):
        loc = url.find("sm:loc", SITEMAP_NS).text
        if "resume" in loc:
            entries[loc] = {link.get("hreflang"): link.get("href") for link in url.findall("x:link", SITEMAP_NS)}
    alternates = {
        "en": "https://example.github.io/resume.html",
        "ko": "https://example.github.io/ko/resume.html",
        "x-default": "https://example.github.io/resume.html",
    }
    assert entries == {"https://example.github.io/resume.html": alternates, "https://example.github.io/ko/resume.html": alternates}


def test_removing_resume_content_removes_its_pages(tmp_path):
    content = make_content()
    content["resume"] = RESUME
    out = build_minimal(tmp_path, content)
    built = {p for p in file_set(out) if p.endswith("resume.html")}
    build_minimal(tmp_path, make_content())
    assert (built, {p for p in file_set(out) if p.endswith("resume.html")}) == ({"resume.html", "ko/resume.html"}, set())


# ---------------------------------------------------------------------------
# Writing index, dates, reading time, Atom feed
#
# Specification:
# - writing[i].date (optional) is a real calendar date written YYYY-MM-DD. It is
#   shown as YYYY.MM.DD in a <time datetime="YYYY-MM-DD"> on writing lists and
#   on the post page. Anything else fails at writing[i].date, and nothing is
#   written.
# - A published post shows its reading time on its post page and in writing
#   lists: the words outside fenced code blocks divided by 200, rounded up, and
#   at least 1 ("N min read" / "읽는 데 N분"; data-minutes holds N).
# - site.writingOnHome (optional, an integer of at least 1): when there are more
#   writing entries than that, the home pages list only the first N and link to
#   writing.html (ko/writing.html), which lists every entry with a
#   topic filter, and the post pages' "All writing" button goes there.
#   Otherwise there is no index page and that button goes to the home page's
#   #writing. Bad values fail at site.writingOnHome. The sitemap lists the index
#   pages when they exist.
# - When at least one entry has a date, build_site writes feed.xml (Atom): the
#   dated entries newest first (ties keep content order), each with the English
#   title, an absolute link (the post page for published posts, otherwise the
#   entry's URL) used as its id, the date as updated, and the English
#   description as summary. Every page links the feed from <head>. Without dates
#   there is no feed.xml and no feed link. Characters XML cannot carry (U+FFFE,
#   U+FFFF) are dropped from the feed.
# ---------------------------------------------------------------------------

ATOM_NS = {"a": "http://www.w3.org/2005/Atom"}
XML_TEXT = TEXT.filter(lambda s: "￾" not in s and "￿" not in s)


def writing_entry(title, slug=None, date=None, topic="MEM"):
    entry = {"title": title, "desc": f"{title} desc", "topic": topic, "postLang": "en", "url": f"https://github.com/x/{title}.md"}
    if slug:
        entry["slug"] = slug
    if date:
        entry["date"] = date
    return entry


def make_post_dir(root, slug, body):
    folder = root / "posts" / slug
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "index.md").write_text(body, encoding="utf-8")


def minutes_for(words):
    """Independent oracle for the reading-time rule."""
    return max(1, -(-words // 200))


def writing_rows(out, rel):
    """For each writing item on a page: (link target, [(datetime, text)], [data-minutes])."""
    page = read_page(out / rel)
    items = [el for el in page.elements if el.tag == "li" and has_class(el, "writing-item")]
    rows = []
    for item in items:
        stops = [
            el.order
            for el in page.elements
            if el.order > item.order
            and (el.tag in ("section", "footer", "nav") or has_class(el, "writing-item") or has_class(el, "all-writing-link"))
        ]
        inner = page.elements[item.order + 1 : stops[0] if stops else len(page.elements)]
        href = [a for a in inner if a.tag == "a" and has_class(a, "writing-link")][0].attrs["href"]
        rows.append(
            (
                href if "://" in href else target_of(out, rel, href),
                [(el.attrs.get("datetime"), el.text) for el in inner if el.tag == "time"],
                [el.attrs["data-minutes"] for el in inner if "data-minutes" in el.attrs],
            )
        )
    return rows


def read_feed(out):
    root = ET.fromstring((out / "feed.xml").read_bytes())

    def links(el):
        return {link.get("rel"): link.get("href") for link in el.findall("a:link", ATOM_NS)}

    meta = (
        root.find("a:title", ATOM_NS).text,
        root.find("a:id", ATOM_NS).text,
        links(root),
        root.find("a:updated", ATOM_NS).text,
        root.find("a:author/a:name", ATOM_NS).text,
    )
    entries = [
        (
            e.find("a:title", ATOM_NS).text,
            links(e),
            e.find("a:id", ATOM_NS).text,
            e.find("a:updated", ATOM_NS).text,
            e.find("a:summary", ATOM_NS).text,
        )
        for e in root.findall("a:entry", ATOM_NS)
    ]
    return meta, entries


def test_dates_render_on_writing_lists_and_post_pages(tmp_path):
    make_post_dir(tmp_path, "one", "word " * 10)
    writing = [writing_entry("One", slug="one", date="2026-04-24"), writing_entry("Two", date="2026-05-05"), writing_entry("Three")]
    out = build_minimal(tmp_path, make_content(writing=writing))
    post_times = {
        rel: [(el.attrs.get("datetime"), el.text) for el in read_page(out / rel).elements if el.tag == "time"]
        for rel in ("writing/one.html", "ko/writing/one.html")
    }
    rows = [
        ("https://github.com/x/Two.md", [("2026-05-05", "2026.05.05")], []),
        ("https://github.com/x/Three.md", [], []),
    ]
    assert (writing_rows(out, "index.html"), writing_rows(out, "ko/index.html"), post_times) == (
        [("writing/one.html", [("2026-04-24", "2026.04.24")], ["1"])] + rows,
        [("ko/writing/one.html", [("2026-04-24", "2026.04.24")], ["1"])] + rows,
        {"writing/one.html": [("2026-04-24", "2026.04.24")], "ko/writing/one.html": [("2026-04-24", "2026.04.24")]},
    )


@pytest.mark.parametrize(
    "date",
    ["2026-02-30", "2026-13-01", "2026/04/24", "20260424", "2026-4-24", "2026-04-24T00:00", "", " ", 20260424, ["2026-04-24"]],
)
def test_bad_dates_are_rejected_and_nothing_is_written(tmp_path, date):
    writing = [writing_entry("One", date="2026-01-01"), writing_entry("Two"), dict(writing_entry("Three"), date=date)]
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, make_content(writing=writing)), out)
    assert (info.value.path, file_set(out)) == ("writing[2].date", set())


@pytest.mark.parametrize("words", [1, 199, 200, 201, 650])
def test_reading_time_counts_words_outside_code_blocks(tmp_path, words):
    body = " ".join(["word"] * words) + "\n\n```python\n" + "x = 1 " * 1000 + "\n```\n"
    make_post_dir(tmp_path, "one", body)
    out = build_minimal(tmp_path, make_content(writing=[writing_entry("One", slug="one")]))

    def read_times(rel):
        return [(el.attrs["data-minutes"], el.text) for el in read_page(out / rel).elements if "data-minutes" in el.attrs]

    m = str(minutes_for(words))
    assert {rel: read_times(rel) for rel in ("writing/one.html", "ko/writing/one.html", "index.html", "ko/index.html")} == {
        "writing/one.html": [(m, f"{m} min read")],
        "ko/writing/one.html": [(m, f"읽는 데 {m}분")],
        "index.html": [(m, f"{m} min read")],
        "ko/index.html": [(m, f"읽는 데 {m}분")],
    }


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(words=st.integers(min_value=1, max_value=1500), code_words=st.integers(min_value=0, max_value=800))
def test_reading_time_ignores_code_and_rounds_up(words, code_words):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        make_post_dir(tmp, "one", " ".join(["w"] * words) + "\n\n```sh\n" + " ".join(["c"] * code_words) + "\n```\n")
        out = tmp / "out"
        out.mkdir()
        build_site(write_content(tmp, make_content(writing=[writing_entry("One", slug="one")])), out)
        page = read_page(out / "writing/one.html")
        assert [el.attrs["data-minutes"] for el in page.elements if "data-minutes" in el.attrs] == [str(minutes_for(words))]


def all_writing_targets(out, rel, css):
    page = read_page(out / rel)
    found = []
    for a in page.elements:
        if a.tag == "a" and has_class(a, css):
            fragment = urlsplit(a.attrs["href"]).fragment
            found.append((target_of(out, rel, a.attrs["href"]) + (f"#{fragment}" if fragment else ""), a.text))
    return found


def test_home_shows_the_first_entries_and_the_index_lists_all(tmp_path):
    make_post_dir(tmp_path, "one", "text")
    content = make_content(writing=[writing_entry("One", slug="one", date="2026-04-24"), writing_entry("Two"), writing_entry("Three")])
    content["site"]["writingOnHome"] = 2
    out = build_minimal(tmp_path, content)
    observed = (
        [row[0] for row in writing_rows(out, "index.html")],
        all_writing_targets(out, "index.html", "all-writing-link"),
        all_writing_targets(out, "ko/index.html", "all-writing-link"),
        [row[0] for row in writing_rows(out, "writing.html")],
        [row[0] for row in writing_rows(out, "ko/writing.html")],
        [t for t, _ in all_writing_targets(out, "writing/one.html", "all-writing-btn")],
        [t for t, _ in all_writing_targets(out, "ko/writing/one.html", "all-writing-btn")],
        [el.text for el in read_page(out / "writing.html").find("h1")],
    )
    assert observed == (
        ["writing/one.html", "https://github.com/x/Two.md"],
        [("writing.html", "All write-ups (3) →")],
        [("ko/writing.html", "전체 글 보기 (3) →")],
        ["writing/one.html", "https://github.com/x/Two.md", "https://github.com/x/Three.md"],
        ["ko/writing/one.html", "https://github.com/x/Two.md", "https://github.com/x/Three.md"],
        ["writing.html"],
        ["ko/writing.html"],
        ["Technical Write-ups"],
    )


@pytest.mark.parametrize("limit", [MISSING, None, 3, 5])
def test_no_writing_index_when_home_shows_every_entry(tmp_path, limit):
    make_post_dir(tmp_path, "one", "text")
    content = make_content(writing=[writing_entry("One", slug="one"), writing_entry("Two"), writing_entry("Three")])
    if limit is not MISSING:
        content["site"]["writingOnHome"] = limit
    out = build_minimal(tmp_path, content)
    observed = (
        {p for p in file_set(out) if p.endswith("writing.html")},
        len(writing_rows(out, "index.html")),
        all_writing_targets(out, "index.html", "all-writing-link"),
        [t for t, _ in all_writing_targets(out, "writing/one.html", "all-writing-btn")],
    )
    assert observed == (set(), 3, [], ["index.html#writing"])


@pytest.mark.parametrize("value", [0, -1, "2", True, 1.5, [2]])
def test_bad_writing_on_home_values_are_rejected(tmp_path, value):
    content = make_content()
    content["site"]["writingOnHome"] = value
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, content), out)
    assert (info.value.path, file_set(out)) == ("site.writingOnHome", set())


def test_writing_index_has_a_topic_filter(tmp_path):
    writing = [
        writing_entry("One", topic="MEMORY FORENSICS"),
        writing_entry("Two", topic={"en": "File systems", "ko": "파일 시스템"}),
        writing_entry("Three", topic="MEMORY FORENSICS"),
    ]
    content = make_content(writing=writing)
    content["site"]["writingOnHome"] = 1
    out = build_minimal(tmp_path, content)

    def filters(rel):
        page = read_page(out / rel)
        buttons = [(b.attrs["data-filter"], b.text) for b in page.elements if b.tag == "button" and has_class(b, "filter-btn")]
        items = [el.attrs.get("data-categories") for el in page.elements if el.tag == "li" and has_class(el, "writing-item")]
        return buttons, items

    categories = ["memory-forensics", "file-systems", "memory-forensics"]
    assert {rel: filters(rel) for rel in ("writing.html", "ko/writing.html")} == {
        "writing.html": ([("all", "all"), ("memory-forensics", "MEMORY FORENSICS"), ("file-systems", "File systems")], categories),
        "ko/writing.html": ([("all", "전체"), ("memory-forensics", "MEMORY FORENSICS"), ("file-systems", "파일 시스템")], categories),
    }


def test_feed_lists_dated_entries_newest_first(tmp_path):
    make_post_dir(tmp_path, "one", "text")
    writing = [
        writing_entry("One", slug="one", date="2026-04-24"),
        writing_entry("Two", date="2026-05-05"),
        writing_entry("Undated"),
        writing_entry("Three", date="2026-04-24"),
    ]
    out = build_minimal(tmp_path, make_content(writing=writing))
    base = "https://example.github.io"
    heads = {
        rel: [
            (link.attrs.get("type"), target_of(out, rel, link.attrs["href"]))
            for link in read_page(out / rel).find("link", rel="alternate")
            if link.attrs.get("type") == "application/atom+xml"
        ]
        for rel in ("index.html", "ko/index.html", "writing/one.html", "ko/projects/alpha.html")
    }
    assert (read_feed(out), heads) == (
        (
            ("DeceptiveRat — Technical Write-ups", base + "/", {"self": base + "/feed.xml", "alternate": base + "/"}, "2026-05-05T00:00:00Z", "Name"),
            [
                ("Two", {"alternate": "https://github.com/x/Two.md"}, "https://github.com/x/Two.md", "2026-05-05T00:00:00Z", "Two desc"),
                ("One", {"alternate": base + "/writing/one.html"}, base + "/writing/one.html", "2026-04-24T00:00:00Z", "One desc"),
                ("Three", {"alternate": "https://github.com/x/Three.md"}, "https://github.com/x/Three.md", "2026-04-24T00:00:00Z", "Three desc"),
            ],
        ),
        {rel: [("application/atom+xml", "feed.xml")] for rel in ("index.html", "ko/index.html", "writing/one.html", "ko/projects/alpha.html")},
    )


def test_no_feed_without_dates_and_removing_dates_removes_it(tmp_path):
    out = build_minimal(tmp_path, make_content(writing=[writing_entry("One", date="2026-04-24")]))
    had_feed = (out / "feed.xml").is_file()
    build_minimal(tmp_path, make_content(writing=[writing_entry("One")]))
    feed_links = [link for link in read_page(out / "index.html").find("link") if link.attrs.get("type") == "application/atom+xml"]
    assert (had_feed, (out / "feed.xml").exists(), feed_links) == (True, False, [])


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(title=XML_TEXT, desc=XML_TEXT)
def test_feed_text_round_trips(title, desc):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        out = tmp / "out"
        out.mkdir()
        writing = [{"title": title, "desc": desc, "topic": "T", "postLang": "en", "url": "https://github.com/x/p.md", "date": "2026-01-02"}]
        build_site(write_content(tmp, make_content(writing=writing)), out)
        assert [(e[0], e[4]) for e in read_feed(out)[1]] == [(title, desc)]


@pytest.mark.parametrize("text", HOSTILE_BUT_VALID)
def test_feed_escapes_its_text(tmp_path, text):
    writing = [{"title": text, "desc": text, "topic": "T", "postLang": "en", "url": "https://github.com/x/p.md", "date": "2026-01-02"}]
    out = build_minimal(tmp_path, make_content(writing=writing))
    assert [(e[0], e[4]) for e in read_feed(out)[1]] == [(text, text)]


def test_feed_drops_characters_xml_cannot_carry(tmp_path):
    writing = [{"title": "A￿B", "desc": "C￾D", "topic": "T", "postLang": "en", "url": "https://github.com/x/p.md", "date": "2026-01-02"}]
    out = build_minimal(tmp_path, make_content(writing=writing))
    assert [(e[0], e[4]) for e in read_feed(out)[1]] == [("AB", "CD")]


def test_sitemap_lists_the_writing_index_when_present(tmp_path):
    content = make_content(writing=[writing_entry("One"), writing_entry("Two")])
    content["site"]["writingOnHome"] = 1
    out = tmp_path / "out"
    out.mkdir()
    build_sitemap(write_content(tmp_path, content), out)
    root = ET.fromstring((out / "sitemap.xml").read_bytes())
    entries = {}
    for url in root.findall("sm:url", SITEMAP_NS):
        loc = url.find("sm:loc", SITEMAP_NS).text
        if loc.endswith("writing.html"):
            entries[loc] = {link.get("hreflang"): link.get("href") for link in url.findall("x:link", SITEMAP_NS)}
    alternates = {
        "en": "https://example.github.io/writing.html",
        "ko": "https://example.github.io/ko/writing.html",
        "x-default": "https://example.github.io/writing.html",
    }
    assert entries == {"https://example.github.io/writing.html": alternates, "https://example.github.io/ko/writing.html": alternates}


def test_removing_the_writing_limit_removes_the_index_pages(tmp_path):
    content = make_content(writing=[writing_entry("One"), writing_entry("Two")])
    content["site"]["writingOnHome"] = 1
    out = build_minimal(tmp_path, content)
    built = {p for p in file_set(out) if p.endswith("writing.html")}
    build_minimal(tmp_path, make_content(writing=[writing_entry("One"), writing_entry("Two")]))
    assert (built, {p for p in file_set(out) if p.endswith("writing.html")}) == ({"writing.html", "ko/writing.html"}, set())


# ---------------------------------------------------------------------------
# "My part / Team's part" boxes
#
# Specification:
# - projects[i].contribution (optional) is {"mine": non-empty list of text,
#   "team": optional non-empty list of text}. The project page shows a "My part"
#   column (and a "Team's part" column when "team" is given) listing the items
#   in content order, in the page language. Home pages do not show it. Bad
#   content fails at projects[i].contribution.<path>, and nothing is written.
# ---------------------------------------------------------------------------


def contribution_columns(page):
    """[(side, heading texts, item texts)] for each contribution column in page order."""
    cols = [el for el in page.elements if has_class(el, "contribution-col")]
    found = []
    for i, col in enumerate(cols):
        stops = [el.order for el in page.elements if el.order > col.order and (has_class(el, "contribution-col") or el.tag == "section")]
        inner = page.elements[col.order + 1 : stops[0] if stops else len(page.elements)]
        side = [name for name in ("mine", "team") if has_class(col, name)]
        found.append(
            (
                side,
                [el.text for el in inner if has_class(el, "contribution-heading")],
                [el.text for el in inner if has_class(el, "contribution-item")],
            )
        )
    return found


def test_contribution_box_lists_my_part_and_the_teams_part(tmp_path):
    contribution = {"mine": [{"en": "Parser", "ko": "파서"}, "Graph core"], "team": [{"en": "Web UI", "ko": "웹 UI"}]}
    out = build_minimal(tmp_path, make_content(projects=[make_project("alpha", contribution=contribution), make_project("beta")]))
    observed = {
        rel: contribution_columns(read_page(out / rel))
        for rel in ("projects/alpha.html", "ko/projects/alpha.html", "projects/beta.html", "index.html")
    }
    assert observed == {
        "projects/alpha.html": [(["mine"], ["My part"], ["Parser", "Graph core"]), (["team"], ["Team's part"], ["Web UI"])],
        "ko/projects/alpha.html": [(["mine"], ["내 담당"], ["파서", "Graph core"]), (["team"], ["팀원 담당"], ["웹 UI"])],
        "projects/beta.html": [],
        "index.html": [],
    }


def test_contribution_without_a_team_part_shows_only_mine(tmp_path):
    out = build_minimal(tmp_path, make_content(projects=[make_project("alpha", contribution={"mine": ["Solo work"]})]))
    assert contribution_columns(read_page(out / "projects/alpha.html")) == [(["mine"], ["My part"], ["Solo work"])]


@pytest.mark.parametrize(
    "contribution, expected_path",
    [
        ("mine", "projects[0].contribution"),
        ([], "projects[0].contribution"),
        ({}, "projects[0].contribution.mine"),
        ({"mine": []}, "projects[0].contribution.mine"),
        ({"mine": "parser"}, "projects[0].contribution.mine"),
        ({"mine": [""]}, "projects[0].contribution.mine[0]"),
        ({"mine": ["ok", {"en": "x"}]}, "projects[0].contribution.mine[1].ko"),
        ({"mine": ["ok"], "team": []}, "projects[0].contribution.team"),
        ({"mine": ["ok"], "team": "ui"}, "projects[0].contribution.team"),
        ({"mine": ["ok"], "team": ["ok", "a\x00b"]}, "projects[0].contribution.team[1]"),
    ],
)
def test_bad_contribution_is_rejected_with_its_path(tmp_path, contribution, expected_path):
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, make_content(projects=[make_project("alpha", contribution=contribution)])), out)
    assert (info.value.path, file_set(out)) == (expected_path, set())


@pytest.mark.parametrize("text", HOSTILE_BUT_VALID)
def test_contribution_text_is_escaped(tmp_path, text):
    out = build_minimal(tmp_path, make_content(projects=[make_project("alpha", contribution={"mine": [text], "team": [text]})]))
    page = read_page(out / "projects/alpha.html")
    scripts = [el for el in page.elements if el.tag == "script" and "alert(1)" in el.text]
    assert (contribution_columns(page), scripts) == (
        [(["mine"], ["My part"], [text]), (["team"], ["Team's part"], [text])],
        [],
    )


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(items=st.lists(TEXT, min_size=1, max_size=4))
def test_contribution_items_round_trip_in_order(items):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        out = tmp / "out"
        out.mkdir()
        build_site(write_content(tmp, make_content(projects=[make_project("alpha", contribution={"mine": items})])), out)
        assert contribution_columns(read_page(out / "projects/alpha.html")) == [(["mine"], ["My part"], items)]


# ---------------------------------------------------------------------------
# Address check, skip link, structured data, link previews of posts
#
# Specification:
# - The build fails, and writes nothing, when a page or the Markdown copy of a
#   published post shows site.email, either
#   - written out: in any letter case, percent-encoded, with character
#     references, or with a dot or \x00 after each letter (UTF-16), or
#   - as hex bytes, at least up to the @, in UTF-8 or UTF-16: one long number,
#     separate bytes, or rows of a hex dump, wherever the rows break. A dump
#     whose hex column is masked but whose text column is not counts too.
#   ContentError.path is the page, or posts/<slug>/index.md when only the copy
#   shows it. Masked dumps and other addresses do not stop the build.
# - Every page with a sidebar starts with a link, in the page's language, that
#   skips to its <main>. The résumé, 404.html and project.html have none.
# - Both home pages carry one JSON-LD block about the site's owner, and both
#   pages of a post one about the post. No other page has any.
# - writing[i].ogImage (optional) names a PNG in images/, used as the link
#   preview of the post and as the image in its JSON-LD. It needs a slug.
# - draw_previews(content_file, images_root, render) draws <slug>-og.png for
#   each writing entry whose ogImage is exactly that name: 1200x630, with the
#   site's handle and the post's title and topic in the post's language. All
#   words of the title appear, in order and inside the frame. A title that is
#   invalid or cannot fit raises ContentError at its path, and nothing is drawn.
# ---------------------------------------------------------------------------

from draw_previews import draw_previews

ADDRESS = {"user": "kim.fe-01", "domain": "mail.example.com"}
WRITTEN_OUT = "kim.fe-01@mail.example.com"


def printable(data):
    return "".join(chr(b) if 32 <= b < 127 else "." for b in data)


def dump_rows(data, width, line):
    return "\n".join(line(at, data[at : at + width]) for at in range(0, len(data), width))


# Independent oracle: how common tools print bytes.
DUMPS = {
    "volatility": lambda data: dump_rows(data, 16, lambda at, row: f"{row.hex(' '):<47} {printable(row)}"),
    "xxd": lambda data: dump_rows(data, 16, lambda at, row: f"{at:08x}: {row.hex(' ', -2):<39}  {printable(row)}"),
    "xxd -p": lambda data: dump_rows(data, 30, lambda at, row: row.hex()),
    "hexdump -C": lambda data: dump_rows(
        data, 16, lambda at, row: f"{at:08x}  {row[:8].hex(' '):<23}  {row[8:].hex(' '):<23}  |{printable(row)}|"
    ),
    "windbg db": lambda data: dump_rows(
        data, 16, lambda at, row: f"00007ff6`{at:08x}  {row[:8].hex(' '):<23}-{row[8:].hex(' '):<23}  {printable(row)}"
    ),
    "eight bytes a row": lambda data: dump_rows(data, 8, lambda at, row: f"{at:04X}  {row.hex(' ').upper():<23} {printable(row)}"),
    "gdb x/8xb": lambda data: dump_rows(data, 8, lambda at, row: f"0x7ffe{at:08x}:\t" + "\t".join(f"0x{b:02x}" for b in row)),
    "yara match on one line": lambda data: f"0x548eb70\t8172\tapp.exe\tr1\t$a\t{data.hex(' ')}",
    "C array": lambda data: "{" + ", ".join(f"0x{b:02x}" for b in data) + "}",
    "escaped bytes": lambda data: "".join(f"\\x{b:02x}" for b in data),
    "hex column masked": lambda data: dump_rows(
        data, 16, lambda at, row: f"{at:08x}  {' '.join('xx' for _ in row):<47}  |{printable(row)}|"
    ),
}


def build_result(directory, body="text", email=ADDRESS, **overrides):
    """(ContentError path or None, whether files were written) for a site with one post."""
    make_post_dir(directory, "post", body)
    content = make_content(**{"writing": [writing_entry("Post", slug="post")], **overrides})
    content["site"]["email"] = email
    out = directory / "out"
    out.mkdir(exist_ok=True)
    path = None
    try:
        build_site(write_content(directory, content), out)
    except ContentError as exc:
        path = exc.path
    return path, file_set(out) != set()


def code_block(text, info=""):
    return f"```{info}\n{text}\n```"


@pytest.mark.parametrize("layout", DUMPS)
def test_address_in_a_dump_stops_the_build_wherever_the_rows_break(tmp_path, layout):
    results = {}
    for encoding in ("utf-8", "utf-16-le"):
        for start in range(17):
            data = bytes(range(0x61, 0x61 + start)) + WRITTEN_OUT.encode(encoding) + b"\x00\x00tail"
            results[encoding, start] = build_result(tmp_path, code_block(DUMPS[layout](data)))
    assert results == {key: ("writing/post.html", False) for key in results}


# The data around the address has none of its letters, which could stand in for the masked ones.
OTHER_BYTES = st.lists(st.sampled_from([b for b in range(256) if chr(b).lower() not in ADDRESS["user"]]), max_size=40).map(bytes)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    layout=st.sampled_from(sorted(DUMPS)),
    encoding=st.sampled_from(["utf-8", "utf-16-le", "utf-16-be"]),
    before=OTHER_BYTES,
    after=OTHER_BYTES,
    kept=st.integers(0, len(ADDRESS["user"]) - 1),
)
def test_masking_the_end_of_the_name_in_a_dump_lets_the_build_pass(layout, encoding, before, after, kept):
    masked = WRITTEN_OUT[:kept] + "x" * (len(ADDRESS["user"]) - kept) + "@" + ADDRESS["domain"]
    results = []
    for text in (WRITTEN_OUT, masked):
        with tempfile.TemporaryDirectory() as tmp:
            results.append(build_result(Path(tmp), code_block(DUMPS[layout](before + text.encode(encoding) + after))))
    assert results == [("writing/post.html", False), (None, True)]


@pytest.mark.parametrize(
    "body",
    [
        WRITTEN_OUT,
        "Kim.FE-01@Mail.Example.COM",
        "[write](https://example.com/?to=kim.fe-01%40mail.example.com)",
        "kim.fe-01&#64;mail.example.com",
        "**kim.fe-01**@mail.example.com",
        ".".join(WRITTEN_OUT),
        code_block("b'" + "\\x00".join(WRITTEN_OUT) + "'"),
        code_block(f"id:{WRITTEN_OUT[:12]}\nrow2 {WRITTEN_OUT[12:]}"),
        code_block(WRITTEN_OUT[:10].encode().hex(" ")),
        code_block("char a[] = {" + ", ".join(f"0x{b:02x}" for b in WRITTEN_OUT.encode()) + "};", info="c"),
        f"[{WRITTEN_OUT}](https://example.com/)",
    ],
)
def test_address_in_a_post_stops_the_build_in_every_spelling(tmp_path, body):
    assert build_result(tmp_path, body) == ("writing/post.html", False)


def test_address_with_a_character_that_html_escapes_stops_the_build(tmp_path):
    assert build_result(tmp_path, "r&d@mail.example.com", email={"user": "r&d", "domain": "mail.example.com"}) == ("writing/post.html", False)


@pytest.mark.parametrize(
    "overrides, expected_path",
    [
        ({"profile": [{"label": "Mail", "text": WRITTEN_OUT}]}, "index.html"),
        ({"profile": [{"label": "Mail", "text": {"en": "hidden", "ko": WRITTEN_OUT}}]}, "ko/index.html"),
        ({"projects": [make_project("alpha", sections=[{"heading": "H", "bullets": [WRITTEN_OUT]}])]}, "projects/alpha.html"),
        ({"about": {"title": "About", "sections": [{"heading": "H", "items": [{"title": "T", "text": WRITTEN_OUT}]}]}}, "about.html"),
        ({"resume": {"summary": WRITTEN_OUT, "achievements": ["A"]}}, "resume.html"),
    ],
)
def test_address_in_the_content_file_stops_the_build_at_the_page_that_shows_it(tmp_path, overrides, expected_path):
    assert build_result(tmp_path, **overrides) == (expected_path, False)


def test_address_hidden_by_trimming_is_still_found_in_the_post_copy(tmp_path):
    lines = [f"line {i}" for i in range(80)]
    lines[40] = WRITTEN_OUT
    assert build_result(tmp_path, code_block("\n".join(lines))) == ("posts/post/index.md", False)


@pytest.mark.parametrize(
    "body, email",
    [
        ("kim.fe-01 and mail.example.com", ADDRESS),
        ("im.fe-01@mail.example.com", ADDRESS),
        ("kim.fe-01@mail.example.org", ADDRESS),
        ("kim\nalice.fe-01@mail.example.com", ADDRESS),
        (code_block(DUMPS["volatility"](b"xxx.xx-xx@mail.example.com")), ADDRESS),
        (code_block("6b 69 6d 2e 66 65 2d 30 31"), ADDRESS),
        ("kkim@mail.example.com", {"user": "k+im", "domain": "mail.example.com"}),
        ("text", {"user": "straße", "domain": "mail.example.com"}),
    ],
)
def test_text_that_only_resembles_the_address_does_not_stop_the_build(tmp_path, body, email):
    assert build_result(tmp_path, body, email=email) == (None, True)


def test_a_refused_address_leaves_the_existing_site_untouched(tmp_path):
    make_post_dir(tmp_path, "post", "text")
    content = make_content(writing=[writing_entry("Post", slug="post")])
    out = build_minimal(tmp_path, content)
    before = snapshot(out)
    content["projects"][1]["summary"] = "write to a@b.com"
    with pytest.raises(ContentError) as info:
        build_site(write_content(tmp_path, content), out)
    assert (info.value.path, snapshot(out)) == ("index.html", before)


def full_site(tmp_path, body="text", **post_fields):
    """A site with every kind of page. Its one post can be given a body and extra fields."""
    make_post_dir(tmp_path, "post", body)
    writing = [{**writing_entry("Post", slug="post"), **post_fields}, writing_entry("Two")]
    content = make_content(writing=writing, about=ABOUT, resume=RESUME)
    content["site"]["writingOnHome"] = 1
    return build_minimal(tmp_path, content)


NO_SIDEBAR = {"404.html", "project.html", "resume.html", "ko/resume.html"}
HOME_AND_POST = {"index.html", "ko/index.html", "writing/post.html", "ko/writing/post.html"}


def pages_of(out):
    return {p.relative_to(out).as_posix(): read_page(p) for p in html_pages(out)}


def skip_links(page):
    """For each skip link: (its place among the page's links, its text, the tags with the id it points to)."""
    return [
        (i, a.text, [el.tag for el in page.elements if "#" + el.attrs.get("id", "") == a.attrs["href"]])
        for i, a in enumerate(page.find("a"))
        if has_class(a, "skip-link")
    ]


def test_every_page_with_a_sidebar_starts_with_a_link_to_its_content(tmp_path):
    pages = pages_of(full_site(tmp_path, "# main_content\n\n## Main content\n\ntext"))
    expected = {
        rel: [] if rel in NO_SIDEBAR else [(0, "본문 바로가기" if rel.startswith("ko/") else "Skip to content", ["main"])]
        for rel in pages
    }
    assert ({rel: skip_links(page) for rel, page in pages.items()}, len(pages)) == (expected, 16)


def json_ld(page):
    return [json.loads(el.text) for el in page.find("script", type="application/ld+json")]


def owner(name):
    return {
        "@type": "Person",
        "name": name,
        "url": "https://example.github.io/",
        "sameAs": ["https://github.com/x", "https://www.linkedin.com/in/x/"],
    }


def test_home_and_post_pages_describe_themselves_to_search_engines(tmp_path):
    title, desc = {"en": "Post EN", "ko": "글"}, {"en": "About it", "ko": "설명"}
    pages = pages_of(full_site(tmp_path, title=title, desc=desc, postLang="ko", date="2026-04-24"))
    context = {"@context": "https://schema.org"}
    post = {**context, "@type": "BlogPosting", "inLanguage": "ko", "datePublished": "2026-04-24"}
    assert {rel: json_ld(page) for rel, page in pages.items()} == {
        **{rel: [] for rel in set(pages) - HOME_AND_POST},
        "index.html": [{**context, **owner("Name"), "description": "Description"}],
        "ko/index.html": [{**context, **owner("이름"), "description": "Description"}],
        "writing/post.html": [
            {**post, "headline": "Post EN", "description": "About it", "url": "https://example.github.io/writing/post.html", "author": owner("Name")}
        ],
        "ko/writing/post.html": [
            {**post, "headline": "글", "description": "설명", "url": "https://example.github.io/ko/writing/post.html", "author": owner("이름")}
        ],
    }


def test_structured_data_leaves_out_what_the_content_does_not_have(tmp_path):
    make_post_dir(tmp_path, "post", "text")
    content = make_content(writing=[writing_entry("Post", slug="post")])
    content["site"]["linkedin"] = None
    out = build_minimal(tmp_path, content)
    (home,), (post,) = (json_ld(read_page(out / rel)) for rel in ("index.html", "writing/post.html"))
    assert (home["sameAs"], post["author"]["sameAs"], sorted(post)) == (
        ["https://github.com/x"],
        ["https://github.com/x"],
        ["@context", "@type", "author", "description", "headline", "inLanguage", "url"],
    )


@pytest.mark.parametrize(
    "text", HOSTILE_BUT_VALID + [" outer spaces ", "</script><script>alert(1)</script>", "<!-- <script>", "a" + chr(0x2028) + "b \\" "u003c"]
)
def test_structured_data_cannot_end_its_script_element(tmp_path, text):
    make_post_dir(tmp_path, "post", "text")
    content = make_content(writing=[{**writing_entry("Post", slug="post"), "title": text, "desc": text}])
    content["site"].update(name=text, description=text)
    out = build_minimal(tmp_path, content)
    observed = {}
    for rel in ("index.html", "writing/post.html"):
        page = read_page(out / rel)
        (block,) = page.find("script", type="application/ld+json")
        data = json.loads(block.text)
        scripts = [el.attrs.get("type", el.attrs.get("src", "inline")) for el in page.find("script")]
        observed[rel] = (data.get("name", data.get("headline")), data["description"], set("<>&") & set(block.text), scripts)
    assert observed == {
        "index.html": (text, text, set(), ["inline", "site.js", "application/ld+json"]),
        "writing/post.html": (text, text, set(), ["inline", "../site.js", "application/ld+json"]),
    }


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(title=TEXT, desc=TEXT)
def test_structured_data_text_round_trips(title, desc):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        make_post_dir(tmp, "post", "text")
        out = build_minimal(tmp, make_content(writing=[{**writing_entry("Post", slug="post"), "title": title, "desc": desc}]))
        assert [(d["headline"], d["description"]) for d in json_ld(read_page(out / "writing/post.html"))] == [(title, desc)]


def test_post_link_preview_uses_its_own_png(tmp_path):
    images = tmp_path / "images"
    images.mkdir()
    preview = png_bytes(1200, 628)
    (images / "post-og.png").write_bytes(preview)
    (images / "unused.png").write_bytes(png_bytes(1, 1))
    out = full_site(tmp_path, ogImage="post-og.png")
    url = "https://example.github.io/images/post-og.png"
    own = {"og:image": url, "og:image:width": "1200", "og:image:height": "628"}
    default = {"og:image": "https://example.github.io/og.png", "og:image:width": "1200", "og:image:height": "630"}
    pages = pages_of(out)
    posts = {"writing/post.html", "ko/writing/post.html"}
    observed = (
        {rel: og_image_meta(page) for rel, page in pages.items()},
        {rel: [d.get("image") for d in json_ld(page)] for rel, page in pages.items() if rel in HOME_AND_POST},
        {p: data for p, data in snapshot(out).items() if p.startswith("images/")},
    )
    assert observed == (
        {**{rel: own if rel in posts else default for rel in pages}, "project.html": {}},
        {rel: [url if rel in posts else None] for rel in HOME_AND_POST},
        {"images/post-og.png": preview},
    )


@pytest.mark.parametrize(
    "fields, files",
    [
        ({"ogImage": "missing.png"}, {}),
        ({"ogImage": "a.webp"}, {"a.webp": webp_bytes("VP8X", 1200, 630)}),
        ({"ogImage": "a.png"}, {"a.png": b"not a png"}),
        ({"ogImage": "a.png"}, {"a.png": png_bytes(1200, 630)[:20]}),
        ({"ogImage": "../site.png"}, {}),
        ({"ogImage": ""}, {}),
        ({"ogImage": 7}, {}),
        ({"ogImage": "a.png", "slug": MISSING}, {"a.png": png_bytes(1200, 630)}),
    ],
)
def test_bad_post_link_previews_are_rejected(tmp_path, fields, files):
    (tmp_path / "images").mkdir()
    for name, data in files.items():
        (tmp_path / "images" / name).write_bytes(data)
    entry = {key: value for key, value in {**writing_entry("Post", slug="post"), **fields}.items() if value is not MISSING}
    assert build_result(tmp_path, writing=[entry]) == ("writing[0].ogImage", False)


def test_every_link_preview_of_the_real_site_exists(real_site):
    base = json.loads(REAL_CONTENT.read_text(encoding="utf-8"))["site"]["url"] + "/"
    missing = {}
    for rel, page in pages_of(real_site).items():
        for meta in page.find("meta", property="og:image"):
            target = real_site / meta.attrs["content"].removeprefix(base)
            if not target.is_file() or target.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
                missing[rel] = meta.attrs["content"]
    assert missing == {}


# Independent oracle: the letter widths of Helvetica Bold, which Liberation Sans Bold copies, per 1000 units of font size.
LETTER_WIDTHS = {
    ch: width
    for width, chars in {
        238: "'", 278: " ,./I\\ijl", 280: "|", 333: "!()-:;[]`ft", 389: "*r{}", 474: '"', 500: "z",
        556: "#$0123456789J_aceksvxy", 584: "+<=>^~", 611: "?FLTZbdghnopqu", 667: "EPSVXY", 722: "&ABCDHKNRU",
        778: "GOQw", 833: "M", 889: "%m", 944: "W", 975: "@",
    }.items()
    for ch in chars
}
SVG = "{http://www.w3.org/2000/svg}"


def draw(directory, *entries):
    """(returned names, {file name: SVG}) from draw_previews with a renderer that just saves the SVG."""
    images = directory / "images"
    images.mkdir(exist_ok=True)
    content_file = write_content(directory, make_content(writing=list(entries)))
    names = draw_previews(content_file, images, lambda svg, path: Path(path).write_text(svg, encoding="utf-8"))
    return names, {p.name: p.read_text(encoding="utf-8") for p in images.iterdir()}


def picture(svg):
    """(size, [(y, small text)], the title's font size, [(x, y, line)] of the title)."""
    root = ET.fromstring(svg)
    (title,) = [el for el in root.iter(f"{SVG}text") if list(el)]
    lines = [(float(el.get("x")), float(el.get("y")), el.text) for el in title]
    small = [(float(el.get("y")), el.text) for el in root.iter(f"{SVG}text") if not list(el)]
    return (root.get("width"), root.get("height")), small, float(title.get("font-size")), lines


def post_entry(slug, **fields):
    return {**writing_entry(slug, slug=slug), "ogImage": f"{slug}-og.png", **fields}


def test_previews_are_drawn_only_under_the_name_of_their_post(tmp_path):
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "mine.png").write_text("hand-made", encoding="utf-8")
    names, files = draw(
        tmp_path,
        post_entry("one", title={"en": "Title one", "ko": "제목 하나"}, topic={"en": "DISK", "ko": "디스크"}),
        post_entry("two", ogImage="mine.png"),
        writing_entry("three", slug="three"),
        {**writing_entry("four"), "ogImage": "None-og.png"},
        post_entry("five", title={"en": "Title five", "ko": "제목 다섯"}, topic={"en": "DISK", "ko": "디스크"}, postLang="ko"),
    )
    texts = {}
    for name in names:
        size, small, _, lines = picture(files[name])
        texts[name] = (size, [text for _, text in small], [line for _, _, line in lines])
    assert (texts, sorted(files), files["mine.png"]) == (
        {
            "one-og.png": (("1200", "630"), ["example.github.io", "DISK"], ["Title one"]),
            "five-og.png": (("1200", "630"), ["example.github.io", "디스크"], ["제목 다섯"]),
        },
        ["five-og.png", "mine.png", "one-og.png"],
        "hand-made",
    )


# At most 15 words of 16 letters: at the smallest size a line holds two of the widest, and ten lines fit.
WORDS = st.lists(st.text(alphabet=sorted(LETTER_WIDTHS.keys() - {" "}), min_size=1, max_size=16), min_size=1, max_size=15).map(" ".join)


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(title=st.one_of(WORDS, XML_TEXT))
def test_preview_shows_the_whole_title_inside_the_frame(title):
    with tempfile.TemporaryDirectory() as tmp:
        _, files = draw(Path(tmp), post_entry("post", title=title))
    _, small, size, lines = picture(files["post-og.png"])
    (above, _), (below, _) = sorted(small)
    right_edge = max(x + size * sum(LETTER_WIDTHS.get(ch, 1000) for ch in line) / 1000 for x, _, line in lines)
    baselines = [y for _, y, _ in lines]
    assert (
        " ".join(line for _, _, line in lines).split(),
        right_edge <= 1160,  # the frame around the picture
        baselines[0] - size >= above,
        baselines[-1] + 0.25 * size <= below - 30,
        [b for a, b in zip(baselines, baselines[1:]) if b - a < size],
    ) == (title.split(), True, True, True, [])


@pytest.mark.parametrize(
    "title, lines",
    [
        ("Short", ["Short"]),
        ("aaaa aaaa aaaa aaaa aaaa aaaa", ["aaaa aaaa aaaa", "aaaa aaaa aaaa"]),
        ("Recovering unsaved Notepad text from Windows memory", ["Recovering unsaved", "Notepad text from", "Windows memory"]),
    ],
)
def test_preview_titles_are_large_and_break_evenly(tmp_path, title, lines):
    _, files = draw(tmp_path, post_entry("post", title=title))
    _, _, size, drawn = picture(files["post-og.png"])
    assert (size, [line for _, _, line in drawn]) == (80, lines)


@pytest.mark.parametrize(
    "title, expected_path",
    [
        ("w" * 60, "writing[1].title"),
        ("word " * 400, "writing[1].title"),
        ("", "writing[1].title"),
        ("   ", "writing[1].title"),
        ("a\x00b", "writing[1].title"),
        ({"en": "only English"}, "writing[1].title.ko"),
    ],
)
def test_a_title_that_cannot_be_drawn_fails_before_anything_is_drawn(tmp_path, title, expected_path):
    with pytest.raises(ContentError) as info:
        draw(tmp_path, post_entry("good"), post_entry("bad", title=title))
    assert (info.value.path, file_set(tmp_path / "images")) == (expected_path, set())


@pytest.mark.parametrize("text", HOSTILE_BUT_VALID)
def test_preview_text_is_escaped(tmp_path, text):
    _, files = draw(tmp_path, post_entry("post", title=text, topic=text))
    _, small, _, lines = picture(files["post-og.png"])
    assert (sorted(t for _, t in small), " ".join(line for _, _, line in lines)) == (sorted(["example.github.io", text]), text)
