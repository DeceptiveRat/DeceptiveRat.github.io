# Test audit: tests/test_build.py

Target: `build.py` (`build_site`, `ContentError`). 62 test cases from 22 test functions, all passing.

## Self-Audit Checklist

- (a) **Zero internal mocks:** yes. Every test builds real files under `tmp_path` or a `TemporaryDirectory` and reads them back with an independent `html.parser`-based reader defined in the test file. The only patch is the autouse fixture that blocks `socket.socket.connect`.
- (b) **Zero imported implementation constants:** yes. Only `build_site` and `ContentError` are imported. The UI strings, ID regex, theme script and owned-directory list in `build.py` are not imported; tests check behaviour through attributes (`data-lang-switch`, `class="title-link"`, `rel="canonical"`) and file paths.
- (c) **Zero bare `Exception` assertions:** yes. Every error test uses `pytest.raises(ContentError)` and asserts the exact `.path`.
- (d) **Exact `==` assertions on outputs:** yes, with one partial exception. `test_real_site_css_fonts_exist` asserts `len(font_urls) >= 2` inside its tuple, because the number of font faces is a styling choice. It still asserts `missing == []` exactly.

Not applied, and why:

- **`tracemalloc` ceiling:** not used. `build_site` reads one small JSON file and processes no streams or large collections.
- **Brute-force oracle:** used where an algorithm exists. The link checker, the third-party-host scan and the counterpart mapping are re-derived independently in the test file instead of trusting the generator.

## Sabotage Map

Six of these were confirmed by planting the bug in a scratch copy and watching the suite fail; they are marked [verified].

| Test | Shortcut or bug it catches |
|---|---|
| `test_generates_exactly_the_expected_pages` | Forgetting the Korean tree, the 404 page or the redirect shim, or writing stray extra files. |
| `test_pages_have_correct_language_and_link_to_their_counterpart` | A Korean page left as `lang="en"`, or a language switch that points to itself or to the wrong page. |
| `test_cards_and_detail_pages_share_one_title_source` | Card titles drifting from detail-page titles, or a Korean card showing English text. |
| `test_project_page_metadata_points_to_its_own_url` | Canonical, `og:url` or `hreflang` copied from the home page instead of pointing at the project page. |
| `test_writing_section_lists_every_post_in_order` | Dropping, duplicating or reordering Writing entries. |
| `test_intro_renders_only_when_present` | Rendering an empty intro paragraph when none is set, or the wrong language. |
| `test_cv_link_appears_only_when_cv_pdf_exists` | A dead CV link when no PDF exists, or a wrong relative path on Korean pages. |
| `test_removed_projects_lose_their_pages` | Old project pages left behind after a project is removed. [verified] |
| `test_old_query_links_have_a_shim_with_a_plain_fallback_link` | Deleting the old `project.html?id=` entry point, or the shim loading extra scripts. |
| `test_titles_are_escaped_not_interpreted` | Inserting content as raw HTML, so a title like `<script>` becomes markup. [verified] |
| `test_title_round_trips_through_rendered_html` (Hypothesis) | Escaping or whitespace handling that corrupts arbitrary Unicode titles anywhere they appear. |
| `test_card_order_follows_content_order_and_page_set_is_invariant` (Hypothesis) | Sorting cards instead of keeping content order, or page generation that depends on order. |
| `test_bad_text_values_are_rejected_with_their_path` | Accepting blank, NUL, control-character or half-translated text, or reporting the wrong field. [verified for control characters] |
| `test_bad_project_ids_are_rejected` | Using an unsafe ID (`../evil`, spaces, uppercase) as a file name. |
| `test_bad_project_fields_are_rejected_with_their_path` | Unknown categories or statuses, `http:`/`javascript:` links, duplicate IDs, missing fields. |
| `test_one_malformed_project_fails_the_whole_build_and_writes_nothing` | Skipping a bad record silently, or writing files before validation finishes. [verified] |
| `test_real_site_has_no_broken_internal_links` | A broken relative path or `#anchor` anywhere on the real site. |
| `test_real_site_loads_no_third_party_resources` | Re-adding Google Fonts or any other third-party stylesheet, script or image. [verified] |
| `test_real_site_css_fonts_exist` | `@font-face` URLs that point at missing font files. |
| `test_theme_is_set_in_head_before_the_stylesheet_on_every_page` | A hard-coded `data-theme`, or the theme script moved after the stylesheet (the flash bug). [verified] |
| `test_404_page_uses_root_relative_paths_and_links_both_homes` | Relative asset paths on the 404 page, which break when GitHub serves it at a nested URL. |
| `test_real_content_produces_both_pages_for_every_project` | A project in `content/site.json` missing its English or Korean page. |
