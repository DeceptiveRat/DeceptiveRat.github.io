# Seungsu Kim (DeceptiveRat)
**Digital Forensics, OS Internals & Systems Security**

Ground truth does not live in abstract logs—it lives at the lowest layers of the operating system. I focus on file system internals, memory forensics, malware analysis, and intrusion reconstruction, preferring to verify artifacts from the byte level up and build custom tooling when automated suites fall short.

---

## Focus Areas
- **File System & Memory Forensics:** NTFS, EXT4, XFS, FAT internals, Volatility 3, custom Python parsers and carvers.
- **Incident Reconstruction & Threat Analysis:** Cross-correlating disk, memory, registry, and event logs across Windows/AD and Linux environments.
- **Malware & Reverse Engineering:** PE internals, Windows API, hooking/injection mechanics, assembly-level triage.
- **Forensic & Security Tooling:** Reproducible analysis harnesses, provenance graphs, and low-level network/system utilities in C and Python.

---

## Selected Work

### AI Coding Agent Forensic Provenance (BoB 15th Track Project)
Led the architecture and development of a forensic analysis pipeline that extracts local AI coding agent artifacts, correlates them with Windows OS artifacts (`$MFT`, `$UsnJrnl`, `Prefetch`, `SRUM`, `EVTX`, `Amcache`), and reconstructs end-to-end execution provenance in Neo4j alongside a privacy-preserving masking layer. *(Private research repository)*

### Enterprise AD Intrusion Simulation & Disk Reconstruction — HSPACE DF Lab
Built a multi-host Active Directory and Linux web server lab with simulated production traffic, then reconstructed a full compromise chain (webshell → MSSQL → GodPotato → LSASS dump → SMB exfiltration) directly from raw disk images and filesystem journals.
→ [Read Write-up](https://github.com/DeceptiveRat/Study_Blog)

### Low-Level Filesystem Carving & Memory Forensics Research
Authored technical write-ups and custom Python parsers covering FAT/EXT4/NTFS file carving, XFS superblock and inode slack inspection, Petya MBR recovery, Volatility 3 keylogger analysis, and raw heap buffer recovery (Notepad undo state, KakaoTalk desktop artifacts).
→ [Explore Study_Blog](https://github.com/DeceptiveRat/Study_Blog)

### Malware Internals & SOC Training Projects — Pay1oad
Built a 4-month malware analysis and development lab covering API hooking, DLL injection, and direct syscalls (`malware-dev`), and led the club's SOC project covering ELK, Suricata, Zeek, and MITRE ATT&CK (`LogOn_learning_material`, Project MVP Award).
→ [malware-dev](https://github.com/DeceptiveRat/malware-dev) · [LogOn_learning_material](https://github.com/DeceptiveRat/LogOn_learning_material)

### Low-Level Systems & Tooling
- **C Packet Sniffer:** Custom packet capture and protocol inspection tool written in C.
- **agent-board:** Isolated Docker-based multi-agent execution harness with proxy allowlisting and an adversarial self-test suite.

---

## Experience & Education
- **Best of the Best (BoB) 15th** — Digital Forensics Track *(2026.07 – Present)*
- **HSPACE Digital Forensics Lab** — Researcher *(2026)*
- **Gachon University** — B.S. in Software Engineering *(GPA 4.25 / 4.5)*
- **Pay1oad Security Club** — Project Lead & MVP Award Recipient *(2025)*

**Languages:** Korean (Native) · English (Native-level fluency) · German (Conversational)

---

## Links & Contact
- **GitHub:** [github.com/DeceptiveRat](https://github.com/DeceptiveRat)
- **Email:** 0101087ssk@gmail.com
