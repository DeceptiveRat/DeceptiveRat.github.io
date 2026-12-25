#!/usr/bin/env python3
"""Static site generator for DeceptiveRat.github.io.

All page content lives in content/site.json. Running this script validates
that file and writes plain HTML next to it, so GitHub Pages can serve the
repository as-is (no Jekyll, no JavaScript needed to read a page):

    index.html              English home page
    ko/index.html           Korean home page
    projects/<id>.html      English project pages
    ko/projects/<id>.html   Korean project pages
    404.html                Bilingual not-found page (served by GitHub Pages)
    project.html            Redirect for the old project.html?id=<id> links

The generator owns projects/ and ko/: both are deleted and rebuilt on every
run. Edit content/site.json, never the generated HTML.

The build also stops, before writing anything, if a page or a post copy would
show the site's email address, as text or inside a hex dump.

Usage:  python3 build.py
Tests:  python3 -m pytest
"""

from __future__ import annotations

import datetime
import hashlib
import html
import json
import posixpath
import re
import shutil
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt
from pygments import highlight as pygments_highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name

LANGS = ("en", "ko")
STATUSES = ("public", "private", "mixed")
ID_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
OWNED_DIRS = ("projects", "ko", "writing", "images")
# Optional pages at the top level; deleted on every build so removed content leaves nothing behind.
OWNED_FILES = ("about.html", "resume.html", "writing.html", "feed.xml")
IMAGE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.(png|svg|webp)\Z")
POST_IMAGE_SUFFIXES = (".png", ".svg", ".webp")
TOC_MIN_HEADINGS = 4
ABOUT_LAYOUTS = ("cards", "timeline")
DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
WORDS_PER_MINUTE = 200
XML_INVALID_RE = re.compile("[\ufffe\uffff]")
DEFAULT_OG = {"src": None, "width": 1200, "height": 630}
HIGHLIGHT_LANGS = {
    "python": "python", "py": "python", "c": "c", "cpp": "cpp", "c++": "cpp", "php": "php",
    "js": "javascript", "javascript": "javascript", "powershell": "powershell", "ps1": "powershell",
    "json": "json", "yaml": "yaml", "html": "html", "xml": "xml", "sql": "sql", "java": "java",
    "go": "go", "rust": "rust", "kotlin": "kotlin",
}
_HL_FORMATTER = HtmlFormatter(nowrap=True, classprefix="tok-")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

# Published posts: fenced blocks of command output longer than TRIM_LIMIT lines
# keep their first TRIM_HEAD and last TRIM_TAIL lines. Code is never trimmed.
TRIMMABLE_INFO = {"", "sh", "shell", "bash", "console", "text", "txt", "data", "hex", "output", "log", "plaintext"}
TRIM_LIMIT, TRIM_HEAD, TRIM_TAIL = 40, 25, 10
IMAGE_SCHEME = "post-image:"
THEME_KEY = "deceptiverat-theme"

THEME_SCRIPT = (
    "(function(){var d=document.documentElement,t=null;d.className+=' js';"
    f"try{{t=localStorage.getItem('{THEME_KEY}')}}catch(e){{}}"
    "if(t!=='light'&&t!=='dark'){t=(window.matchMedia&&"
    "window.matchMedia('(prefers-color-scheme: light)').matches)?'light':'dark'}"
    "d.setAttribute('data-theme',t)})();"
)

REDIRECT_SCRIPT = (
    "(function(){var id=null;try{id=new URLSearchParams(location.search).get('id')}catch(e){}"
    "if(id&&/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id)){location.replace('projects/'+id+'.html')}"
    "else{location.replace('index.html#projects')}})();"
)

UI = {
    "en": {
        "lang_switch": "한국어",
        "lang_switch_aria": "Read this page in Korean",
        "theme_aria": "Toggle color theme",
        "nav_aria": "Section navigation",
        "nav": ["Profile", "Projects", "Writing", "Capabilities", "Background"],
        "codes": ["01 / PROFILE", "02 / PROJECTS", "03 / WRITING", "04 / CAPABILITIES", "05 / BACKGROUND"],
        "titles": [
            "Technical Scope",
            "Research & Engineering",
            "Technical Write-ups",
            "Technical Stack",
            "Experience & Education",
        ],
        "filter_all": "all",
        "filter_aria": "Filter projects",
        "details": "Details →",
        "status": {"public": "public", "private": "private", "mixed": "public + private"},
        "post_lang": {"en": "EN", "ko": "KO"},
        "copy_email": "Copy Email",
        "copied": "copied to clipboard",
        "linkedin": "LinkedIn ↗",
        "cv": "CV (PDF) ↗",
        "projects_label": "PROJECTS",
        "projects_aria": "All projects",
        "all_projects": "← All Projects",
        "pager_aria": "Adjacent projects",
        "footer": "Static HTML/CSS · Self-hosted fonts · No trackers",
        "og_locale": "en_US",
        "writing_label": "WRITING",
        "all_writing": "← All Writing",
        "original": "Original on GitHub ↗",
        "post_in": {"en": "Written in English", "ko": "Written in Korean"},
        "contents": "Contents",
        "about_code": "PROFILE / ABOUT",
        "contribution_mine": "My part",
        "contribution_team": "Team's part",
        "contribution_aria": "Who did what",
        "min_read": "{n} min read",
        "all_writing_count": "All write-ups ({n}) →",
        "writing_count": "{n} write-ups",
        "writing_filter_aria": "Filter write-ups",
        "resume": "Résumé",
        "resume_sections": ["Summary", "Key achievements", "Experience & education", "Selected projects", "Skills", "Additional information"],
        "print": "Print / Save as PDF",
        "email": "Email",
        "skip": "Skip to content",
    },
    "ko": {
        "lang_switch": "English",
        "lang_switch_aria": "이 페이지를 영어로 보기",
        "theme_aria": "색상 테마 전환",
        "nav_aria": "섹션 이동",
        "nav": ["프로필", "프로젝트", "글", "역량", "경력"],
        "codes": ["01 / 프로필", "02 / 프로젝트", "03 / 글", "04 / 역량", "05 / 경력"],
        "titles": ["기술 범위", "연구 및 개발", "기술 글", "기술 스택", "경력 및 학력"],
        "filter_all": "전체",
        "filter_aria": "프로젝트 필터",
        "details": "자세히 →",
        "status": {"public": "공개", "private": "비공개", "mixed": "공개 + 비공개"},
        "post_lang": {"en": "영문", "ko": "국문"},
        "copy_email": "이메일 복사",
        "copied": "클립보드에 복사됨",
        "linkedin": "LinkedIn ↗",
        "cv": "이력서 (PDF) ↗",
        "projects_label": "프로젝트",
        "projects_aria": "전체 프로젝트",
        "all_projects": "← 전체 프로젝트",
        "pager_aria": "이전·다음 프로젝트",
        "footer": "정적 HTML/CSS · 자체 호스팅 폰트 · 추적기 없음",
        "og_locale": "ko_KR",
        "writing_label": "글",
        "all_writing": "← 전체 글",
        "original": "GitHub 원문 ↗",
        "post_in": {"en": "영어로 작성한 글입니다", "ko": "한국어로 작성한 글입니다"},
        "contents": "목차",
        "about_code": "프로필 / 소개",
        "contribution_mine": "내 담당",
        "contribution_team": "팀원 담당",
        "contribution_aria": "역할 분담",
        "min_read": "읽는 데 {n}분",
        "all_writing_count": "전체 글 보기 ({n}) →",
        "writing_count": "글 {n}편",
        "writing_filter_aria": "글 필터",
        "resume": "이력서",
        "resume_sections": ["요약", "주요 성과", "경력 및 학력", "주요 프로젝트", "기술", "기타"],
        "print": "인쇄 / PDF로 저장",
        "email": "이메일",
        "skip": "본문 바로가기",
    },
}
SECTION_IDS = ["profile", "projects", "writing", "capabilities", "background"]
# Target of the skip link. Heading ids never contain an underscore, so no post heading can take it.
MAIN_ID = "main_content"
FEED_TITLE = f"DeceptiveRat — {UI['en']['titles'][2]}"


class ContentError(ValueError):
    """Raised when content/site.json does not match the expected shape.

    `path` names the failing field, for example "projects[2].subtitle.ko".
    """

    def __init__(self, path: str, reason: str):
        super().__init__(f"{path}: {reason}")
        self.path = path
        self.reason = reason


# ---------------------------------------------------------------------------
# Validation. Everything is checked before a single file is written.
# ---------------------------------------------------------------------------


def _string(value, path):
    if not isinstance(value, str):
        raise ContentError(path, "must be a string")
    if not value.strip():
        raise ContentError(path, "must not be blank")
    if any(unicodedata.category(ch) in ("Cc", "Cs") for ch in value):
        raise ContentError(path, "must not contain control characters")
    return value


def _text(value, path):
    """A plain string (same in both languages) or {"en": ..., "ko": ...}."""
    if isinstance(value, str):
        _string(value, path)
        return {"en": value, "ko": value}
    if isinstance(value, dict):
        for key in value:
            if key not in LANGS:
                raise ContentError(f"{path}.{key}", "unknown language")
        out = {}
        for lang in LANGS:
            if lang not in value:
                raise ContentError(f"{path}.{lang}", "missing translation")
            out[lang] = _string(value[lang], f"{path}.{lang}")
        return out
    raise ContentError(path, "must be text or an {en, ko} object")


def _optional_text(obj, key, path):
    if obj.get(key) is None:
        return None
    return _text(obj[key], f"{path}.{key}")


def _url(value, path):
    _string(value, path)
    if not value.startswith("https://") or any(ch.isspace() for ch in value) or not urlsplit(value).hostname:
        raise ContentError(path, "must be an https:// URL")
    return value


def _obj(value, path):
    if not isinstance(value, dict):
        raise ContentError(path, "must be an object")
    return value


def _req(obj, key, path):
    if key not in obj:
        raise ContentError(f"{path}.{key}", "missing")
    return obj[key]


def _list(value, path, allow_empty=False):
    if not isinstance(value, list):
        raise ContentError(path, "must be a list")
    if not value and not allow_empty:
        raise ContentError(path, "must not be empty")
    return value


def _label_value_list(value, path):
    rows = []
    for i, row in enumerate(_list(value, path)):
        p = f"{path}[{i}]"
        _obj(row, p)
        rows.append((_text(_req(row, "label", p), f"{p}.label"), _text(_req(row, "value", p), f"{p}.value")))
    return rows


def _link(value, path, published=()):
    """A link is {"label", "url"} or {"label", "post": slug} (a published post).
    Returns (label, url or None, slug or None)."""
    _obj(value, path)
    label = _text(_req(value, "label", path), f"{path}.label")
    if ("url" in value) == ("post" in value):
        raise ContentError(path, "needs exactly one of 'url' or 'post'")
    if "post" in value:
        if value["post"] not in published:
            raise ContentError(f"{path}.post", "not the slug of a published post")
        return (label, None, value["post"])
    return (label, _url(value["url"], f"{path}.url"), None)


def _date(value, path):
    """A real calendar date written YYYY-MM-DD."""
    if not isinstance(value, str) or not DATE_RE.match(value):
        raise ContentError(path, "must be a date written YYYY-MM-DD")
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        raise ContentError(path, "is not a real calendar date") from None
    return value


def _writing_on_home(s, p):
    value = s.get("writingOnHome")
    if value is None:
        return None
    if type(value) is not int or value < 1:
        raise ContentError(f"{p}.writingOnHome", "must be a whole number of at least 1")
    return value


def _validate_site(raw):
    p = "site"
    s = _obj(_req(raw, "site", "content"), p)
    email = _obj(_req(s, "email", p), f"{p}.email")
    linkedin = s.get("linkedin")
    return {
        "url": _url(_req(s, "url", p), f"{p}.url").rstrip("/"),
        "name": _text(_req(s, "name", p), f"{p}.name"),
        "handle": _string(_req(s, "handle", p), f"{p}.handle"),
        "role": _text(_req(s, "role", p), f"{p}.role"),
        "description": _text(_req(s, "description", p), f"{p}.description"),
        "meta": _label_value_list(_req(s, "meta", p), f"{p}.meta"),
        "github": _url(_req(s, "github", p), f"{p}.github"),
        "linkedin": None if linkedin is None else _url(linkedin, f"{p}.linkedin"),
        "email_user": _string(_req(email, "user", f"{p}.email"), f"{p}.email.user"),
        "email_domain": _string(_req(email, "domain", f"{p}.email"), f"{p}.email.domain"),
        "intro": _optional_text(s, "intro", p),
        "tagline": _optional_text(s, "tagline", p),
        "writing_on_home": _writing_on_home(s, p),
        "highlights": [] if s.get("highlights") is None else _label_value_list(s["highlights"], f"{p}.highlights"),
    }


def _validate_filters(raw):
    filters = []
    seen = set()
    for i, f in enumerate(_list(_req(raw, "filters", "content"), "filters")):
        p = f"filters[{i}]"
        _obj(f, p)
        key = _req(f, "key", p)
        if not isinstance(key, str) or not ID_RE.match(key) or key == "all" or key in seen:
            raise ContentError(f"{p}.key", "must be a unique lowercase slug other than 'all'")
        seen.add(key)
        filters.append((key, _text(_req(f, "label", p), f"{p}.label")))
    return filters


def _validate_profile(raw):
    rows = []
    for i, row in enumerate(_list(_req(raw, "profile", "content"), "profile")):
        p = f"profile[{i}]"
        _obj(row, p)
        chips = [_string(c, f"{p}.chips[{j}]") for j, c in enumerate(_list(row.get("chips", []), f"{p}.chips", True))]
        text = _optional_text(row, "text", p)
        if not chips and text is None:
            raise ContentError(p, "needs chips or text")
        rows.append({"label": _text(_req(row, "label", p), f"{p}.label"), "chips": chips, "text": text})
    return rows


def _image_size(path, error_path):
    """Pixel size of a PNG (from its IHDR chunk) or an SVG (width/height or viewBox)."""
    data = path.read_bytes()
    if path.suffix == ".webp":
        if len(data) >= 25 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            kind = data[12:16]
            if kind == b"VP8X" and len(data) >= 30:
                return int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
            if kind == b"VP8L" and data[20] == 0x2F:
                bits = int.from_bytes(data[21:25], "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            if kind == b"VP8 " and len(data) >= 30 and data[23:26] == b"\x9d\x01\x2a":
                return int.from_bytes(data[26:28], "little") & 0x3FFF, int.from_bytes(data[28:30], "little") & 0x3FFF
        raise ContentError(error_path, "not a readable WebP file")
    if path.suffix == ".png":
        if len(data) >= 24 and data[:8] == PNG_SIGNATURE and data[12:16] == b"IHDR":
            width, height = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
            if width and height:
                return width, height
        raise ContentError(error_path, "not a readable PNG file")
    root = re.search(rb"<svg\b[^>]*>", data)
    if root:
        tag = root.group(0)
        w = re.search(rb'\bwidth="(\d+(?:\.\d+)?)(?:px)?"', tag)
        h = re.search(rb'\bheight="(\d+(?:\.\d+)?)(?:px)?"', tag)
        if w and h:
            return round(float(w.group(1))), round(float(h.group(1)))
        box = re.search(rb'\bviewBox="[\d.\s-]*?(\d+(?:\.\d+)?)[\s,]+(\d+(?:\.\d+)?)"', tag)
        if box:
            return round(float(box.group(1))), round(float(box.group(2)))
    raise ContentError(error_path, "SVG needs width/height or a viewBox")


def _image_file(name, error_path, images_root):
    """A bare .png/.svg/.webp file name in content/images/, with its pixel size."""
    if not isinstance(name, str) or not IMAGE_NAME_RE.match(name) or not (images_root / name).is_file():
        raise ContentError(error_path, "must be a .png, .svg or .webp file name in content/images/")
    width, height = _image_size(images_root / name, error_path)
    return {"src": name, "path": images_root / name, "width": width, "height": height}


def _validate_image(proj, p, images_root):
    if proj.get("image") is None:
        return None
    ip = f"{p}.image"
    img = _obj(proj["image"], ip)
    image = _image_file(_req(img, "src", ip), f"{ip}.src", images_root)
    thumb = img.get("thumb")
    image.update(
        alt=_text(_req(img, "alt", ip), f"{ip}.alt"),
        caption=_optional_text(img, "caption", ip),
        thumb=None if thumb is None else _image_file(thumb, f"{ip}.thumb", images_root),
    )
    return image


def _og_image(proj, p, images_root):
    """An optional PNG used as the link preview (og:image) of a project or a post."""
    name = proj.get("ogImage")
    if name is None:
        return None
    if not isinstance(name, str) or not name.endswith(".png"):
        raise ContentError(f"{p}.ogImage", "must be a .png file name in content/images/")
    return _image_file(name, f"{p}.ogImage", images_root)


def _contribution(proj, p):
    """Optional {"mine": [...], "team": [...]} split of who did what on a team project."""
    if proj.get("contribution") is None:
        return None
    cp = f"{p}.contribution"
    split = _obj(proj["contribution"], cp)
    mine = [_text(t, f"{cp}.mine[{i}]") for i, t in enumerate(_list(_req(split, "mine", cp), f"{cp}.mine"))]
    team = None
    if split.get("team") is not None:
        team = [_text(t, f"{cp}.team[{i}]") for i, t in enumerate(_list(split["team"], f"{cp}.team"))]
    return {"mine": mine, "team": team}


def _featured(proj, p):
    if "featured" not in proj:
        return False
    if type(proj["featured"]) is not bool:
        raise ContentError(f"{p}.featured", "must be true or false")
    return proj["featured"]


def _validate_project(proj, i, filter_keys, seen_ids, images_root, published=()):
    p = f"projects[{i}]"
    _obj(proj, p)
    pid = _req(proj, "id", p)
    if not isinstance(pid, str) or not ID_RE.match(pid):
        raise ContentError(f"{p}.id", "must be a lowercase slug such as 'agent-board'")
    if pid in seen_ids:
        raise ContentError(f"{p}.id", "duplicate project id")
    seen_ids.add(pid)

    categories = _list(_req(proj, "categories", p), f"{p}.categories")
    for j, cat in enumerate(categories):
        if cat not in filter_keys:
            raise ContentError(f"{p}.categories[{j}]", "not a defined filter key")
    status = _req(proj, "status", p)
    if status not in STATUSES:
        raise ContentError(f"{p}.status", f"must be one of {', '.join(STATUSES)}")

    domain = _text(_req(proj, "domain", p), f"{p}.domain")
    sections = []
    for j, sec in enumerate(_list(_req(proj, "sections", p), f"{p}.sections")):
        sp = f"{p}.sections[{j}]"
        _obj(sec, sp)
        bullets = [_text(b, f"{sp}.bullets[{k}]") for k, b in enumerate(_list(_req(sec, "bullets", sp), f"{sp}.bullets"))]
        sections.append((_text(_req(sec, "heading", sp), f"{sp}.heading"), bullets))

    card_link = proj.get("cardLink")
    return {
        "id": pid,
        "categories": list(categories),
        "status": status,
        "status_label": _optional_text(proj, "statusLabel", p),
        "domain": domain,
        "detail_domain": _optional_text(proj, "detailDomain", p) or domain,
        "title": _text(_req(proj, "title", p), f"{p}.title"),
        "summary": _text(_req(proj, "summary", p), f"{p}.summary"),
        "subtitle": _text(_req(proj, "subtitle", p), f"{p}.subtitle"),
        "tags": [_text(t, f"{p}.tags[{j}]") for j, t in enumerate(_list(_req(proj, "tags", p), f"{p}.tags"))],
        "meta": _label_value_list(_req(proj, "meta", p), f"{p}.meta"),
        "sections": sections,
        "links": [
            _link(l, f"{p}.links[{j}]", published) for j, l in enumerate(_list(_req(proj, "links", p), f"{p}.links", True))
        ],
        "card_link": None if card_link is None else _link(card_link, f"{p}.cardLink", published),
        "featured": _featured(proj, p),
        "card_note": _optional_text(proj, "cardNote", p),
        "image": _validate_image(proj, p, images_root),
        "metrics": [] if proj.get("metrics") is None else _label_value_list(proj["metrics"], f"{p}.metrics"),
        "og_image": _og_image(proj, p, images_root),
        "contribution": _contribution(proj, p),
    }


# ---------------------------------------------------------------------------
# Published posts: Obsidian-flavoured Markdown -> HTML
# ---------------------------------------------------------------------------

EMBED_RE = re.compile(r"!\[\[([^\]\n]+?)\]\]")
WIKILINK_RE = re.compile(r"(?<!!)\[\[([^\]\n]+?)\]\]")
FENCE_OPEN_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
SUP_RE = re.compile(r"&lt;sup&gt;(.{1,40}?)&lt;/sup&gt;")
PRE_RE = re.compile(r"(<pre\b.*?</pre>)", re.S)


def _md_escape(text):
    return re.sub(r"([\\\[\]*_`<>])", r"\\\1", text)


def _rewrite_obsidian(source, path, post_dir):
    """Turn ![[embeds]] into Markdown images and [[links]] into plain text,
    outside fenced code. Returns (markdown, embedded image file names)."""
    lines, images, fence = [], [], None

    def embed(match):
        target = match.group(1).split("|", 1)[0].strip()
        name = target.replace("\\", "/").rsplit("/", 1)[-1]
        if not name or not (post_dir / name).is_file():
            raise ContentError(path, f"embedded image not found in the post folder: {target}")
        if name not in images:
            images.append(name)
        return f"![{_md_escape(name.rsplit('.', 1)[0])}](<{IMAGE_SCHEME}{name}>)"

    for line in source.split("\n"):
        stripped = line.strip()
        if fence:
            if stripped.startswith(fence) and set(stripped) == {fence[0]}:
                fence = None
            lines.append(line)
            continue
        opening = FENCE_OPEN_RE.match(line)
        if opening:
            fence = opening.group(1)
            lines.append(line)
            continue
        line = EMBED_RE.sub(embed, line)
        line = WIKILINK_RE.sub(lambda m: m.group(1).split("|", 1)[-1].strip(), line)
        lines.append(line)
    return "\n".join(lines), images


def _trim_block(content):
    lines = content.rstrip("\n").split("\n")
    if len(lines) <= TRIM_LIMIT:
        return content
    hidden = len(lines) - TRIM_HEAD - TRIM_TAIL
    kept = lines[:TRIM_HEAD] + [f"[... {hidden} lines trimmed ...]"] + lines[-TRIM_TAIL:]
    return "\n".join(kept) + "\n"


def _walk(tokens):
    for tok in tokens:
        yield tok
        if tok.children:
            yield from _walk(tok.children)


def _highlight(code, lang, _attrs):
    name = HIGHLIGHT_LANGS.get((lang or "").strip().lower())
    if not name:
        return ""
    lexer = get_lexer_by_name(name, stripnl=False, ensurenl=False)
    return pygments_highlight(code, lexer, _HL_FORMATTER)


def _heading_slug(text):
    slug = re.sub(r"[^\w\s-]", "", text.lower())
    slug = re.sub(r"[\s_]+", "-", slug).strip("-")
    return re.sub(r"-{2,}", "-", slug) or "section"


def _plain_text(inline):
    return "".join(child.content for child in (inline.children or []) if child.type in ("text", "code_inline"))


def render_post_markdown(source, path, post_dir):
    """Return (html with IMAGE_SCHEME placeholders, embedded image names, table of contents)."""
    markdown, images = _rewrite_obsidian(source, path, post_dir)
    sizes = {}
    for name in images:
        if not name.lower().endswith(POST_IMAGE_SUFFIXES):
            raise ContentError(path, f"post images must be PNG, SVG or WebP: {name}")
        try:
            sizes[name] = _image_size(post_dir / name, path)
        except ContentError:
            sizes[name] = None  # still shown, just without width/height
    md = MarkdownIt("commonmark", {"html": False, "breaks": True, "highlight": _highlight}).enable(["table", "strikethrough"])
    tokens = md.parse(markdown)
    toc, used_ids = [], set()
    for index, tok in enumerate(tokens):
        if tok.type == "heading_open":
            text = _plain_text(tokens[index + 1])
            base = slug = _heading_slug(text)
            n = 1
            while slug in used_ids:
                n += 1
                slug = f"{base}-{n}"
            used_ids.add(slug)
            tok.attrSet("id", slug)
            if tok.tag in ("h2", "h3"):
                toc.append((tok.tag, slug, text))
    for tok in _walk(tokens):
        if tok.type == "image" and str(tok.attrGet("src") or "").startswith(IMAGE_SCHEME):
            name = unquote(str(tok.attrGet("src"))[len(IMAGE_SCHEME):])
            if sizes[name]:
                tok.attrSet("width", str(sizes[name][0]))
                tok.attrSet("height", str(sizes[name][1]))
            tok.attrSet("loading", "lazy")
            tok.attrSet("decoding", "async")
        if tok.type == "fence":
            info = tok.info.strip().split()[0].lower() if tok.info.strip() else ""
            if info in TRIMMABLE_INFO:
                tok.content = _trim_block(tok.content)
        elif tok.type == "image" and not str(tok.attrGet("src") or "").startswith(IMAGE_SCHEME):
            raise ContentError(path, "only embedded images (![[file.png]]) from the post folder are allowed")
    rendered = md.renderer.render(tokens, md.options, {})
    rendered = "".join(
        part if part.startswith("<pre") else SUP_RE.sub(r"<sup>\1</sup>", part) for part in PRE_RE.split(rendered)
    )
    return rendered, images, (toc if len(toc) >= TOC_MIN_HEADINGS else [])


def _reading_minutes(source):
    """Words outside fenced code blocks, at WORDS_PER_MINUTE, rounded up, at least 1."""
    words, fence = 0, None
    for line in source.split("\n"):
        stripped = line.strip()
        if fence:
            if stripped.startswith(fence) and set(stripped) == {fence[0]}:
                fence = None
            continue
        opening = FENCE_OPEN_RE.match(line)
        if opening:
            fence = opening.group(1)
            continue
        words += len(line.split())
    return max(1, -(-words // WORDS_PER_MINUTE))


def _validate_writing(raw, posts_root, images_root):
    items = []
    for i, w in enumerate(_list(_req(raw, "writing", "content"), "writing", True)):
        p = f"writing[{i}]"
        _obj(w, p)
        post_lang = _req(w, "postLang", p)
        if post_lang not in LANGS:
            raise ContentError(f"{p}.postLang", "must be 'en' or 'ko'")
        topic = _text(_req(w, "topic", p), f"{p}.topic")
        item = {
            "title": _text(_req(w, "title", p), f"{p}.title"),
            "desc": _text(_req(w, "desc", p), f"{p}.desc"),
            "topic": topic,
            "topic_key": _heading_slug(topic["en"]),
            "post_lang": post_lang,
            "url": _url(_req(w, "url", p), f"{p}.url"),
            "slug": None,
            "date": None if w.get("date") is None else _date(w["date"], f"{p}.date"),
            "minutes": None,
            "og_image": _og_image(w, p, images_root),
        }
        if item["og_image"] and "slug" not in w:
            raise ContentError(f"{p}.ogImage", "needs a slug: only a published post has a page to preview")
        if "slug" in w:
            slug = w["slug"]
            if not isinstance(slug, str) or not ID_RE.match(slug):
                raise ContentError(f"{p}.slug", "must be a lowercase slug such as 'notepad-memory'")
            post_dir = posts_root / slug
            source = post_dir / "index.md"
            if not source.is_file():
                raise ContentError(f"{p}.slug", f"missing posts/{slug}/index.md")
            text = source.read_text(encoding="utf-8")
            body, images, toc = render_post_markdown(text, f"{p}.slug", post_dir)
            item.update(
                slug=slug, source=text, body=body, images=images, post_dir=post_dir, toc=toc, minutes=_reading_minutes(text)
            )
        items.append(item)
    return items


def _validate_capabilities(raw):
    cards = []
    for i, c in enumerate(_list(_req(raw, "capabilities", "content"), "capabilities")):
        p = f"capabilities[{i}]"
        _obj(c, p)
        tags = [_text(t, f"{p}.tags[{j}]") for j, t in enumerate(_list(_req(c, "tags", p), f"{p}.tags"))]
        cards.append((_text(_req(c, "heading", p), f"{p}.heading"), tags))
    return cards


def _validate_about(raw):
    """Optional about page: a title, an optional lede, and sections of items."""
    if raw.get("about") is None:
        return None
    p = "about"
    about = _obj(raw["about"], p)
    title = _text(_req(about, "title", p), f"{p}.title")
    lede = _optional_text(about, "lede", p)
    sections = []
    for i, sec in enumerate(_list(_req(about, "sections", p), f"{p}.sections")):
        sp = f"{p}.sections[{i}]"
        _obj(sec, sp)
        heading = _text(_req(sec, "heading", sp), f"{sp}.heading")
        layout = sec.get("layout", "cards")
        if layout not in ABOUT_LAYOUTS:
            raise ContentError(f"{sp}.layout", "must be 'cards' or 'timeline'")
        items = []
        for j, item in enumerate(_list(_req(sec, "items", sp), f"{sp}.items")):
            ip = f"{sp}.items[{j}]"
            _obj(item, ip)
            items.append(
                {
                    "label": _optional_text(item, "label", ip),
                    "title": _text(_req(item, "title", ip), f"{ip}.title"),
                    "text": _text(_req(item, "text", ip), f"{ip}.text"),
                }
            )
        sections.append({"heading": heading, "layout": layout, "items": items})
    return {"title": title, "lede": lede, "sections": sections}


def _validate_resume(raw):
    """Optional résumé: a summary and achievement bullets; the rest comes from the site content."""
    if raw.get("resume") is None:
        return None
    p = "resume"
    resume = _obj(raw["resume"], p)
    summary = _text(_req(resume, "summary", p), f"{p}.summary")
    achievements = [
        _text(a, f"{p}.achievements[{i}]") for i, a in enumerate(_list(_req(resume, "achievements", p), f"{p}.achievements"))
    ]
    return {"summary": summary, "achievements": achievements}


def _validate_background(raw):
    items = []
    for i, b in enumerate(_list(_req(raw, "background", "content"), "background")):
        p = f"background[{i}]"
        _obj(b, p)
        items.append(
            {
                "date": _text(_req(b, "date", p), f"{p}.date"),
                "title": _text(_req(b, "title", p), f"{p}.title"),
                "desc": _optional_text(b, "desc", p),
            }
        )
    return items


def load_content(content_file: Path) -> dict:
    try:
        raw = json.loads(Path(content_file).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ContentError("content", f"invalid JSON: {exc}") from exc
    _obj(raw, "content")
    site = _validate_site(raw)
    filters = _validate_filters(raw)
    profile = _validate_profile(raw)
    filter_keys = {key for key, _ in filters}
    writing = _validate_writing(raw, Path(content_file).parent / "posts", Path(content_file).parent / "images")
    published = {w["slug"] for w in writing if w["slug"]}
    seen_ids: set[str] = set()
    projects = [
        _validate_project(proj, i, filter_keys, seen_ids, Path(content_file).parent / "images", published)
        for i, proj in enumerate(_list(_req(raw, "projects", "content"), "projects"))
    ]
    limit = site["writing_on_home"]
    return {
        "writing_index": limit is not None and limit < len(writing),
        "has_feed": any(w["date"] for w in writing),
        "site": site,
        "filters": filters,
        "profile": profile,
        "projects": projects,
        "writing": writing,
        "capabilities": _validate_capabilities(raw),
        "background": _validate_background(raw),
        "about": _validate_about(raw),
        "resume": _validate_resume(raw),
    }


# ---------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------


def esc(value: str) -> str:
    return html.escape(value, quote=True)


def page_rel(lang: str, rel: str) -> str:
    """Path of a page in a language tree, e.g. ('ko', 'projects/x.html')."""
    return rel if lang == "en" else f"ko/{rel}"


class Ctx:
    """Rendering context for one output page."""

    def __init__(self, content, lang, rel, rooted=False):
        self.c = content
        self.site = content["site"]
        self.lang = lang
        self.rel = rel
        self.rooted = rooted
        self.ui = UI[lang]

    def t(self, text):
        return esc(text[self.lang])

    def href(self, target_rel):
        """Link from this page to another output file."""
        if self.rooted:
            if target_rel.endswith("index.html"):
                return "/" + target_rel[: -len("index.html")]
            return "/" + target_rel
        start = posixpath.dirname(self.rel) or "."
        return posixpath.relpath(target_rel, start)

    def asset(self, name):
        """Link to a static file, versioned by its content so browsers never pair new HTML with an old cached copy."""
        version = self.c.get("asset_versions", {}).get(name)
        return self.href(name) + (f"?v={version}" if version else "")

    def abs_url(self, rel):
        if rel.endswith("index.html"):
            rel = rel[: -len("index.html")]
        return f"{self.site['url']}/{rel}"


def person_data(site, lang):
    """The site owner for search engines: name and public profiles, never the email address."""
    return {
        "@type": "Person",
        "name": site["name"][lang],
        "url": f"{site['url']}/",
        "sameAs": [url for url in (site["github"], site["linkedin"]) if url],
    }


def structured_data(data):
    """A schema.org block for search engines. <, > and & are escaped so that no text can end the script element."""
    if data is None:
        return ""
    text = json.dumps({"@context": "https://schema.org", **data}, ensure_ascii=False)
    for ch in "<>&":
        text = text.replace(ch, f"\\u{ord(ch):04x}")
    return f'  <script type="application/ld+json">{text}</script>\n'


def head(ctx, title, description, en_rel, ko_rel, og_type="website", indexable=True, og_image=None, data=None):
    url = ctx.abs_url(ctx.rel)
    og = og_image or DEFAULT_OG
    feed = ""
    if ctx.c.get("has_feed"):
        feed = f'  <link rel="alternate" type="application/atom+xml" title="{esc(FEED_TITLE)}" href="{ctx.href("feed.xml")}" />\n'
    og_url = f"{ctx.site['url']}/images/{og['src']}" if og["src"] else f"{ctx.site['url']}/og.png"
    other_locale = UI["ko" if ctx.lang == "en" else "en"]["og_locale"]
    location = ""
    if indexable:
        location = f'  <link rel="canonical" href="{esc(url)}" />\n'
        if en_rel and ko_rel:
            location += (
                f'  <link rel="alternate" hreflang="en" href="{esc(ctx.abs_url(en_rel))}" />\n'
                f'  <link rel="alternate" hreflang="ko" href="{esc(ctx.abs_url(ko_rel))}" />\n'
                f'  <link rel="alternate" hreflang="x-default" href="{esc(ctx.abs_url(en_rel))}" />\n'
            )
        location += f'  <meta property="og:url" content="{esc(url)}" />\n'
    else:
        location = '  <meta name="robots" content="noindex" />\n'
    return f"""<!DOCTYPE html>
<html lang="{ctx.lang}">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <script>{THEME_SCRIPT}</script>
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}" />
{location}  <meta property="og:title" content="{esc(title)}" />
  <meta property="og:description" content="{esc(description)}" />
  <meta property="og:type" content="{og_type}" />
  <meta property="og:image" content="{esc(og_url)}" />
  <meta property="og:image:width" content="{og['width']}" />
  <meta property="og:image:height" content="{og['height']}" />
  <meta property="og:locale" content="{ctx.ui['og_locale']}" />
  <meta property="og:locale:alternate" content="{other_locale}" />
  <meta property="og:site_name" content="DeceptiveRat" />
  <meta name="twitter:card" content="summary_large_image" />
  <link rel="icon" type="image/svg+xml" href="{ctx.href('favicon.svg')}" />
{feed}  <link rel="stylesheet" href="{ctx.asset('style.css')}" />
  <script src="{ctx.asset('site.js')}" defer></script>
{structured_data(data)}</head>
"""


def skip_link(ctx):
    """First link on pages with a sidebar, so keyboard users can go straight to the page's own content."""
    return f'  <a class="skip-link" href="#{MAIN_ID}">{esc(ctx.ui["skip"])}</a>'


def handle_actions(ctx, counterpart_rel):
    other = "ko" if ctx.lang == "en" else "en"
    return f"""          <div class="handle-actions">
            <a class="icon-btn lang-switch" data-lang-switch href="{ctx.href(counterpart_rel)}" hreflang="{other}" lang="{other}" aria-label="{esc(ctx.ui['lang_switch_aria'])}">{esc(ctx.ui['lang_switch'])}</a>
            <button id="theme-toggle" class="icon-btn js-only" type="button" aria-label="{esc(ctx.ui['theme_aria'])}"><span class="when-dark">LIGHT</span><span class="when-light">DARK</span></button>
          </div>"""


def contact_links(ctx, cv_exists, extra=""):
    site = ctx.site
    github_label = "github" + urlsplit(site["github"]).path.rstrip("/") + " ↗"
    parts = [extra] if extra else []
    parts.append(
        f'<a href="{esc(site["github"])}" target="_blank" rel="noopener noreferrer" class="action-btn primary">{esc(github_label)}</a>'
    )
    if site["linkedin"]:
        parts.append(
            f'<a href="{esc(site["linkedin"])}" target="_blank" rel="noopener noreferrer" class="action-btn">{esc(ctx.ui["linkedin"])}</a>'
        )
    if cv_exists:
        parts.append(f'<a href="{ctx.href("cv.pdf")}" target="_blank" rel="noopener" class="action-btn">{esc(ctx.ui["cv"])}</a>')
    parts.append(
        f'<button id="copy-email" type="button" class="action-btn js-only" data-u="{esc(site["email_user"])}" '
        f'data-d="{esc(site["email_domain"])}" data-copied="{esc(ctx.ui["copied"])}">{esc(ctx.ui["copy_email"])}</button>'
    )
    joined = "\n          ".join(parts)
    return f"""      <div class="sidebar-bottom">
        <div class="contact-links">
          {joined}
        </div>
      </div>"""


def page_links(ctx):
    """(label, href) for the optional standalone pages (about, résumé), in the page language."""
    links = []
    if ctx.c.get("about"):
        links.append((ctx.t(ctx.c["about"]["title"]), ctx.href(page_rel(ctx.lang, "about.html"))))
    if ctx.c.get("resume"):
        links.append((esc(ctx.ui["resume"]), ctx.href(page_rel(ctx.lang, "resume.html"))))
    return links


def footer(ctx):
    extra = "".join(f' · <a href="{href}" class="footer-link">{label}</a>' for label, href in page_links(ctx))
    return f"""      <footer class="site-footer">
        <span>{esc(ctx.site['handle'])}{extra}</span>
        <span>{esc(ctx.ui['footer'])}</span>
      </footer>"""


def tags_html(ctx, tags):
    return "".join(f"<span>{ctx.t(tag)}</span>" for tag in tags)


def post_meta(ctx, w):
    """Date and reading time for a writing entry, when known."""
    parts = []
    if w["date"]:
        parts.append(f'<time class="post-date" datetime="{w["date"]}">{w["date"].replace("-", ".")}</time>')
    if w["minutes"]:
        parts.append(f'<span class="read-time" data-minutes="{w["minutes"]}">{esc(ctx.ui["min_read"].format(n=w["minutes"]))}</span>')
    return "".join(parts)


def writing_item(ctx, w):
    if w["slug"]:
        href = ctx.href(page_rel(ctx.lang, f"writing/{w['slug']}.html"))
        link = f'<a class="writing-link" href="{href}">{ctx.t(w["title"])} →</a>'
    else:
        link = f'<a class="writing-link" href="{esc(w["url"])}" target="_blank" rel="noopener noreferrer">{ctx.t(w["title"])} ↗</a>'
    return f"""<li class="writing-item" data-categories="{esc(w['topic_key'])}">
            <div class="writing-top"><span class="card-domain">{ctx.t(w['topic'])}</span><span class="post-lang">{esc(ctx.ui['post_lang'][w['post_lang']])}</span>{post_meta(ctx, w)}</div>
            {link}
            <p class="writing-desc">{ctx.t(w['desc'])}</p>
          </li>"""


def metric_tiles(ctx, metrics):
    if not metrics:
        return ""
    items = "".join(
        f'<li class="metric"><span class="metric-value">{ctx.t(value)}</span><span class="metric-label">{ctx.t(label)}</span></li>'
        for label, value in metrics
    )
    return f'<ul class="metrics">{items}</ul>'


def contribution_box(ctx, contribution):
    if not contribution:
        return ""

    def column(side, heading, items):
        lis = "".join(f'<li class="contribution-item">{ctx.t(t)}</li>' for t in items)
        return f'<div class="contribution-col {side}"><h2 class="contribution-heading">{esc(heading)}</h2><ul>{lis}</ul></div>'

    columns = column("mine", ctx.ui["contribution_mine"], contribution["mine"])
    if contribution["team"]:
        columns += column("team", ctx.ui["contribution_team"], contribution["team"])
    return f'<div class="contribution" role="group" aria-label="{esc(ctx.ui["contribution_aria"])}">{columns}</div>'


def status_label(ctx, project):
    if project["status_label"]:
        return ctx.t(project["status_label"])
    return esc(ctx.ui["status"][project["status"]])


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------


def render_index(content, lang, cv_exists):
    rel = page_rel(lang, "index.html")
    ctx = Ctx(content, lang, rel)
    site, ui = ctx.site, ctx.ui
    name = site["name"][lang]
    counterpart = page_rel("ko" if lang == "en" else "en", "index.html")

    meta_rows = "".join(f"<dt>{ctx.t(label)}</dt><dd>{ctx.t(value)}</dd>" for label, value in site["meta"])
    nav = "\n".join(
        f'          <a href="#{sid}" class="nav-link{" active" if i == 0 else ""}" data-section="{sid}">'
        f'<span class="nav-idx">{i + 1:02d}</span> {esc(ui["nav"][i])}</a>'
        for i, sid in enumerate(SECTION_IDS)
    ) + "".join(
        f'\n          <a href="{href}" class="nav-link page-link"><span class="nav-idx">→</span> {label}</a>'
        for label, href in page_links(ctx)
    )

    def section_header(i, extra="", heading=None, css="section-header"):
        title = heading if heading is not None else f"<h2>{esc(ui['titles'][i])}</h2>"
        return f'<div class="{css}"><span class="section-code">{esc(ui["codes"][i])}</span>{title}{extra}</div>'

    intro = f'<p class="intro">{ctx.t(site["intro"])}</p>' if site["intro"] else ""
    if site["tagline"]:
        profile_header = section_header(0, heading=f'<h2 class="hero-title">{ctx.t(site["tagline"])}</h2>', css="section-header hero-header")
    else:
        profile_header = section_header(0)
    highlights = ""
    if site["highlights"]:
        highlights = (
            '<ul class="highlights">'
            + "".join(
                f'<li class="highlight"><span class="highlight-value">{ctx.t(value)}</span>'
                f'<span class="highlight-label">{ctx.t(label)}</span></li>'
                for label, value in site["highlights"]
            )
            + "</ul>"
        )
    profile_rows = []
    for row in content["profile"]:
        chips = " ".join(f"<code>{esc(chip)}</code>" for chip in row["chips"])
        text = ctx.t(row["text"]) if row["text"] else ""
        value = " ".join(part for part in (chips, text) if part)
        profile_rows.append(f'<div class="spec-row"><dt>{ctx.t(row["label"])}</dt><dd>{value}</dd></div>')

    filter_buttons = [
        f'<button class="filter-btn active" type="button" data-filter="all" aria-pressed="true">{esc(ui["filter_all"])}</button>'
    ] + [
        f'<button class="filter-btn" type="button" data-filter="{key}" aria-pressed="false">{ctx.t(label)}</button>'
        for key, label in content["filters"]
    ]
    filter_bar = (
        f'<div class="filter-bar js-only" role="group" aria-label="{esc(ui["filter_aria"])}">' + "".join(filter_buttons) + "</div>"
    )

    def card(proj):
        detail = ctx.href(page_rel(lang, f"projects/{proj['id']}.html"))
        if proj["card_link"]:
            label, url, slug = proj["card_link"]
            if slug:
                right = f'<a href="{ctx.href(page_rel(lang, f"writing/{slug}.html"))}" class="repo-link">{ctx.t(label)} →</a>'
            else:
                right = f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer" class="repo-link">{ctx.t(label)} ↗</a>'
        elif proj["card_note"]:
            right = f'<span class="footer-note">{ctx.t(proj["card_note"])}</span>'
        else:
            right = ""
        thumb = ""
        if proj["featured"] and proj["image"]:
            img = proj["image"]["thumb"] or proj["image"]
            thumb = (
                f'<div class="card-media"><img class="card-thumb" src="{esc(ctx.href("images/" + img["src"]))}" alt="" '
                f'width="{img["width"]}" height="{img["height"]}" loading="lazy" decoding="async" /></div>'
            )
        css = "project-card featured" if proj["featured"] else "project-card"
        return f"""<article class="{css}" data-categories="{esc(' '.join(proj['categories']))}">
            {thumb}<div class="card-top"><span class="card-domain">{ctx.t(proj['domain'])}</span><span class="status-badge {proj['status']}">{status_label(ctx, proj)}</span></div>
            <h3><a href="{detail}" class="title-link">{ctx.t(proj['title'])}</a></h3>
            <p class="card-summary">{ctx.t(proj['summary'])}</p>
            <div class="tag-list">{tags_html(ctx, proj['tags'])}</div>
            <div class="card-footer split-footer"><a href="{detail}" class="card-link">{esc(ui['details'])}</a>{right}</div>
          </article>"""

    featured_cards = "".join(card(p) for p in content["projects"] if p["featured"])
    other_cards = "".join(card(p) for p in content["projects"] if not p["featured"])
    project_grids = (f'<div class="projects-grid featured-grid">{featured_cards}</div>\n        ' if featured_cards else "") + (
        f'<div class="projects-grid">{other_cards}</div>' if other_cards else ""
    )

    shown = content["writing"][: site["writing_on_home"]] if content["writing_index"] else content["writing"]
    writing = "".join(writing_item(ctx, w) for w in shown)
    all_writing = ""
    if content["writing_index"]:
        all_writing = (
            f'\n        <a class="all-writing-link" href="{ctx.href(page_rel(lang, "writing.html"))}">'
            f'{esc(ui["all_writing_count"].format(n=len(content["writing"])))}</a>'
        )

    capabilities = "".join(
        f'<div class="stack-card"><h3>{ctx.t(heading)}</h3><div class="tag-list">{tags_html(ctx, tags)}</div></div>'
        for heading, tags in content["capabilities"]
    )

    timeline = "".join(
        f"""<div class="timeline-item">
            <div class="timeline-date">{ctx.t(b['date'])}</div>
            <div class="timeline-body"><h3>{ctx.t(b['title'])}</h3>{f'<p class="timeline-desc">{ctx.t(b["desc"])}</p>' if b['desc'] else ''}</div>
          </div>"""
        for b in content["background"]
    )

    writing_section = ""
    if content["writing"]:
        writing_section = f"""
      <section id="writing" class="section">
        {section_header(2)}
        <ul class="writing-list">{writing}</ul>{all_writing}
      </section>"""

    page = head(
        ctx,
        f"DeceptiveRat — {name}",
        site["description"][lang],
        page_rel("en", "index.html"),
        page_rel("ko", "index.html"),
        data={**person_data(site, lang), "description": site["description"][lang]},
    )
    page += f"""<body>
{skip_link(ctx)}
  <div class="layout">
    <aside class="sidebar" aria-label="Profile">
      <div class="sidebar-top">
        <div class="handle-row">
          <span class="handle">{esc(site['handle'])}</span>
{handle_actions(ctx, counterpart)}
        </div>
        <h1 class="name">{esc(name)}</h1>
        <p class="role">{ctx.t(site['role'])}</p>
        <dl class="side-meta">{meta_rows}</dl>
        <nav class="side-nav" aria-label="{esc(ui['nav_aria'])}">
{nav}
        </nav>
      </div>
{contact_links(ctx, cv_exists)}
    </aside>

    <main class="content" id="{MAIN_ID}">
      <section id="profile" class="section{' hero' if site['tagline'] else ''}">
        {profile_header}
        {intro}
        {highlights}
        <dl class="spec-table">{''.join(profile_rows)}</dl>
      </section>

      <section id="projects" class="section">
        {section_header(1, filter_bar)}
        {project_grids}
      </section>
{writing_section}
      <section id="capabilities" class="section">
        {section_header(3)}
        <div class="stack-grid">{capabilities}</div>
      </section>

      <section id="background" class="section">
        {section_header(4)}
        <div class="timeline">{timeline}</div>
      </section>

{footer(ctx)}
    </main>
  </div>
</body>
</html>
"""
    return rel, page


def render_project(content, lang, index, cv_exists):
    projects = content["projects"]
    proj = projects[index]
    rel = page_rel(lang, f"projects/{proj['id']}.html")
    ctx = Ctx(content, lang, rel)
    ui = ctx.ui
    title = proj["title"][lang]
    counterpart = page_rel("ko" if lang == "en" else "en", f"projects/{proj['id']}.html")
    home = page_rel(lang, "index.html")

    nav = "\n".join(
        f'          <a href="{ctx.href(page_rel(lang, f"projects/{p["id"]}.html"))}" class="nav-link{" active" if i == index else ""}">'
        f'<span class="nav-idx">{i + 1:02d}</span> {ctx.t(p["title"])}</a>'
        for i, p in enumerate(projects)
    )
    meta = "".join(f'<div class="spec-row"><dt>{ctx.t(k)}</dt><dd>{ctx.t(v)}</dd></div>' for k, v in proj["meta"])
    figure = ""
    if proj["image"]:
        img = proj["image"]
        caption = f"<figcaption>{ctx.t(img['caption'])}</figcaption>" if img["caption"] else ""
        src = esc(ctx.href("images/" + img["src"]))
        figure = (
            f'<figure class="project-figure"><a href="{src}" target="_blank" rel="noopener"><img src="{src}" alt="{ctx.t(img["alt"])}" '
            f'width="{img["width"]}" height="{img["height"]}" loading="lazy" decoding="async" /></a>{caption}</figure>'
        )
    links = ""
    if proj["links"]:
        links = (
            '<div class="detail-links">'
            + "".join(
                f'<a href="{ctx.href(page_rel(lang, f"writing/{slug}.html"))}" class="action-btn primary detail-link-btn">{ctx.t(label)} →</a>'
                if slug
                else f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer" class="action-btn primary detail-link-btn">{ctx.t(label)} ↗</a>'
                for label, url, slug in proj["links"]
            )
            + "</div>"
        )
    sections = "".join(
        f'<section class="detail-section"><h2>{ctx.t(heading)}</h2><ul class="detail-bullets">'
        + "".join(f"<li>{ctx.t(b)}</li>" for b in bullets)
        + "</ul></section>"
        for heading, bullets in proj["sections"]
    )
    prev_link = "<span></span>"
    next_link = ""
    if index > 0:
        prev = projects[index - 1]
        prev_link = f'<a class="pager-link" href="{ctx.href(page_rel(lang, f"projects/{prev["id"]}.html"))}">← {ctx.t(prev["title"])}</a>'
    if index < len(projects) - 1:
        nxt = projects[index + 1]
        next_link = f'<a class="pager-link" href="{ctx.href(page_rel(lang, f"projects/{nxt["id"]}.html"))}">{ctx.t(nxt["title"])} →</a>'

    all_projects = f'<a href="{ctx.href(home)}#projects" class="action-btn">{esc(ui["all_projects"])}</a>'
    page = head(
        ctx,
        f"{title} — DeceptiveRat",
        proj["subtitle"][lang],
        page_rel("en", f"projects/{proj['id']}.html"),
        page_rel("ko", f"projects/{proj['id']}.html"),
        og_type="article",
        og_image=proj["og_image"],
    )
    page += f"""<body>
{skip_link(ctx)}
  <div class="layout">
    <aside class="sidebar" aria-label="{esc(ui['projects_aria'])}">
      <div class="sidebar-top">
        <div class="handle-row">
          <a href="{ctx.href(home)}" class="handle">← {esc(ctx.site['handle'])}</a>
{handle_actions(ctx, counterpart)}
        </div>
        <p class="side-section-label">{esc(ui['projects_label'])}</p>
        <nav class="side-nav" aria-label="{esc(ui['projects_aria'])}">
{nav}
        </nav>
      </div>
{contact_links(ctx, cv_exists, all_projects)}
    </aside>

    <main class="content" id="{MAIN_ID}">
      <article class="detail-article">
        <header class="detail-header">
          <div class="detail-top-row"><span class="section-code">{ctx.t(proj['detail_domain'])}</span><span class="status-badge {proj['status']}">{status_label(ctx, proj)}</span></div>
          <h1 class="detail-title">{esc(title)}</h1>
          <p class="detail-subtitle">{ctx.t(proj['subtitle'])}</p>
        </header>
        {metric_tiles(ctx, proj['metrics'])}
        {figure}
        <dl class="spec-table detail-meta">{meta}</dl>
        {contribution_box(ctx, proj['contribution'])}
        {links}
        {sections}
      </article>

      <nav class="detail-pager" aria-label="{esc(ui['pager_aria'])}">{prev_link}{next_link}</nav>

{footer(ctx)}
    </main>
  </div>
</body>
</html>
"""
    return rel, page


def render_about(content, lang, cv_exists):
    about = content["about"]
    rel = page_rel(lang, "about.html")
    ctx = Ctx(content, lang, rel)
    ui = ctx.ui
    title = about["title"][lang]
    counterpart = page_rel("ko" if lang == "en" else "en", "about.html")
    home = page_rel(lang, "index.html")

    nav = "\n".join(
        f'          <a href="#about-{i + 1}" class="nav-link"><span class="nav-idx">{i + 1:02d}</span> {ctx.t(sec["heading"])}</a>'
        for i, sec in enumerate(about["sections"])
    )

    def item_html(layout, item):
        text_css = "about-text timeline-desc" if layout == "timeline" else "about-text"
        title_html = f'<h3 class="about-title">{ctx.t(item["title"])}</h3><p class="{text_css}">{ctx.t(item["text"])}</p>'
        if layout == "timeline":
            label = (
                f'<div class="about-label timeline-date">{ctx.t(item["label"])}</div>'
                if item["label"]
                else '<div class="timeline-date"></div>'
            )
            return f'<div class="about-item timeline-item">{label}<div class="timeline-body">{title_html}</div></div>'
        label = f'<span class="about-label">{ctx.t(item["label"])}</span>' if item["label"] else ""
        return f'<div class="about-item about-card">{label}{title_html}</div>'

    sections = "".join(
        f'<section class="about-section about-{sec["layout"]}" id="about-{i + 1}"><h2>{ctx.t(sec["heading"])}</h2>'
        f'<div class="{"timeline" if sec["layout"] == "timeline" else "about-grid"}">'
        + "".join(item_html(sec["layout"], item) for item in sec["items"])
        + "</div></section>"
        for i, sec in enumerate(about["sections"])
    )
    lede = f'<p class="detail-subtitle">{ctx.t(about["lede"])}</p>' if about["lede"] else ""
    page = head(
        ctx,
        f"{title} — DeceptiveRat",
        (about["lede"] or ctx.site["description"])[lang],
        page_rel("en", "about.html"),
        page_rel("ko", "about.html"),
    )
    page += f"""<body>
{skip_link(ctx)}
  <div class="layout">
    <aside class="sidebar" aria-label="{esc(title)}">
      <div class="sidebar-top">
        <div class="handle-row">
          <a href="{ctx.href(home)}" class="handle">← {esc(ctx.site['handle'])}</a>
{handle_actions(ctx, counterpart)}
        </div>
        <p class="side-section-label">{esc(title.upper())}</p>
        <nav class="side-nav" aria-label="{esc(title)}">
{nav}
        </nav>
      </div>
{contact_links(ctx, cv_exists)}
    </aside>

    <main class="content" id="{MAIN_ID}">
      <article class="detail-article about-article">
        <header class="detail-header">
          <div class="detail-top-row"><span class="section-code">{esc(ui['about_code'])}</span></div>
          <h1 class="detail-title">{esc(title)}</h1>
          {lede}
        </header>
        {sections}
      </article>

{footer(ctx)}
    </main>
  </div>
</body>
</html>
"""
    return rel, page


def render_resume(content, lang):
    resume = content["resume"]
    rel = page_rel(lang, "resume.html")
    ctx = Ctx(content, lang, rel)
    site, ui = ctx.site, ctx.ui
    name = site["name"][lang]
    counterpart = page_rel("ko" if lang == "en" else "en", "resume.html")
    home = page_rel(lang, "index.html")
    titles = ui["resume_sections"]

    github_label = urlsplit(site["github"]).netloc + urlsplit(site["github"]).path.rstrip("/")
    contact = [ctx.t(value) for _, value in site["meta"]]
    contact.append(f'<a href="{esc(site["github"])}">{esc(github_label)}</a>')
    if site["linkedin"]:
        contact.append(f'<a href="{esc(site["linkedin"])}">LinkedIn</a>')
    contact.append(f'<a href="{esc(site["url"])}/">{esc(urlsplit(site["url"]).netloc)}</a>')
    contact_html = "".join(f"<li>{item}</li>" for item in contact) + (
        f'<li class="js-only"><a href="#" class="resume-email" data-email data-u="{esc(site["email_user"])}" '
        f'data-d="{esc(site["email_domain"])}">{esc(ui["email"])}</a></li>'
    )

    def section(i, body):
        return f'<section class="resume-section"><h2>{esc(titles[i])}</h2>{body}</section>'

    achievements = "".join(f'<li class="resume-achievement">{ctx.t(a)}</li>' for a in resume["achievements"])
    experience = "".join(
        f'<div class="resume-entry"><div class="resume-date">{ctx.t(b["date"])}</div><div class="resume-entry-body">'
        f'<h3 class="resume-entry-title">{ctx.t(b["title"])}</h3>'
        + (f'<p class="resume-entry-desc">{ctx.t(b["desc"])}</p>' if b["desc"] else "")
        + "</div></div>"
        for b in content["background"]
    )
    projects = "".join(
        f'<li class="resume-item"><a class="resume-project" href="{ctx.href(page_rel(lang, f"projects/{p["id"]}.html"))}">{ctx.t(p["title"])}</a>'
        f'<span class="resume-item-desc">{ctx.t(p["summary"])}</span></li>'
        for p in content["projects"]
    )
    skills = "".join(
        f'<div class="resume-row"><span class="resume-skill-heading">{ctx.t(heading)}</span>'
        f'<span class="resume-row-value">{" · ".join(ctx.t(t) for t in tags)}</span></div>'
        for heading, tags in content["capabilities"]
    )
    extra = "".join(
        f'<div class="resume-row"><span class="resume-extra-label">{ctx.t(row["label"])}</span>'
        f'<span class="resume-row-value">{", ".join([esc(c) for c in row["chips"]] + ([ctx.t(row["text"])] if row["text"] else []))}</span></div>'
        for row in content["profile"]
    )
    body = (
        section(0, f'<p class="resume-summary">{ctx.t(resume["summary"])}</p>')
        + section(1, f'<ul class="resume-list">{achievements}</ul>')
        + section(2, experience)
        + section(3, f'<ul class="resume-projects">{projects}</ul>')
        + section(4, skills)
        + section(5, extra)
    )
    page = head(
        ctx,
        f"{name} — {ui['resume']}",
        resume["summary"][lang],
        page_rel("en", "resume.html"),
        page_rel("ko", "resume.html"),
    )
    page += f"""<body class="resume-page">
  <div class="resume-bar">
    <a href="{ctx.href(home)}" class="handle">← {esc(site['handle'])}</a>
    <div class="resume-actions">
      <button type="button" class="icon-btn js-only" data-print>{esc(ui['print'])}</button>
{handle_actions(ctx, counterpart)}
    </div>
  </div>
  <main class="resume">
    <header class="resume-header">
      <h1 class="resume-name">{esc(name)}</h1>
      <p class="resume-role">{ctx.t(site['role'])}</p>
      <ul class="resume-contact">{contact_html}</ul>
    </header>
    {body}
{footer(ctx)}
  </main>
</body>
</html>
"""
    return rel, page


def render_writing_index(content, lang, cv_exists):
    rel = page_rel(lang, "writing.html")
    ctx = Ctx(content, lang, rel)
    ui = ctx.ui
    counterpart = page_rel("ko" if lang == "en" else "en", "writing.html")
    home = page_rel(lang, "index.html")
    published = [w for w in content["writing"] if w["slug"]]
    nav = "\n".join(
        f'          <a href="{ctx.href(page_rel(lang, f"writing/{p["slug"]}.html"))}" class="nav-link">'
        f'<span class="nav-idx">{i + 1:02d}</span> {ctx.t(p["title"])}</a>'
        for i, p in enumerate(published)
    )
    topics = {}
    for w in content["writing"]:
        topics.setdefault(w["topic_key"], w["topic"])
    buttons = [
        f'<button class="filter-btn active" type="button" data-filter="all" aria-pressed="true">{esc(ui["filter_all"])}</button>'
    ] + [
        f'<button class="filter-btn" type="button" data-filter="{esc(key)}" aria-pressed="false">{ctx.t(topic)}</button>'
        for key, topic in topics.items()
    ]
    filter_bar = f'<div class="filter-bar js-only" role="group" aria-label="{esc(ui["writing_filter_aria"])}">' + "".join(buttons) + "</div>"
    items = "".join(writing_item(ctx, w) for w in content["writing"])
    title = ui["titles"][2]
    page = head(
        ctx,
        f"{title} — DeceptiveRat",
        ui["writing_count"].format(n=len(content["writing"])),
        page_rel("en", "writing.html"),
        page_rel("ko", "writing.html"),
    )
    page += f"""<body>
{skip_link(ctx)}
  <div class="layout">
    <aside class="sidebar" aria-label="{esc(ui['writing_label'])}">
      <div class="sidebar-top">
        <div class="handle-row">
          <a href="{ctx.href(home)}" class="handle">← {esc(ctx.site['handle'])}</a>
{handle_actions(ctx, counterpart)}
        </div>
        <p class="side-section-label">{esc(ui['writing_label'])}</p>
        <nav class="side-nav" aria-label="{esc(ui['writing_label'])}">
{nav}
        </nav>
      </div>
{contact_links(ctx, cv_exists)}
    </aside>

    <main class="content" id="{MAIN_ID}">
      <section class="writing-index">
        <header class="detail-header">
          <div class="detail-top-row"><span class="section-code">{esc(ui['codes'][2])}</span></div>
          <h1 class="detail-title">{esc(title)}</h1>
          <p class="detail-subtitle">{esc(ui['writing_count'].format(n=len(content['writing'])))}</p>
        </header>
        {filter_bar}
        <ul class="writing-list">{items}</ul>
      </section>

{footer(ctx)}
    </main>
  </div>
</body>
</html>
"""
    return rel, page


def _xml(value):
    return esc(XML_INVALID_RE.sub("", value))


def render_feed(content):
    """Atom feed of the dated writing entries, newest first; None when no entry has a date."""
    ordered = sorted((w for w in content["writing"] if w["date"]), key=lambda w: w["date"], reverse=True)
    if not ordered:
        return None
    base = content["site"]["url"]
    entries = []
    for w in ordered:
        link = f"{base}/writing/{w['slug']}.html" if w["slug"] else w["url"]
        entries.append(
            f"""  <entry>
    <title>{_xml(w['title']['en'])}</title>
    <link rel="alternate" href="{esc(link)}"/>
    <id>{esc(link)}</id>
    <updated>{w['date']}T00:00:00Z</updated>
    <summary>{_xml(w['desc']['en'])}</summary>
  </entry>"""
        )
    joined = "\n".join(entries)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>{esc(FEED_TITLE)}</title>
  <id>{esc(base)}/</id>
  <link rel="alternate" href="{esc(base)}/"/>
  <link rel="self" href="{esc(base)}/feed.xml"/>
  <updated>{ordered[0]['date']}T00:00:00Z</updated>
  <author><name>{_xml(content['site']['name']['en'])}</name></author>
{joined}
</feed>
"""


def render_404(content):
    ctx = Ctx(content, "en", "404.html", rooted=True)
    page = head(ctx, "Page not found — DeceptiveRat", "Page not found.", None, None, indexable=False)
    page += f"""<body>
  <main class="standalone">
    <span class="section-code">404</span>
    <h1>Page not found</h1>
    <p>The page you were looking for does not exist or has moved.</p>
    <p lang="ko">요청하신 페이지가 없거나 다른 곳으로 옮겨졌습니다.</p>
    <div class="contact-links">
      <a href="/" class="action-btn primary">← Home (English)</a>
      <a href="/ko/" class="action-btn" lang="ko">← 홈 (한국어)</a>
    </div>
  </main>
</body>
</html>
"""
    return "404.html", page


def render_redirect(content):
    """project.html?id=<id> was the old project URL; send visitors on."""
    ctx = Ctx(content, "en", "project.html")
    return "project.html", f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <script>{THEME_SCRIPT}{REDIRECT_SCRIPT}</script>
  <title>Redirecting — DeceptiveRat</title>
  <meta name="robots" content="noindex" />
  <link rel="stylesheet" href="{ctx.asset('style.css')}" />
</head>
<body>
  <main class="standalone">
    <p><a href="index.html#projects">Projects — DeceptiveRat</a></p>
  </main>
</body>
</html>
"""


def render_post(content, lang, post, published, cv_exists):
    slug = post["slug"]
    rel = page_rel(lang, f"writing/{slug}.html")
    ctx = Ctx(content, lang, rel)
    ui = ctx.ui
    title = post["title"][lang]
    counterpart = page_rel("ko" if lang == "en" else "en", f"writing/{slug}.html")
    home = page_rel(lang, "index.html")
    index = published.index(post)

    nav = "\n".join(
        f'          <a href="{ctx.href(page_rel(lang, f"writing/{p["slug"]}.html"))}" class="nav-link{" active" if p is post else ""}">'
        f'<span class="nav-idx">{i + 1:02d}</span> {ctx.t(p["title"])}</a>'
        for i, p in enumerate(published)
    )
    image_prefix = ctx.href(f"writing/{slug}") + "/"
    body = post["body"].replace(f'src="{IMAGE_SCHEME}', f'src="{esc(image_prefix)}')
    toc_html = ""
    if post["toc"]:
        items = "".join(
            f'<li class="toc-{tag}"><a class="toc-link" href="#{esc(anchor)}">{esc(text)}</a></li>'
            for tag, anchor, text in post["toc"]
        )
        toc_html = (
            f'<nav class="toc" aria-label="{esc(ui["contents"])}"><p class="toc-title">{esc(ui["contents"])}</p>'
            f"<ol>{items}</ol></nav>"
        )

    prev_link = "<span></span>"
    next_link = ""
    if index > 0:
        prev = published[index - 1]
        prev_link = f'<a class="pager-link" href="{ctx.href(page_rel(lang, f"writing/{prev["slug"]}.html"))}">← {ctx.t(prev["title"])}</a>'
    if index < len(published) - 1:
        nxt = published[index + 1]
        next_link = f'<a class="pager-link" href="{ctx.href(page_rel(lang, f"writing/{nxt["slug"]}.html"))}">{ctx.t(nxt["title"])} →</a>'

    back = ctx.href(page_rel(lang, "writing.html")) if content["writing_index"] else f"{ctx.href(home)}#writing"
    all_writing = f'<a href="{back}" class="action-btn all-writing-btn">{esc(ui["all_writing"])}</a>'
    data = {
        "@type": "BlogPosting",
        "headline": title,
        "description": post["desc"][lang],
        "url": ctx.abs_url(rel),
        "inLanguage": post["post_lang"],
        "author": person_data(ctx.site, lang),
    }
    if post["date"]:
        data["datePublished"] = post["date"]
    if post["og_image"]:
        data["image"] = f"{ctx.site['url']}/images/{post['og_image']['src']}"
    page = head(
        ctx,
        f"{title} — DeceptiveRat",
        post["desc"][lang],
        page_rel("en", f"writing/{slug}.html"),
        page_rel("ko", f"writing/{slug}.html"),
        og_type="article",
        og_image=post["og_image"],
        data=data,
    )
    page += f"""<body>
{skip_link(ctx)}
  <div class="layout">
    <aside class="sidebar" aria-label="{esc(ui['writing_label'])}">
      <div class="sidebar-top">
        <div class="handle-row">
          <a href="{ctx.href(home)}" class="handle">← {esc(ctx.site['handle'])}</a>
{handle_actions(ctx, counterpart)}
        </div>
        <p class="side-section-label">{esc(ui['writing_label'])}</p>
        <nav class="side-nav" aria-label="{esc(ui['writing_label'])}">
{nav}
        </nav>
      </div>
{contact_links(ctx, cv_exists, all_writing)}
    </aside>

    <main class="content" id="{MAIN_ID}">
      <article class="detail-article">
        <header class="detail-header">
          <div class="detail-top-row"><span class="section-code">{ctx.t(post['topic'])}</span><span class="post-lang">{esc(ui['post_lang'][post['post_lang']])}</span>{post_meta(ctx, post)}</div>
          <h1 class="detail-title">{esc(title)}</h1>
          <p class="detail-subtitle">{ctx.t(post['desc'])}</p>
        </header>
        <div class="detail-links post-links">
          <a href="{esc(post['url'])}" target="_blank" rel="noopener noreferrer" class="action-btn primary detail-link-btn original-link">{esc(ui['original'])}</a>
          <span class="post-note">{esc(ui['post_in'][post['post_lang']])}</span>
        </div>
        {toc_html}
        <div class="prose" lang="{post['post_lang']}">
{body}
        </div>
      </article>

      <nav class="detail-pager" aria-label="{esc(ui['writing_label'])}">{prev_link}{next_link}</nav>

{footer(ctx)}
    </main>
  </div>
</body>
</html>
"""
    return rel, page


def render_site(content, cv_exists):
    pages = []
    published = [w for w in content["writing"] if w["slug"]]
    for lang in LANGS:
        pages.append(render_index(content, lang, cv_exists))
        for i in range(len(content["projects"])):
            pages.append(render_project(content, lang, i, cv_exists))
        for post in published:
            pages.append(render_post(content, lang, post, published, cv_exists))
        if content["about"]:
            pages.append(render_about(content, lang, cv_exists))
        if content["resume"]:
            pages.append(render_resume(content, lang))
        if content["writing_index"]:
            pages.append(render_writing_index(content, lang, cv_exists))
    pages.append(render_404(content))
    pages.append(render_redirect(content))
    return pages


# ---------------------------------------------------------------------------
# Address check: the site's email address must not be readable in what is published
# ---------------------------------------------------------------------------

TAG_RE = re.compile(r"<[^>]*>")


def _address_re(user, domain):
    """Matches the site's address as text, and its part up to the @ as hex bytes.

    Between two characters it allows what a dump puts there: the zero bytes of
    UTF-16 (printed as 00 or as dots), and the end of a row, meaning the rest of
    the line and the columns before the next row's data.
    """
    text_gap = r"(?:(?:\.|\\x00){0,3}|[.| \t]{0,9}\n(?:[^\n]{0,120}?[ \t|])?\.{0,3})"
    separator = r"[^0-9a-z\n]{0,4}(?:0?x)?"
    zeros = rf"(?:00{separator}){{0,3}}"
    hex_gap = rf"{separator}{zeros}(?:[^\n]{{0,40}}\n[ \t]*(?:\S{{4,20}}\s+)?(?:0?x)?{zeros})?"
    text = text_gap.join(re.escape(ch) for ch in f"{user}@{domain}")
    hexed = hex_gap.join(f"(?:{ch.lower().encode().hex()}|{ch.upper().encode().hex()})" for ch in f"{user}@")
    return re.compile(f"{text}|{hexed}", re.IGNORECASE)


def _check_address(content, pages):
    """Stop the build if a page, or the post copy it is made from, shows the site's email address."""
    address = _address_re(content["site"]["email_user"], content["site"]["email_domain"])
    documents = [(rel, form) for rel, page in pages for form in (page, TAG_RE.sub("", page))]
    documents += [(f"posts/{w['slug']}/index.md", w["source"]) for w in content["writing"] if w["slug"]]
    for rel, text in documents:
        if address.search(unquote(html.unescape(text))):
            raise ContentError(rel, "shows the site's email address, as text or in a hex dump; mask it before publishing")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def build_site(content_file, out_dir) -> list[str]:
    """Validate content_file and write the site into out_dir.

    Returns the relative paths written. Raises ContentError (and writes
    nothing) if the content is invalid or would show the site's email address.
    """
    out_dir = Path(out_dir)
    content = load_content(Path(content_file))
    content["asset_versions"] = {
        name: hashlib.sha256((out_dir / name).read_bytes()).hexdigest()[:10]
        for name in ("style.css", "site.js")
        if (out_dir / name).is_file()
    }
    pages = render_site(content, cv_exists=(out_dir / "cv.pdf").is_file())
    _check_address(content, pages)

    for owned in OWNED_DIRS:
        target = out_dir / owned
        if target.is_dir():
            shutil.rmtree(target)
    for owned in OWNED_FILES:
        (out_dir / owned).unlink(missing_ok=True)
    written = []
    for rel, text in pages:
        path = out_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        written.append(rel)
    feed = render_feed(content)
    if feed:
        (out_dir / "feed.xml").write_text(feed, encoding="utf-8")
        written.append("feed.xml")
    for proj in content["projects"]:
        image = proj["image"]
        if not image:
            continue
        shown = [image] + ([image["thumb"]] if proj["featured"] and image["thumb"] else [])
        for item in shown:
            (out_dir / "images").mkdir(parents=True, exist_ok=True)
            shutil.copy2(item["path"], out_dir / "images" / item["src"])
            written.append(f"images/{item['src']}")
    for owner in content["projects"] + content["writing"]:
        if owner["og_image"]:
            item = owner["og_image"]
            (out_dir / "images").mkdir(parents=True, exist_ok=True)
            shutil.copy2(item["path"], out_dir / "images" / item["src"])
            written.append(f"images/{item['src']}")
    for post in content["writing"]:
        if not post["slug"]:
            continue
        target_dir = out_dir / "writing" / post["slug"]
        for name in post["images"]:
            target_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(post["post_dir"] / name, target_dir / name)
            written.append(f"writing/{post['slug']}/{name}")
    return written


def build_sitemap(content_file, out_dir) -> list[str]:
    """Write sitemap.xml (every page with its language alternates) and robots.txt.

    Raises ContentError (and writes nothing) if the content is invalid.
    """
    out_dir = Path(out_dir)
    content = load_content(Path(content_file))
    base = content["site"]["url"]
    ctx = Ctx(content, "en", "index.html")
    pairs = ["index.html"] + [f"projects/{p['id']}.html" for p in content["projects"]]
    pairs += [f"writing/{w['slug']}.html" for w in content["writing"] if w["slug"]]
    if content["about"]:
        pairs.append("about.html")
    if content["resume"]:
        pairs.append("resume.html")
    if content["writing_index"]:
        pairs.append("writing.html")
    entries = []
    for rel in pairs:
        en_url, ko_url = ctx.abs_url(page_rel("en", rel)), ctx.abs_url(page_rel("ko", rel))
        alternates = "".join(
            f'\n    <xhtml:link rel="alternate" hreflang="{lang}" href="{esc(url)}"/>'
            for lang, url in (("en", en_url), ("ko", ko_url), ("x-default", en_url))
        )
        for loc in (en_url, ko_url):
            entries.append(f"  <url>\n    <loc>{esc(loc)}</loc>{alternates}\n  </url>")
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
        + "\n".join(entries)
        + "\n</urlset>\n"
    )
    robots = f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n"
    (out_dir / "sitemap.xml").write_text(sitemap, encoding="utf-8")
    (out_dir / "robots.txt").write_text(robots, encoding="utf-8")
    return ["sitemap.xml", "robots.txt"]


def main(argv=None) -> int:
    root = Path(__file__).resolve().parent
    try:
        written = build_site(root / "content" / "site.json", root)
        written += build_sitemap(root / "content" / "site.json", root)
    except ContentError as exc:
        print(f"content/site.json: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {len(written)} files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
