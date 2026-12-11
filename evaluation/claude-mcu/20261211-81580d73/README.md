# Claude Code MCU placement and routing receipt

This directory archives one independent live LCEDA Pro run of the `mcu-2l` case. The placement harness was Claude Code with a strict JSON action schema and an empty MCP configuration. Claude only selected one offset from the bounded candidate list. LCEDA Pro performed placement preview, copy creation, DRC, routing, save, reopen, source-integrity checks, and manufacturing export.

- Run ID `81580d7352784943be4bae45fa749f70`
- Harness `claude`
- Reported model `claude-opus-4-6`
- CLI `2.1.90 (Claude Code)`
- Bridge `0.6.0`, packaged-entry SHA `2acd11c69c395eae1ad71041cfc5b6692eca040936ca32da198c5858a9038e7d`
- Decisions `0 mil` with 1 DRC conflict, `80 mil` with 2 DRC conflicts, then `-45 mil` with 0 conflicts
- Result `16` target nets connected, `0` remaining ratlines, `0` post-route DRC violations, `25` verified designators

The archived receipt can be rechecked without EDA with `python companion/chatelectra.py --runs <directory-containing-journal> verify 81580d7352784943be4bae45fa749f70` when placed back into its original run directory. The repository verifier checks the archived report, all candidate decisions, output hashes, images, manufacturing files, and Claude identity fields.

The full temporary EDA project remains outside the repository at the local run pool recorded in the task log. This archive excludes the temporary project container and host logs. UUIDs in the receipt are fixture and copy identifiers needed for replay and audit.
