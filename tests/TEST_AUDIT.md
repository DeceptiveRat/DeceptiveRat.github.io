# Test audit: tests/test_build.py and tests/test_import_posts.py

Targets: `build.py` (`build_site`, `build_sitemap`, `ContentError`), `draw_previews.py` (`draw_previews`) and `import_posts.py` (`import_posts`, `PostImportError`, `make_webp_converter`). 384 test cases from 132 test functions, all passing.

## Self-Audit Checklist

- (a) **Zero internal mocks:** yes. Every test builds real files under `tmp_path` or a `TemporaryDirectory` and reads them back with an independent `html.parser`-based reader defined in the test file. The only patch is the autouse fixture that blocks `socket.socket.connect`. The import tests pass a small real converter function (`to_webp_name`) instead of ImageMagick; one extra test runs the real ImageMagick converter and is skipped when it is not installed. The preview tests pass a function that saves the SVG instead of running Inkscape.
- (b) **Zero imported implementation constants:** yes. Only the public functions and error classes listed above are imported. The UI strings, ID regex, theme script and owned-directory list in `build.py` are not imported; tests check behaviour through attributes (`data-lang-switch`, `class="title-link"`, `rel="canonical"`) and file paths.
- (c) **Zero bare `Exception` assertions:** yes. Every error test uses `pytest.raises(ContentError)` or `pytest.raises(PostImportError)` and asserts the exact `.path` or `.slug`. The address and post preview tests use a helper, `build_result`, that catches only `ContentError` and returns its path.
- (d) **Exact `==` assertions on outputs:** yes, with two partial exceptions. `test_real_site_css_fonts_exist` asserts `len(font_urls) >= 2` inside its tuple, because the number of font faces is a styling choice. It still asserts `missing == []` exactly. `test_preview_shows_the_whole_title_inside_the_frame` compares positions with limits, because the exact layout is a design choice. It still asserts the title's words exactly.

Not applied, and why:

- **`tracemalloc` ceiling:** not used. `build_site` reads one small JSON file and processes no streams or large collections.
- **Brute-force oracle:** used where an algorithm exists. The link checker, the third-party-host scan, the counterpart mapping, the output-trimming rule (`expected_block`), the PNG header (`png_bytes`), the three WebP header kinds (`webp_bytes`) the edit-application rule (a plain `str.replace` loop), the dump layouts of common tools (`DUMPS`) and the letter widths of the preview font (`LETTER_WIDTHS`) are re-derived independently in the test file instead of trusting the generator.

Not covered by the suite:

- **Inkscape:** `render_with_inkscape` was only run by hand, because the CI has no Inkscape. The pictures it drew were checked by eye.
- **Look and keyboard behaviour of the skip link:** checked by hand in Chrome (hidden, shown on the first Tab, Enter moves to the content).
- **Images:** the address check reads text only, so it cannot find an address in a screenshot. It also ignores a fragment, such as the first seven letters of the name.

## Sabotage Map

Eighty-six of these were confirmed by planting the bug in a scratch copy and watching the suite fail; they are marked [verified].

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
| `test_project_links_can_point_at_published_posts` | Post links rendered as external links, or pointing at the English post from Korean pages. |
| `test_bad_post_links_are_rejected` | Links to unknown posts, or links with both or neither of url/post, accepted. [verified for unknown slugs] |
| `test_post_images_get_their_real_size_and_lazy_loading` | Post images without width/height or lazy loading. |
| `test_webp_project_images_report_their_size` | Wrong size for any of the three WebP container kinds. [verified for VP8L] |
| `test_headings_get_unique_ids_and_a_table_of_contents` | Duplicate or unstable heading ids, Hangul dropped, or h4 headings in the contents. [verified for duplicates] |
| `test_short_posts_have_no_table_of_contents` | A contents box on short posts. [verified for the threshold] |
| `test_code_is_highlighted_but_output_is_not_and_text_is_unchanged` | Highlighting shell output, changing code text, or unescaped code. [verified for shell output] |
| `test_featured_projects_come_first_with_thumbnails` | Featured projects out of order, or thumbnails on non-featured cards. [verified for thumbnails] |
| `test_featured_must_be_a_boolean` | Truthy non-booleans accepted as "featured". [verified for 1] |
| `test_sitemap_lists_every_page_with_alternates_and_robots_points_to_it` | Missing Korean or post pages, missing alternates, 404/redirect pages listed. [verified for Korean pages] |
| `test_sitemap_is_not_written_for_invalid_content` | A sitemap written from invalid content. |
| `test_asset_links_carry_a_content_version` | Stylesheet or script linked without a content version, so browsers can pair new HTML with an old cached file. [verified] |
| `test_changing_the_stylesheet_changes_its_version` | A version that does not change when the file changes (for example a fixed string or a timestamp of the build). |
| `test_missing_assets_are_linked_without_a_version` | A broken "?v=" link when the file is absent. |
| `test_tagline_becomes_the_profile_heading` | The tagline missing from the heading, shown in the wrong language, inserted as raw HTML, or replacing the default title when no tagline is set. [verified for raw HTML and an ignored tagline] |
| `test_highlights_render_in_order_inside_the_profile_section` | Highlights reordered, value and label swapped, English labels on the Korean page, or tiles placed outside the profile section. [verified for swapped fields and English-only labels] |
| `test_no_highlight_list_without_highlights` | An empty highlight list, or stray tiles, rendered when no highlights are set. |
| `test_bad_taglines_and_highlights_are_rejected_with_their_path` | Blank, control-character, half-translated or wrongly shaped taglines and highlights accepted, an empty highlight list accepted, or the wrong field reported. [verified for an empty list] |
| `test_one_malformed_highlight_fails_the_build_and_leaves_the_site_untouched` | Skipping a bad highlight silently, or writing pages before validation finishes. |
| `test_tagline_and_highlight_text_round_trip` (Hypothesis) | Escaping or whitespace handling that corrupts arbitrary Unicode in the headline or the tiles. [verified for swapped fields and an ignored tagline] |
| `test_featured_card_shows_the_thumbnail_and_the_project_page_keeps_the_full_image` | The card showing the full image instead of its thumbnail (or the project page showing the thumbnail), the thumbnail's size taken from the full image, or thumbnails copied that no card shows. [verified for an ignored thumbnail and an always-copied thumbnail] |
| `test_bad_thumbnails_are_rejected` | Missing, unsupported, fake or path-escaping thumbnail names accepted. [verified for path escaping] |
| `test_about_page_exists_only_with_about_content_and_home_links_to_it` | An about page built (or linked) without about content, a missing Korean page, or home pages linking to the wrong language. [verified for a missing Korean page] |
| `test_about_page_title_lede_and_language_switch` | Wrong title, lede or page language, a dropped lede, or a language switch that misses its counterpart. [verified for a dropped lede] |
| `test_about_sections_and_items_render_in_content_order` | Sections or items reordered, labels lost, or the wrong layout used, including a wrong default. [verified for a wrong default layout] |
| `test_bad_about_content_is_rejected_with_its_path` | Blank, half-translated or wrongly shaped about fields accepted (title, lede, sections, layout, items, labels), or the wrong field reported. [verified for an unchecked blank label] |
| `test_one_malformed_about_item_fails_the_build_and_leaves_the_site_untouched` | Skipping a bad about item silently, or writing pages before validation finishes. |
| `test_about_text_round_trips` (Hypothesis) | Escaping or whitespace handling that corrupts arbitrary Unicode on the about page. [verified for a wrong default layout] |
| `test_sitemap_lists_the_about_page_when_present` | About pages missing from the sitemap, or listed without their language alternates. [verified] |
| `test_project_metrics_render_on_project_pages_in_order` | Metric tiles reordered, shown in the wrong language, missing on Korean pages, or leaking onto home cards. [verified for tiles on home cards] |
| `test_bad_metrics_are_rejected_with_their_path` | Empty, wrongly shaped, blank or half-translated metrics accepted, or the wrong field reported. |
| `test_project_link_preview_uses_its_own_png` | The project preview image missing, sized wrongly (for example a fixed 1200x630), used on other pages, or not copied. [verified for fixed sizes] |
| `test_bad_link_preview_images_are_rejected` | WebP, SVG, missing, fake or path-escaping preview images accepted (social sites expect PNG). [verified for non-PNG files] |
| `test_removing_about_content_removes_its_pages` | A stale `about.html` left at the top level after the about content is removed. [verified] |
| `test_about_metrics_and_highlights_escape_their_text` | About, metric or highlight text inserted as raw HTML (a `<script>`, or `&amp;` decoded). [verified for about item titles and metric values] |
| `test_resume_page_exists_only_with_resume_content_and_home_links_to_it` | A résumé built (or linked) without résumé content, a missing Korean page, or home pages linking to the wrong language. [verified for a missing Korean page] |
| `test_resume_collects_summary_achievements_and_site_content` | Achievements reordered or dropped, experience, skills or profile rows missing or out of order, or Korean project links pointing at English pages. [verified for reversed achievements and English project links] |
| `test_resume_title_language_switch_and_hidden_email` | The email address written whole into the HTML (where scrapers read it), a wrong title for the saved PDF, or a broken language switch. [verified for a plain-text email] |
| `test_bad_resume_content_is_rejected_with_its_path` | Missing, blank, half-translated or wrongly shaped summary and achievements accepted, including an empty list, or the wrong field reported. [verified for an empty list] |
| `test_one_malformed_achievement_fails_the_build_and_leaves_the_site_untouched` | Skipping a bad achievement silently, or writing pages before validation finishes. |
| `test_resume_text_round_trips` (Hypothesis) | Escaping or whitespace handling that corrupts arbitrary Unicode in the summary or achievements. |
| `test_resume_escapes_its_text` | Résumé text inserted as raw HTML (a `<script>`, or `&amp;` decoded). [verified for achievements] |
| `test_sitemap_lists_the_resume_when_present` | Résumé pages missing from the sitemap, or listed without their language alternates. [verified] |
| `test_removing_resume_content_removes_its_pages` | A stale `resume.html` left at the top level after the résumé content is removed. [verified] |
| `test_dates_render_on_writing_lists_and_post_pages` | Dates missing from lists or post pages, shown in the wrong format, or without a machine-readable `datetime`. [verified for the display format] |
| `test_bad_dates_are_rejected_and_nothing_is_written` | Impossible dates (2026-02-30), other formats, or non-strings accepted, or output written before failing. [verified for impossible dates] |
| `test_reading_time_counts_words_outside_code_blocks` | Code counted as reading, rounding down instead of up, or a wrong label in either language. [verified for both] |
| `test_reading_time_ignores_code_and_rounds_up` (Hypothesis) | The reading time changing with the amount of code, or any rounding other than up, across random sizes. [verified for both] |
| `test_home_shows_the_first_entries_and_the_index_lists_all` | The home page ignoring the limit, the index missing entries or the Korean links, or post pages still sending readers to the home page. [verified for an ignored limit and a wrong back link] |
| `test_no_writing_index_when_home_shows_every_entry` | An index page built when the home page already shows everything (including the limit equal to the count). [verified for the off-by-one] |
| `test_bad_writing_on_home_values_are_rejected` | Zero, negative, fractional, text or boolean limits accepted (`True` is an int in Python). [verified for booleans] |
| `test_writing_index_has_a_topic_filter` | Missing or duplicated topic buttons, topics sorted instead of kept in order, or items without matching categories. [verified for sorting] |
| `test_feed_lists_dated_entries_newest_first` | Feed entries in the wrong order, undated entries included, relative or wrong links, or pages missing the feed link. [verified for order and a missing head link] |
| `test_no_feed_without_dates_and_removing_dates_removes_it` | A feed (or feed link) without dated entries, or a stale `feed.xml` left behind. [verified for the stale file] |
| `test_feed_text_round_trips` (Hypothesis) | Escaping that corrupts arbitrary Unicode in feed titles and summaries. [verified for missing escaping] |
| `test_feed_escapes_its_text` | Feed text inserted without XML escaping, which breaks the feed or injects markup. [verified] |
| `test_feed_drops_characters_xml_cannot_carry` | U+FFFE or U+FFFF passed into the feed, which makes it unreadable XML. [verified] |
| `test_sitemap_lists_the_writing_index_when_present` | Writing index pages missing from the sitemap, or listed without their language alternates. [verified] |
| `test_removing_the_writing_limit_removes_the_index_pages` | A stale `writing.html` left at the top level after the limit is removed. |
| `test_contribution_box_lists_my_part_and_the_teams_part` | Items reordered or in the wrong language, the team column dropped or put first, English headings on Korean pages, or the box leaking onto home cards. [verified for all four] |
| `test_contribution_without_a_team_part_shows_only_mine` | An empty "Team's part" column rendered when no team items are given. |
| `test_bad_contribution_is_rejected_with_its_path` | Missing or empty `mine`, wrongly shaped or empty `team`, blank or half-translated items accepted, or the wrong field reported. [verified for an empty `mine`] |
| `test_contribution_text_is_escaped` | Contribution text inserted as raw HTML (a `<script>`, or `&amp;` decoded). [verified] |
| `test_contribution_items_round_trip_in_order` (Hypothesis) | Items reordered, dropped or corrupted for arbitrary Unicode text. |
| `test_address_in_a_dump_stops_the_build_wherever_the_rows_break` | A dump layout, a UTF-16 dump or a row break that hides the address from the check, or a masked hex column next to a readable text column. [verified for UTF-16, row breaks, byte prefixes and the text column] |
| `test_masking_the_end_of_the_name_in_a_dump_lets_the_build_pass` (Hypothesis) | A check that misses the address between random bytes, or that still fires when only the domain is readable. [verified for both] |
| `test_address_in_a_post_stops_the_build_in_every_spelling` | Upper case, percent-encoding, tags inside the address, `\x00` or dots between letters, link targets, or a dump cut off after the @ getting past the check. [verified for all] |
| `test_address_with_a_character_that_html_escapes_stops_the_build` | Searching the page source without undoing HTML escaping, which hides an address with an `&`. [verified] |
| `test_address_in_the_content_file_stops_the_build_at_the_page_that_shows_it` | Checking only posts or only English pages, or naming the wrong page. [verified for unchecked pages] |
| `test_address_hidden_by_trimming_is_still_found_in_the_post_copy` | Checking only the rendered page, although the Markdown copy in `content/posts/` is public too and is not shortened. [verified] |
| `test_text_that_only_resembles_the_address_does_not_stop_the_build` | False alarms on the domain or the name alone, on another address, or on regex characters in the address, or a crash on a letter without a one-letter upper case. [verified for all] |
| `test_a_refused_address_leaves_the_existing_site_untouched` | Deleting or overwriting pages before the check runs. [verified] |
| `test_every_page_with_a_sidebar_starts_with_a_link_to_its_content` | A page type without the skip link or its target, the link placed after the sidebar, English text on Korean pages, or a post heading that takes the target's id. [verified for all] |
| `test_home_and_post_pages_describe_themselves_to_search_engines` | Structured data on the wrong pages, the page's language used instead of the post's, an English name or URL on Korean pages, or the email address included. [verified for all] |
| `test_structured_data_leaves_out_what_the_content_does_not_have` | `null` written for a missing date or LinkedIn profile. [verified for both] |
| `test_structured_data_cannot_end_its_script_element` | Text such as `</script>` ending the block, or escaping or trimming that changes the text. [verified for all] |
| `test_structured_data_text_round_trips` (Hypothesis) | Escaping that corrupts arbitrary Unicode titles and descriptions. [verified for HTML escaping] |
| `test_post_link_preview_uses_its_own_png` | The preview not copied, not linked, missing from the structured data, or used on other pages. [verified for the first three] |
| `test_bad_post_link_previews_are_rejected` | A missing, wrong-type, truncated or outside file accepted, or a preview on an entry without a page. [verified for an entry without a page] |
| `test_every_link_preview_of_the_real_site_exists` | A page of the real site pointing at a preview image that was never copied. [verified] |
| `test_previews_are_drawn_only_under_the_name_of_their_post` | A hand-made picture overwritten, the wrong language drawn, or a picture for an entry without a page. [verified for all] |
| `test_preview_shows_the_whole_title_inside_the_frame` (Hypothesis) | Words lost at line breaks, text running out of the frame or into the texts above and below, overlapping lines, or unescaped text. [verified for all] |
| `test_preview_titles_are_large_and_break_evenly` | Titles drawn smaller than needed, or one word left alone on the last line. [verified for both] |
| `test_a_title_that_cannot_be_drawn_fails_before_anything_is_drawn` | Some pictures replaced before a bad title is found, or a title that is too long drawn anyway. [verified for both] |
| `test_preview_text_is_escaped` | Titles or topics inserted into the SVG as markup. [verified for both] |

## Sabotage Map: tests/test_import_posts.py

| Test | Shortcut or bug it catches |
|---|---|
| `test_copies_text_with_edits_and_only_embedded_images` | Copying every image in the folder, treating embeds inside code as real, or skipping edits. |
| `test_edits_apply_in_order_and_see_earlier_results` | Applying edits to the original text instead of in sequence. |
| `test_bad_edits_fail_and_change_nothing` | Accepting a find text that matches 0 or 2 times, empty finds, or partial writes. [verified for 2 matches] |
| `test_folder_in_embed_disambiguates_duplicate_names` | Picking the wrong file when two folders hold the same name. |
| `test_bad_sources_and_images_are_rejected` | Ambiguous or missing images, sources outside the root, or unsafe slugs accepted. [verified for outside sources] |
| `test_converted_images_get_their_embeds_rewritten` | Embeds left pointing at the old name, size suffix lost, or embeds in code rewritten. |
| `test_reimport_replaces_the_slug_folder_and_leaves_others` | Stale images kept, or other folders and files touched. |
| `test_edits_match_a_plain_replace_oracle` (Hypothesis) | Edit application differing from plain sequential replacement. |
| `test_manifest_order_does_not_change_the_output` (Hypothesis) | Results that depend on manifest order. [verified with partial replacement] |
| `test_real_webp_converter_shrinks_wide_images` | The ImageMagick converter not resizing, not producing WebP, or not renaming. |
