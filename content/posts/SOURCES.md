# Post sources

These posts are copies of write-ups from the Study_Blog repository (https://github.com/DeceptiveRat/Study_Blog), made with `import_posts.py` from commit b7471af. The last import was on 2026-12-25. `manifest.json` in this folder is the record of what was copied and changed; this file explains it in plain words.

| Folder | Source file in Study_Blog |
|---|---|
| ad-intrusion-lab | File System Forensics/Post 2 - attacking AD environment.md |
| notepad-memory | Memory Forensics/Post 2 - Notepad contents.md |
| notepad-undo-history | Memory Forensics/Post 3 - Notepad contents 2.md |
| kakaotalk-credentials-memory | Memory Forensics/Post 4 - Kakaotalk.md |
| keylogger-memory-triage | Memory Forensics/Post 1 - downloader and keylogger.md |
| dfir-labs-kn1ghtfl4r3 | Writeups/DFIR-LABS/2. kn1ghtfl4r3/Solution.md |
| fat32-manual-recovery | File System Forensics/Post 1 - recovering deleted data from FAT file system.md |
| digital-forensics-intro | 한국어_자료/자료 1 - 디지털 포렌식이란?.md |
| digital-evidence-acquisition | 한국어_자료/자료 2 - 디지털 증거 수집.md |

Edits applied to the copies (listed in `manifest.json` and re-applied on every import):

- Removed the Google Drive download links for the raw memory dumps (notepad-memory, notepad-undo-history) and the USB disk image (fat32-manual-recovery), with the heading or list line that introduced them.
- ad-intrusion-lab: masked the lab credentials and two dummy phone numbers, and left out four screenshots that show lab credentials or dummy contact details. The three `[[Webserver files]]` wiki links, which only work inside Obsidian, became links to that appendix on GitHub.
- kakaotalk-credentials-memory: masked the login email address with one x per character, in the commands, the hex dumps and the plugin output, and left out the login screenshot that shows it. These rules run in order: some of them match exactly once only because an earlier rule has already masked another copy.
- dfir-labs-kn1ghtfl4r3: added an introduction that credits the challenge and its authors, links to the original and warns about spoilers; capitalised one heading and removed a repeated word. The challenge passwords and the flag are kept. The raw working notes (Notes.md) are not copied.
- Spelling only: tooms → tools, suprising → surprising, funcion → function, indiciating → indicating, addresss → address, acessed → accessed, strint → string, knowlege → knowledge, 메뉴얼 → 매뉴얼. The same typos are still in Study_Blog itself.
- Images were stored as lossless WebP no wider than 1400px, and the image embeds were renamed to match.

Changes applied by build.py when the pages are generated:

- Obsidian image embeds and wiki links are converted to standard HTML.
- Command-output blocks longer than 40 lines are shortened to their first 25 and last 10 lines, with a "[... N lines trimmed ...]" marker. Code blocks are never shortened.
- Headings get link anchors, long posts get a table of contents, and code is syntax-highlighted.

To refresh after changing a post in Study_Blog: `python3 import_posts.py ../Study_Blog`, then `python3 build.py`.
