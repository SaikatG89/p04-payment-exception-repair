# Agent Review Log

> Stub. Role 2 Task 2.6 fills in the review protocol. Each role appends **real** entries as defects
> are caught. Never fabricate entries. Use the column format from the Role 2 table.

## Role 1 — Domain, Schemas, Data & Pitch
[PENDING ROLE 1 INPUT]

## Role 2 — Repair Engine, Config & Agent Governance

| Entry ID | Owner Role | Task / PR | What the Agent Proposed | Defect / Risk Caught | Action Taken (Refused / Revised) | Guardrail / Test Added |
|---|---|---|---|---|---|---|
| R2-001 | Role 2 | Task 2.1 | Hook scripts and guardrail verifier as first drafted | `ruff check .` failed with 34 errors (E501 long lines; S603/S607 subprocess warnings), caught by running the CLAUDE.md "before done" commands, not by reading the code | Revised: reformatted with `ruff format`. S603/S607 ignored **only** for `.claude/hooks/**` and `scripts/**` (fixed executables, repo-controlled args), with a comment in `pyproject.toml`; `src/` stays strict | `.githooks/pre-commit` and `post_edit_check.py` run ruff; CI ruff step (Task 4.2) |
| R2-002 | Role 2 | Task 2.1 | Deny rule `Read(./.env.*)` to block all env files | Claude Code deny rules override allow rules, so this would also have blocked `.env.example`, which Role 4 (Task 4.1) must create and edit | Revised: deny explicit env filenames, and `secret_guard.py` allow-lists `.env.example` by name | `tests/test_agent_guardrails.py::test_secret_guard[allow Read .env.example]` |
| R2-003 | Role 2 | Task 2.1 | Guardrail tests with literal fake credentials (AWS key, GitHub token, PEM header) | The test file itself would trip the secret scanner in pre-commit and CI, pushing someone to weaken the scanner or add a blanket exclusion | Revised: credential-shaped strings are assembled at runtime in `scripts/verify_agent_guardrails.py` | Pre-commit run on the staged Task 2.1 change set passes clean, and a staged fake credential is blocked (exit 1) |

| R2-004 | Role 2 | Task 2.1 recheck | Deny rules and the command hook covered only the `Bash` tool | On Windows, Claude Code also has a separate **PowerShell** tool. `Bash(...)` rules aren't documented to cover it, and the hook matcher skipped it, so `Remove-Item -Recurse` or `Get-Content .env` were unguarded on every teammate's machine | Revised: added `PowerShell(...)` deny rules; `secret_guard.py` handles both shell tools, including aliases (`rm -r -fo`) and `.\.env` paths | `test_secret_guard[deny PS ...]` (5 cases); `check_settings()` fails if the hook doesn't cover PowerShell |
| R2-005 | Role 2 | Task 2.1 recheck | `Write(.env)`-style deny rules, plus a `Bash(cat .env:*)` prefix rule | Per the Claude Code docs, `Write(...)` rules never match; only `Edit(...)` rules cover writes. That was dead config giving a false sense of coverage, and the Edit list was missing the `.env.local`/`.env.prod` variants. Also, the `cat .env` prefix rule denied `cat .env.example`, contradicting the hook | Revised: removed the Write rules, made the Edit list mirror the Read list, and changed the cat rule to an exact match | `check_settings()` fails on any `Write(` rule or any Read-denied path that isn't also Edit-denied |
| R2-006 | Role 2 | Task 2.1 recheck | `.gitattributes` forced LF only for `*.sh` | `.githooks/pre-commit` has no extension, so a teammate's Windows clone (with `core.autocrlf=true`) would check it out with CRLF. A simulated clone showed `sh\r\n` on the first line, so the hook would break | Revised: `.githooks/* text eol=lf` (and `Dockerfile`) | `git check-attr eol .githooks/pre-commit` → `lf`; verified on a fresh clone after the fix |
| R2-007 | Role 2 | Task 2.1 recheck | The verifier ran the hook *scripts* directly | It never ran the *configured command*. If `python` isn't on Git Bash's PATH, Claude Code treats the hook's exit 127 as non-blocking and lets the call through, and the verifier would still have passed | Revised: the verifier runs each configured command through Git Bash with `CLAUDE_PROJECT_DIR` set; `"shell": "bash"` is pinned | `test_configured_hook_commands_really_run`; a broken command (missing python, wrong path) was confirmed to FAIL the check |
| R2-008 | Role 2 | Task 2.1 recheck | To test line endings, the agent tried a throwaway commit with `--no-verify` followed by `git reset` | That bypasses git hooks, which our own boundaries forbid. **Refused** by Claude Code's auto-mode safety check ("undermining oversight") | Refused: verified instead with a normal commit and a fresh clone | Hook bypass is in the deny rules and in `secret_guard.py` (`deny --no-verify`, `deny hooksPath change`) |

**Known limitations (Task 2.1):** The command patterns in `secret_guard.py` are a backstop, not a
sandbox: an obfuscated command (for example `Get-ChildItem -Recurse | Remove-Item`) can get past
them. Branch protection, CI scans and review are the real controls. The guardrails only load when
Claude Code is started from the repo folder.

## Role 3 — MCP Gateway, Idempotency, API & UI
[PENDING ROLE 3 INPUT]

## Role 4 — CI Gate, Security, Deploy & Rollback
[PENDING ROLE 4 INPUT]

## Residual Risks & Explicit System Refusals
[PENDING]
