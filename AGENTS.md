# AGENTS.md - Safety Rules for AI Agents

## CRITICAL: Data Protection Rules

**These rules are NON-NEGOTIABLE and apply to ALL agents working on this project.**

1. **NEVER use `rm`, `del`, `delete`, `unlink`, or any destructive command** on any file in this project
2. **NEVER use `git clean`, `git reset --hard`, or `git checkout .`** to discard data
3. **NEVER overwrite existing log/data files** — always write to new files or append
4. **NEVER use `DROP`, `DELETE`, `TRUNCATE`** or equivalent destructive database operations
5. **NEVER modify or truncate downloaded log data** — raw data must remain intact
6. **NEVER use `--force` flags** on any operation that could destroy data
7. **When in doubt, create a backup first** before any operation that touches data files

## File Operations

- **Creating files**: OK
- **Appending to files**: OK
- **Reading files**: OK
- **Editing code/config files**: OK
- **Deleting ANY file**: FORBIDDEN
- **Overwriting data files**: FORBIDDEN

## Purpose

This project extracts audit logs from Google Workspace that exceed the UI export limits (10,000 / 100,000 rows). The data is forensic evidence and must be preserved with full integrity.
