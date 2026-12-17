# Changelog

All notable changes to this project are documented here.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-11-02

### Added
- XML reader and decoder for the GSBC EEPROM dump (5 slots, 20-byte header + 40 × 6-byte samples).
- tkinter GUI with Events and Cover tabs.
- Dependency-free PDF report: cover page, one page per event, decoding notes.
- Prompts for *Extraction Location*, *Extraction Performed by* and free-text *Notes*
  (GUI dialog and command-line options).
- Command-line interface (`-o`, `-l`, `-p`, `-n`, `--notes-file`).
- Unit tests, GitHub Actions CI, synthetic example data, decoding documentation.
