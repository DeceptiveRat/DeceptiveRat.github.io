window.PROJECTS = [
  {
    id: "aisi",
    domain: "AI FORENSICS / BOB 15TH",
    status: "private",
    statusLabel: "private",
    title: "AISI — AI Coding Agent Forensics",
    subtitle: "Forensic reconstruction, provenance graph modeling, and privacy-preserving LLM analysis for AI coding agents.",
    meta: [
      ["Role", "Project Manager & Lead Engineer (4-person BoB 15th team)"],
      ["Period", "2026.09 – Present"],
      ["Contribution", "72% of non-merge commits (328/457), ~130/172 merged PRs, 40% surviving lines at HEAD, ~1,500 tests"],
      ["Stack", "Python 3.11–3.13, Neo4j, Cypher, MCP, pytsk3, dissect, Docker, PyInstaller, pytest, Hypothesis"],
      ["Visibility", "Private org repository (patent disclosure & paper in progress; high-level outcomes only)"]
    ],
    sections: [
      {
        heading: "Problem",
        bullets: [
          "AI coding agents execute shell commands, edit files, invoke MCP tools, and spawn subagents directly on a host.",
          "Each product leaves undocumented local state (JSONL transcripts, SQLite databases with compressed Protobuf blobs, CLI logs, caches, lock files) with no standard forensic tooling to verify what occurred or whether records were altered."
        ]
      },
      {
        heading: "Owned Architecture & Components",
        bullets: [
          "Google Antigravity parser (~6,000 LOC): reverse-engineered 26 artifact categories, built 6-source session discovery, 4-level transcript fallback, deleted/rewound session recovery, and multi-record tamper detection.",
          "Shared Neo4j provenance core (~4,800 LOC, 96% owned): W3C-PROV-style graph schema extended by all four agent pipelines (Antigravity, Claude Code, Codex, Cursor), enforcing evidence-status tracking and excluding unestablished edges.",
          "Windows OS correlation framework & disk extraction: base enricher class, eight Windows parsers ($MFT, $UsnJrnl, EVTX, Security, Prefetch, Amcache, BAM, SRUM), and Sleuth Kit (pytsk3) raw disk-image extraction.",
          "DLP masking layer (~7,000 LOC, 100% owned): pseudonymizes sensitive case data across 19 data kinds and 3 masking levels before external LLM queries, with 364 tests including planted-marker leak checks; batched writes reduced case prep on a 49,902-node / 296,522-edge graph from 717 s to 63 s.",
          "Release & QA: loopback-only Docker Neo4j provisioning, one-command MCP setup, single-file PyInstaller Windows build, and graph-verifier scorecards."
        ]
      },
      {
        heading: "Verification & Preliminary Benchmark",
        bullets: [
          "Built a containerized A/B benchmark comparing a graph-backed LLM analyst (Neo4j over MCP) against an LLM reading raw artifacts, with isolated containers and strict run-validity checks.",
          "Preliminary interim-deck results: 100% vs. 94.7% and 93.2% vs. 53.2% accuracy; over 100 repeated queries, the graph-backed analyst produced 1 consistent answer vs. 19 different answers from raw logs.",
          "Designed, specified, reviewed, and verified with AI-assisted coding under test-first and property-testing discipline."
        ]
      }
    ],
    links: []
  },
  {
    id: "antigravity-rewinder",
    domain: "AI FORENSICS / COUNTERFACTUALS",
    status: "public",
    statusLabel: "public",
    title: "Antigravity-Rewinder (agy-rewind)",
    subtitle: "Session rewind and counterfactual intervention tool for local Google Antigravity artifacts.",
    meta: [
      ["Role", "Solo Author (split out from AISI)"],
      ["Period", "2026.10 – 2026.11"],
      ["Size", "~7,666 LOC Python (core, curses TUI, experiment helper) · 9,189 LOC tests (1,048 test cases)"],
      ["Stack", "Python, SQLite, schema-less Protobuf parsing/serialization, curses, mitmproxy, pytest, Hypothesis"],
      ["License", "MIT"]
    ],
    sections: [
      {
        heading: "Capabilities",
        bullets: [
          "Regeneration rewind: rolls a local session back to just before any prompt, model response, or tool decision so the agent regenerates from identical state.",
          "Counterfactual intervention: rewrites past agent observations (file reads, command output/exit codes, web responses, user answers, subagent reports, background-task notifications) and resumes the real agent to observe behavioral divergence.",
          "Safe experimentation: isolated forks with regenerated conversation IDs and private child-subagent copies, --dry-run on all operations, and future-leak checks on background task logs."
        ]
      },
      {
        heading: "Technical Implementation",
        bullets: [
          "Keeps ~10 linked local stores mutually consistent: per-conversation SQLite DB (binary Protobuf step payloads), global catalog DB, full/compact JSONL transcripts, 102,400-byte fixed chunk files (handling multi-byte UTF-8 splits), history, step artifacts, task logs, inter-agent messages, subagents, and lock files.",
          "Schema-less Protobuf editor walks nested messages, replaces target strings, and recomputes every parent length prefix.",
          "Includes a curses timeline scrubber TUI with single-key rewind, edit, and fork operations."
        ]
      },
      {
        heading: "Validation",
        bullets: [
          "Validated against 8 real sessions and live agy 1.5.3; identified and fixed ~30 data-integrity bugs with measured impact (e.g., subagent message misattribution, missed background executions, shared-fork DB corruption).",
          "1,048 test cases with Hypothesis property tests, tracemalloc memory ceilings, and network-blocked test execution. Implemented with AI-assisted coding under strict verification."
        ]
      }
    ],
    links: [
      { label: "GitHub: Antigravity-Rewinder", url: "https://github.com/DeceptiveRat/Antigravity-Rewinder" }
    ]
  },
  {
    id: "agent-board",
    domain: "AI SECURITY / SANDBOXED HARNESS",
    status: "private",
    statusLabel: "private",
    title: "agent-board",
    subtitle: "Containerized multi-agent CTF framework with evidence-gated findings and strict egress isolation.",
    meta: [
      ["Role", "Solo Designer & Architect"],
      ["Period", "2026.11"],
      ["Size", "~6,950 LOC (Python stdlib, Bash, frontend, Docker) · 11,134 LOC tests (1,273 test cases)"],
      ["Stack", "Python stdlib (asyncio), Bash, Docker internal networks, pytest, Hypothesis, sabotage.py"],
      ["Visibility", "Private (pending scrub before public release)"]
    ],
    sections: [
      {
        heading: "Collaboration & Evidence Protocol",
        bullets: [
          "Lets multiple AI coding agents (Claude Code and Google Antigravity CLI) work a single challenge without trusting each other.",
          "Append-only JSONL findings board protected by file locks, fsync, and atomic evidence staging; every claim must attach a reproducible command re-run by another agent (self-verification rejected).",
          "Wrong findings are marked refuted rather than deleted, automatically flagging all direct and transitive dependents as needs-recheck.",
          "Headless runner (~1,100 LOC) handles event-driven wake-ups, stall replacement, time/dollar/token caps, and human escalation when blocked."
        ]
      },
      {
        heading: "Security & Isolation Controls",
        bullets: [
          "One container per agent (8 GB RAM / 4 CPU cap) with read-only challenge and rule mounts verified even under sudo.",
          "Prompt-injection containment: orchestrator relays only IDs and counts between agents and rejects bidirectional/control characters.",
          "Two-layer --no-web egress control: agent web tools disabled plus a Docker internal network whose only exit is a custom stdlib asyncio allow-listing HTTPS CONNECT proxy restricted to model API hosts.",
          "Credentials kept out of images (verified by doctor.sh) and masked with same-length '*' in exported transcripts so SQLite logs remain readable; localhost-only dashboard with strict CSP and DNS-rebinding Host checks."
        ]
      },
      {
        heading: "Verification",
        bullets: [
          "1,273 test cases including Hypothesis property tests, 24 live Docker container checks, and headless-Chrome XSS verification.",
          "Mutation testing via tests/sabotage.py plants 181 named bugs; 179 caught and 2 documented survivors, paired with 10 per-module test-audit checklists.",
          "Designed, specified, reviewed, and verified with AI-assisted coding under strict test-first and mutation-testing discipline."
        ]
      }
    ],
    links: []
  },
  {
    id: "volatility-memory",
    domain: "MEMORY FORENSICS / VOLATILITY 3",
    status: "public",
    statusLabel: "public",
    title: "Volatility 3 Plugins & Heap Reverse Engineering",
    subtitle: "Original Volatility 3 plugins and 4-part memory research series built from controlled Windows RAM dumps.",
    meta: [
      ["Role", "Solo Researcher & Developer"],
      ["Period", "2026.04 – 2026.05"],
      ["Outputs", "note_extractor.py (247 LOC), kakaotalk_credentials.py (213 LOC), 4 Study_Blog write-ups"],
      ["Stack", "Python, Volatility 3, YARA (yara-x / yara-python), Ghidra, Volshell"]
    ],
    sections: [
      {
        heading: "Custom Volatility 3 Plugins",
        bullets: [
          "note_extractor.py: recovers unsaved Windows Notepad text and Ctrl+Z undo history by reverse-engineering Notepad VAD and heap structures. Locates target VADs via the StaticCache.dat font-cache landmark (with bruteforce fallback) and validates undo records against surrounding heap-chunk headers.",
          "kakaotalk_credentials.py: filters VADs by NT heap segment signature, applies YARA structure signatures, follows pointers, and validates extracted KakaoTalk PC login artifacts. Controlled dumps documented credential lifetimes (email persists, password overwritten within seconds, phone clears within ~1 minute)."
        ]
      },
      {
        heading: "End-to-End Malware Memory Triage",
        bullets: [
          "Analyzed a custom downloader + SetWindowsHookExA(WH_KEYBOARD_LL) keylogger (from malware-dev) inside a Windows memory dump using Volatility 3 and Ghidra.",
          "Correlated orphaned process trees, WinINet C2 thread start addresses, IAT references, Amcache/Shimcache/UserAssist execution artifacts, and YARA scans for terminated parent remnants."
        ]
      }
    ],
    links: [
      { label: "GitHub: Custom_Volatility_Utilities", url: "https://github.com/DeceptiveRat/Custom_Volatility_Utilities" },
      { label: "GitHub: Study_Blog (Memory Posts 1–4)", url: "https://github.com/DeceptiveRat/Study_Blog" }
    ]
  },
  {
    id: "ad-intrusion",
    domain: "INCIDENT RESPONSE / HSPACE DF LAB",
    status: "public",
    statusLabel: "public",
    title: "AD Intrusion Lab & Cross-Host Reconstruction",
    subtitle: "Built a multi-host enterprise lab with simulated background noise, then reconstructed the attack from raw disk images.",
    meta: [
      ["Role", "Lab Infrastructure Builder & Investigator (HSPACE DF Lab)"],
      ["Period", "2026.04 – 2026.05"],
      ["Scope", "3 disk images: Ubuntu Apache/PHP (LVM/ext4), Windows MSSQL server, Windows user PC"],
      ["Tools", "The Sleuth Kit (fls, icat), EvtxECmd, MFTECmd, NTFS Log Tracker, Registry Explorer, Python"]
    ],
    sections: [
      {
        heading: "Environment Construction",
        bullets: [
          "Built the Windows user PC and Ubuntu Apache/PHP server with deliberate SQL injection and admin webshell paths.",
          "Wrote a Python IP-aliasing traffic generator (simulate.py) binding multiple source IPs with randomized user agents to produce realistic Apache access logs, then cleaned up residual journald/syslog setup traces."
        ]
      },
      {
        heading: "Attack Chain Reconstructed",
        bullets: [
          "Initial access & pivot: SQLi login bypass -> admin webshell -> PHP source read for DB credentials -> xp_cmdshell local admin creation (Security Event ID 4720).",
          "Escalation & exfiltration: GodPotato (masquerading as spooler binary), failed Mimikatz attempts, comsvcs LSASS MiniDump zipped and exfiltrated over raw PowerShell TCP, followed by lateral SMB share access and cleanup.",
          "Correlated URL-decoded Apache logs from LVM, Sysmon/Security EVTX, $MFT deleted entries, $UsnJrnl/$LogFile transactions, and Shimcache across host clock offsets; explicitly documented unrepairable SRUM and missing Prefetch gaps."
        ]
      }
    ],
    links: [
      { label: "GitHub: Study_Blog (File System Post 2)", url: "https://github.com/DeceptiveRat/Study_Blog" }
    ]
  },
  {
    id: "filesystems",
    domain: "FILE SYSTEMS / PARSING & ANTI-FORENSICS",
    status: "mixed",
    statusLabel: "public + BoB",
    title: "Filesystem Parsers, Carving & Anti-Forensics",
    subtitle: "Hand-parsed on-disk structures, fragmentation-aware carving, and anti-forensics detection across NTFS, EXT4, XFS, and FAT32.",
    meta: [
      ["Scope", "Public utilities (DF_tools, Study_Blog) + private BoB 15th individual & team assignments"],
      ["Period", "2026.03 – 2026.08"],
      ["Stack", "Python, C, PowerShell, xxd, The Sleuth Kit (fls, fsstat, jls, jcat, blkcat), xfs_db, ndisasm"]
    ],
    sections: [
      {
        heading: "Public Tools & Write-ups",
        bullets: [
          "DF_tools (mft_parser.py, 461 LOC): parses raw 1024-byte NTFS FILE records with update-sequence fixup verification, resident/non-resident attribute walks, data-run decoding, and unexplained-byte hex dumps; includes FAT timestamp decoder, C PNG CRC-32 calculator, and byte-offset finder.",
          "Manual FAT32 recovery (Study_Blog): imaged a 4 GB USB drive with dd, hand-parsed MBR, VBR, and LFN/SFN entries via xxd, and recovered 2 deleted text files and 5 JPEGs without relying on the FAT chain."
        ]
      },
      {
        heading: "BoB 15th Coursework (Private)",
        bullets: [
          "XFS: wrote a V1–V5 big-endian superblock parser (195 LOC) and verified CRC32C byte order across 8 on-disk structures; manually recovered data hidden in superblock slack, inode literal-area slack, and nanosecond timestamps (recomputing CRCs with xfs_db crc -r); owned the M1 superblock-slack detector and detector integration in team tool XFS_Flare.",
          "EXT4: recovered a deleted 15,768-byte ELF after 4–5 reboots by locating pre-deletion inodes in the ext4 journal (jls/jcat), decoding extent trees by hand, and trimming slack; conducted a 10-hypothesis loopback study on sub-second timestamp zeroing (9 confirmed).",
          "NTFS: authored wiping-detection rules (W-CNT-001 to 005), a 9-tool Windows wiping dataset, and verification scripts (~3,200 LOC) for team detector BOB15_ntfs-af-detector; ran Petya in a VM, diffed MBR/sectors/MFT, disassembled 16-bit boot code with ndisasm, and verified $Bitmap recovery by SHA-256."
        ]
      }
    ],
    links: [
      { label: "GitHub: DF_tools", url: "https://github.com/DeceptiveRat/DF_tools" },
      { label: "GitHub: Study_Blog (FAT32 Post 1)", url: "https://github.com/DeceptiveRat/Study_Blog" }
    ]
  },
  {
    id: "malware-re",
    domain: "MALWARE & RE / PAY1OAD & BOB",
    status: "public",
    statusLabel: "public",
    title: "Malware Internals & Binary Triage",
    subtitle: "Controlled C implementations of offensive mechanics for detection research, plus static/dynamic binary analysis.",
    meta: [
      ["Role", "Solo Developer (malware-dev) & BoB Analyst"],
      ["Period", "2025.03 – 2026.08"],
      ["Stack", "C, C++, x86/x64 ASM, Win32 API, Ghidra, IDA, JADX, ILSpy, ndisasm"]
    ],
    sections: [
      {
        heading: "malware-dev (Public Educational Repo)",
        bullets: [
          "Windows modules: IAT and trampoline API hooking, 32-bit and 64-bit direct syscalls, DLL and multi-process injection, keylogger, HTTP downloader, and AES/obfuscation helpers.",
          "Linux modules: keylogger with C2 server and data hiding.",
          "Each module includes a dedicated markdown write-up; binaries fed directly into custom Volatility 3 memory forensics scenarios."
        ]
      },
      {
        heading: "Reverse Engineering & Mobile Triage (Private BoB Work)",
        bullets: [
          "Android: reverse-engineered a voice-phishing APK in JADX (17 dangerous permissions, device admin, call redirection, stage-2 APK download), built a Kotlin runtime DEX-loading PoC, and hand-derived fscrypt v2 FBE keys with OpenSSL HKDF and AES-CBC-CTS.",
          "Windows & Linux: analyzed a .NET infostealer in ILSpy, triaged a 5 GB Windows 10 memory dump ('WmiFail': CreateRemoteThread injection + BYOVD driver design), and fixed a PKCS#12 diversifier bug in a public KakaoTalk decryption script."
        ]
      }
    ],
    links: [
      { label: "GitHub: malware-dev", url: "https://github.com/DeceptiveRat/malware-dev" }
    ]
  },
  {
    id: "net-soc",
    domain: "NETWORKING & SOC / PAY1OAD",
    status: "public",
    statusLabel: "public",
    title: "Network Tooling & SOC Lab Curriculum",
    subtitle: "Low-level C packet analysis and fake-internet simulation alongside ELK/Suricata/Zeek SOC engineering.",
    meta: [
      ["Role", "Solo Author (networking-tools) · Pay1oad SOC Track Lead"],
      ["Period", "2024.12 – 2025.12"],
      ["Stack", "C raw sockets, DNS/HTTP, ELK Stack, Filebeat, Suricata, Zeek, Wireshark, MITRE ATT&CK"]
    ],
    sections: [
      {
        heading: "networking-tools (Public)",
        bullets: [
          "Modular raw-socket packet sniffer in C parsing Ethernet, IP, TCP, UDP, DNS, and HTTP headers.",
          "INetSim-style 'Internet Simulator' (fake DNS and HTTP responders) built to observe malware network behavior safely in isolated labs, maintained across releases v1.1–v5.1."
        ]
      },
      {
        heading: "SOC Curriculum & Traffic Analysis",
        bullets: [
          "Led Pay1oad's 4-month SOC project (Project MVP Award), authoring lab guides and study materials covering ELK, Filebeat, Suricata rules, Zeek, and MITRE ATT&CK (LogOn_learning_material).",
          "Completed five malware-traffic-analysis.net PCAP exercises (pcap-analysis-practice) and designed a 5-rule scored SIEM/SOAR detection architecture during BoB."
        ]
      }
    ],
    links: [
      { label: "GitHub: networking-tools", url: "https://github.com/DeceptiveRat/networking-tools" },
      { label: "GitHub: LogOn_learning_material", url: "https://github.com/DeceptiveRat/LogOn_learning_material" },
      { label: "GitHub: pcap-analysis-practice", url: "https://github.com/DeceptiveRat/pcap-analysis-practice" }
    ]
  }
];
