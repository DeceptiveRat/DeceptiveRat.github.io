# Test audit: tests/test_build.py

Target: `build.py` (`build_site`, `ContentError`). 100 test cases from 37 test functions, all passing.

## Self-Audit Checklist

- (a) **Zero internal mocks:** yes. Every test builds real files under `tmp_path` or a `TemporaryDirectory` and reads them back with an independent `html.parser`-based reader defined in the test file. The only patch is the autouse fixture that blocks `socket.socket.connect`.
- (b) **Zero imported implementation constants:** yes. Only `build_site` and `ContentError` are imported. The UI strings, ID regex, theme script and owned-directory list in `build.py` are not imported; tests check behaviour through attributes (`data-lang-switch`, `class="title-link"`, `rel="canonical"`) and file paths.
- (c) **Zero bare `Exception` assertions:** yes. Every error test uses `pytest.raises(ContentError)` and asserts the exact `.path`.
- (d) **Exact `==` assertions on outputs:** yes, with one partial exception. `test_real_site_css_fonts_exist` asserts `len(font_urls) >= 2` inside its tuple, because the number of font faces is a styling choice. It still asserts `missing == []` exactly.

Not applied, and why:

- **`tracemalloc` ceiling:** not used. `build_site` reads one small JSON file and processes no streams or large collections.
- **Brute-force oracle:** used where an algorithm exists. The link checker, the third-party-host scan, the counterpart mapping, the output-trimming rule (`expected_block`) and the PNG header (`png_bytes`) are re-derived independently in the test file instead of trusting the generator.

## Sabotage Map

Thirteen of these were confirmed by planting the bug in a scratch copy and watching the suite fail; they are marked [verified].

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
| `test_published_post_gets_both_pages_and_only_its_embedded_images` | Forgetting the Korean post page, or copying every file in the post folder instead of only embedded images. |
| `test_writing_list_links_published_posts_locally_and_others_to_github` | Linking published posts to GitHub, or unpublished ones to a page that does not exist. |
| `test_post_page_header_original_link_language_and_switch` | Missing original-source link, wrong page or body language, or a language switch that misses its counterpart. |
| `test_post_body_renders_headings_paragraphs_and_code` | Markdown structure lost or reordered in conversion. |
| `test_image_embed_points_at_a_copy_of_the_original_bytes` | Embeds with folders, sizes or spaces in names resolving to a wrong or missing file, on either language page. |
| `test_wikilinks_become_plain_text` | `[[links]]` left raw, or turned into links to pages that do not exist. |
| `test_raw_html_is_escaped_but_sup_footnotes_render` | Raw HTML passed through, or the `<sup>` exception applied inside code blocks. [verified] |
| `test_long_output_blocks_are_trimmed_and_code_is_not` | Off-by-one at the 40-line limit, or trimming code blocks. [verified for the limit] |
| `test_trimming_keeps_ends_and_never_exceeds_36_lines` (Hypothesis) | Trimming that drops the first or last line, or produces more than 36 lines. |
| `test_bad_posts_are_rejected_at_the_slug` | Accepting missing posts, missing or escaping images, external images, or unsafe slugs, or writing output before failing. [verified for missing and external images] |
| `test_real_content_produces_both_pages_for_every_published_post` | A published post in the real content missing a page. |
| `test_project_image_renders_with_real_size_and_localized_text` | Wrong width/height, English alt text on Korean pages, or images copied that no project uses. [verified for size and alt language] |
| `test_svg_project_image_uses_its_declared_size` | SVG size read from the wrong attribute or not at all. |
| `test_removing_an_image_removes_its_copy` | Old images left in `images/` after a project drops its image. [verified] |
| `test_bad_project_images_are_rejected` | Missing files, other formats, folder paths, fake PNGs, or missing alt text accepted. |
