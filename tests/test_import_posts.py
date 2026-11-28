"""Tests for import_posts.py, which copies Study_Blog posts into content/posts/.

Specification under test (import_posts(manifest_file, source_root, posts_root, convert_image=None)):
- The manifest lists posts as {"slug", "source", "edits": [{"find", "replace"}]}.
  "source" is a path inside source_root; anything resolving outside it, and
  slugs that are not lowercase slugs, raise PostImportError.
- Edits apply in order; each "find" must occur exactly once in the text at that
  point (empty finds are rejected).
- Only images the post embeds (![[...]] outside code fences) are copied. An
  embed resolves by file name anywhere under source_root; a folder in the embed
  disambiguates duplicates; missing or ambiguous images raise PostImportError.
- convert_image(src_path, dest_dir) may store an image under a new name; the
  embeds are rewritten to that name (keeping any "|size").
- Each listed slug folder is replaced as a whole. Nothing is written unless
  every post succeeds, and files outside the listed slug folders are untouched.
"""

import json
import shutil
import socket
import tempfile
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from import_posts import PostImportError, import_posts

PNG = b"\x89PNG\r\n\x1a\nimage"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise OSError("network access is blocked in tests")

    monkeypatch.setattr(socket.socket, "connect", refuse)


def make_source(root, files):
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return root


def write_manifest(path, posts):
    path.write_text(json.dumps({"posts": posts}, ensure_ascii=False), encoding="utf-8")
    return path


def tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def setup(tmp_path, files, posts):
    src = make_source(tmp_path / "blog", files)
    dest = tmp_path / "posts"
    dest.mkdir()
    manifest = write_manifest(tmp_path / "manifest.json", posts)
    return src, dest, manifest


def test_copies_text_with_edits_and_only_embedded_images(tmp_path):
    files = {
        "Mem/Post 1.md": "Intro\n![[shot one.png]]\nDownload: https://drive.example/x\n```sh\n![[not-an-embed.png]]\n```\n",
        "Mem/Post 1 images/shot one.png": PNG,
        "Mem/Post 1 images/unused.png": PNG + b"2",
        "Mem/Post 1 images/not-an-embed.png": PNG + b"3",
    }
    posts = [{"slug": "post-one", "source": "Mem/Post 1.md", "edits": [{"find": "Download: https://drive.example/x\n", "replace": ""}]}]
    src, dest, manifest = setup(tmp_path, files, posts)
    import_posts(manifest, src, dest)
    assert tree(dest) == {
        "post-one/index.md": b"Intro\n![[shot one.png]]\n```sh\n![[not-an-embed.png]]\n```\n",
        "post-one/shot one.png": PNG,
    }


def test_edits_apply_in_order_and_see_earlier_results(tmp_path):
    posts = [{"slug": "p", "source": "a.md", "edits": [{"find": "cat", "replace": "dog"}, {"find": "dog dog", "replace": "pack"}]}]
    src, dest, manifest = setup(tmp_path, {"a.md": "cat dog\n"}, posts)
    import_posts(manifest, src, dest)
    assert tree(dest) == {"p/index.md": b"pack\n"}


@pytest.mark.parametrize(
    "edits, reason_fragment",
    [
        ([{"find": "missing", "replace": ""}], "found 0 times"),
        ([{"find": "twice", "replace": ""}], "found 2 times"),
        ([{"find": "", "replace": "x"}], "empty"),
        ([{"find": "once", "replace": "x"}, {"find": "once", "replace": "y"}], "found 0 times"),
    ],
)
def test_bad_edits_fail_and_change_nothing(tmp_path, edits, reason_fragment):
    files = {"a.md": "once twice twice\n", "b.md": "fine\n"}
    posts = [{"slug": "ok", "source": "b.md", "edits": []}, {"slug": "bad", "source": "a.md", "edits": edits}]
    src, dest, manifest = setup(tmp_path, files, posts)
    (dest / "ok").mkdir()
    (dest / "ok" / "index.md").write_text("previous\n", encoding="utf-8")
    (dest / "SOURCES.md").write_text("keep\n", encoding="utf-8")
    before = tree(dest)
    with pytest.raises(PostImportError) as info:
        import_posts(manifest, src, dest)
    assert (info.value.slug, reason_fragment in info.value.reason, tree(dest)) == ("bad", True, before)


def test_folder_in_embed_disambiguates_duplicate_names(tmp_path):
    files = {
        "post.md": "![[B/pic.png]]\n",
        "A/pic.png": PNG + b"A",
        "B/pic.png": PNG + b"B",
    }
    src, dest, manifest = setup(tmp_path, files, [{"slug": "p", "source": "post.md", "edits": []}])
    import_posts(manifest, src, dest)
    assert tree(dest) == {"p/index.md": b"![[B/pic.png]]\n", "p/pic.png": PNG + b"B"}


@pytest.mark.parametrize(
    "files, posts",
    [
        ({"post.md": "![[pic.png]]\n", "A/pic.png": PNG, "B/pic.png": PNG}, [{"slug": "p", "source": "post.md", "edits": []}]),
        ({"post.md": "![[gone.png]]\n"}, [{"slug": "p", "source": "post.md", "edits": []}]),
        ({"post.md": "x\n"}, [{"slug": "p", "source": "../outside.md", "edits": []}]),
        ({"post.md": "x\n"}, [{"slug": "p", "source": "missing.md", "edits": []}]),
        ({"post.md": "x\n"}, [{"slug": "Bad Slug", "source": "post.md", "edits": []}]),
        ({"post.md": "x\n"}, [{"slug": "../escape", "source": "post.md", "edits": []}]),
    ],
)
def test_bad_sources_and_images_are_rejected(tmp_path, files, posts):
    (tmp_path / "outside.md").write_text("secret\n", encoding="utf-8")
    src, dest, manifest = setup(tmp_path, files, posts)
    with pytest.raises(PostImportError):
        import_posts(manifest, src, dest)
    assert tree(dest) == {}


def to_webp_name(src_path, dest_dir):
    """A real converter for tests: stores the bytes under a .webp name."""
    name = Path(src_path).stem + ".webp"
    (Path(dest_dir) / name).write_bytes(b"RIFF-converted-" + Path(src_path).read_bytes())
    return name


def test_converted_images_get_their_embeds_rewritten(tmp_path):
    files = {
        "post.md": "a ![[Imgs/shot.png|300]] b\n\n![[other one.png]]\n```\n![[shot.png]]\n```\n",
        "Imgs/shot.png": PNG,
        "Imgs/other one.png": PNG + b"2",
    }
    src, dest, manifest = setup(tmp_path, files, [{"slug": "p", "source": "post.md", "edits": []}])
    import_posts(manifest, src, dest, convert_image=to_webp_name)
    assert tree(dest) == {
        "p/index.md": b"a ![[shot.webp|300]] b\n\n![[other one.webp]]\n```\n![[shot.png]]\n```\n",
        "p/shot.webp": b"RIFF-converted-" + PNG,
        "p/other one.webp": b"RIFF-converted-" + PNG + b"2",
    }


def test_reimport_replaces_the_slug_folder_and_leaves_others(tmp_path):
    src, dest, manifest = setup(tmp_path, {"post.md": "new\n"}, [{"slug": "p", "source": "post.md", "edits": []}])
    (dest / "p").mkdir()
    (dest / "p" / "stale.png").write_bytes(PNG)
    (dest / "other").mkdir()
    (dest / "other" / "index.md").write_text("untouched\n", encoding="utf-8")
    (dest / "manifest.json").write_text("{}", encoding="utf-8")
    import_posts(manifest, src, dest)
    assert tree(dest) == {"p/index.md": b"new\n", "other/index.md": b"untouched\n", "manifest.json": b"{}"}


TOKEN = st.text(alphabet="abcdefghij", min_size=6, max_size=6)


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(tokens=st.lists(TOKEN, min_size=1, max_size=5, unique=True), replacement=st.text(alphabet="XYZ ", max_size=5))
def test_edits_match_a_plain_replace_oracle(tokens, replacement):
    text = "start " + " | ".join(tokens) + " end\n"
    edits = [{"find": t, "replace": replacement} for t in tokens]

    # Oracle: apply each edit with str.replace, requiring exactly one match at each step.
    expected = text
    for t in tokens:
        if expected.count(t) != 1:
            expected = None
            break
        expected = expected.replace(t, replacement, 1)

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        src, dest, manifest = setup(tmp, {"a.md": text}, [{"slug": "p", "source": "a.md", "edits": edits}])
        try:
            import_posts(manifest, src, dest)
            result = tree(dest)["p/index.md"].decode("utf-8")
        except PostImportError:
            result = None
    assert result == expected


@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(order=st.permutations([0, 1, 2]))
def test_manifest_order_does_not_change_the_output(order):
    files = {"a.md": "A ![[x.png]]\n", "b.md": "B\n", "c.md": "C ![[y.png]]\n", "x.png": PNG + b"x", "y.png": PNG + b"y"}
    posts = [
        {"slug": "a", "source": "a.md", "edits": []},
        {"slug": "b", "source": "b.md", "edits": [{"find": "B", "replace": "bee"}]},
        {"slug": "c", "source": "c.md", "edits": []},
    ]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        src, dest, manifest = setup(tmp, files, [posts[i] for i in order])
        import_posts(manifest, src, dest)
        assert tree(dest) == {
            "a/index.md": b"A ![[x.png]]\n",
            "a/x.png": PNG + b"x",
            "b/index.md": b"bee\n",
            "c/index.md": b"C ![[y.png]]\n",
            "c/y.png": PNG + b"y",
        }


@pytest.mark.skipif(shutil.which("magick") is None, reason="ImageMagick not installed")
def test_real_webp_converter_shrinks_wide_images(tmp_path):
    import subprocess

    from import_posts import make_webp_converter

    src_png = tmp_path / "blog" / "wide.png"
    src_png.parent.mkdir()
    subprocess.run(["magick", "-size", "2000x100", "xc:#336699", str(src_png)], check=True)
    files = {"post.md": "![[wide.png]]\n"}
    src, dest, manifest = setup(tmp_path, files, [{"slug": "p", "source": "post.md", "edits": []}])
    import_posts(manifest, src, dest, convert_image=make_webp_converter(1400))
    out = dest / "p" / "wide.webp"
    width = subprocess.run(["magick", "identify", "-format", "%w", str(out)], capture_output=True, text=True, check=True).stdout
    assert (sorted(tree(dest)), (dest / "p" / "index.md").read_text(encoding="utf-8"), width, out.read_bytes()[:4]) == (
        ["p/index.md", "p/wide.webp"],
        "![[wide.webp]]\n",
        "1400",
        b"RIFF",
    )
