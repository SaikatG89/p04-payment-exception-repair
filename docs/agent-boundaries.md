# Agent Permission Boundaries

Two kinds of agent touch this system. This document states what each may and may not do, and
which mechanism enforces it. Where a rule says "documented only", it relies on human review.

## 1. Coding agents (Claude Code, Claude cloud agent, Codex) — build time

| Capability | Allowed? | Enforced by |
|---|---|---|
| Read and edit source, tests, docs and config inside this repo | Yes | — |
| Read, edit or search `.env` and its variants, `.envrc`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `secrets/**`, `.npmrc`, `.pypirc`. `.env.example` is allowed. Covers every route: tools, shell arguments (`cat secrets/x`, `git diff --no-index … secrets/x`), wildcards (`cat .env*`), Grep folders and globs, recursive searches from the repo root (`grep -r … .`, `Get-ChildItem -Recurse \| Get-Content`), and Windows name tricks (`.env::$DATA`, `.env `) | **No** | `Read(...)` and `Edit(...)` deny rules (`Edit` also covers Write, MultiEdit and NotebookEdit), the `secret_guard.py` PreToolUse hook, and `.gitignore` (Grep and ripgrep skip ignored secrets) |
| Read local credential stores outside the repo: `~/.ssh`, `~/.aws`, `~/.azure`, `~/.kube`, `~/.gnupg`, `~/.git-credentials`, `~/.netrc`, the GitHub CLI's `hosts.yml` | **No** | `Read(~/...)` deny rules and `secret_guard.py` |
| Print secrets into the session: `gh auth token`, `--show-token`, `git credential`, `printenv`, bare `env`/`set`, `Get-ChildItem env:`, echoing a `*TOKEN*`/`*SECRET*`/`*PASSWORD*` variable | **No** | Deny rules and `secret_guard.py` |
| Put a credential in a file or a command line: known token formats, `KEY = "<random>"`, unquoted `KEY=<random>` in config files, `Bearer <random>`; or a real-looking email (PII) in a file | **No** | `secret_guard.py` (PreToolUse), `.githooks/pre-commit`, CI secret scan (Task 4.1) |
| Destructive commands: `rm -rf`, `Remove-Item -Recurse`, `del /s`, `git reset --hard`, `git clean`, force-push (including `+refspec`), pushing to `main` | **No** | `Bash(...)` **and** `PowerShell(...)` deny rules, and `secret_guard.py` for both shell tools |
| Discard uncommitted work: `git checkout -- .`, `git restore` (except `--staged`), `git switch --discard-changes`, `git stash drop/clear`, `git branch -D` | **No** | `secret_guard.py` and deny rules |
| Skip or rewire git hooks: `--no-verify`, `git commit -n`, `git -c core.hooksPath=…`, `git config core.hooksPath`, shell writes to `.git/config`, `.git/hooks/`, `.githooks/` or `.claude/`, and any edit inside `.git/` | **No** | Deny rules (`Edit(**/.git/**)`) and `secret_guard.py` |
| Approve a PR (`gh pr review --approve`), run a workflow (`gh workflow run`), merge PRs; edit repo settings, secrets or variables; disable workflows; write through `gh api` (`-X PUT/POST/PATCH/DELETE`, implicit POST via `-f`/`-F`/`--input`, GraphQL mutations or `query=@file`) | **No**. Approving is the human check branch protection relies on | Deny rules, `secret_guard.py` and GitHub branch protection |
| Deploy anywhere except the local non-prod Docker stack (`docker push`, `kubectl`, `terraform apply`, prod flags) | **No** | Deny rules and `secret_guard.py` |
| Edit its own guardrails and the safety-critical contracts: `.claude/**`, `.githooks/**`, `CLAUDE.md`, `.github/workflows/**`, `config/approval_thresholds.yaml`, `schemas/**` | **Only with a human's approval each time** | `ask` rules: Claude Code prompts the human before every such edit |
| Run with permission checks switched off (`--dangerously-skip-permissions`) | **No** | `disableBypassPermissionsMode: "disable"` |
| Leave lint, YAML, config or JSON Schema errors in edited files | **No**; the agent is told to fix them | `post_edit_check.py` PostToolUse hook |
| Start a task whose inputs aren't merged to `main` | **No**; stop and tell the human | `scripts/check_task_deps.py`, the `task-workflow` skill and `CLAUDE.md` |
| Commit to a feature branch and open a PR | Yes | — |

The deny rules and hooks are layered on purpose. Claude Code enforces deny and ask rules itself,
so they hold even if a hook fails. The hooks catch variants a prefix rule can't: reordered flags,
chained and multi-line commands (line continuations are joined and each simple command is
checked separately), git global options (`git -C dir push --force`), PowerShell aliases and
file contents. Neither layer is a sandbox. A deliberately
obfuscated command (for example `Get-ChildItem -Recurse | Remove-Item`, or a script that does the
dangerous thing internally) could still get through, which is why the CI scans and human review
remain mandatory.

### How the hooks run, and how they can fail
- Claude Code runs the hooks through **Git Bash** (`"shell": "bash"` is pinned in
  `settings.json`). Git for Windows is required.
- A hook that exits with code **2** blocks the call. Claude Code treats **any other non-zero exit**
  (for example 127, "python not found") as a non-blocking error and lets the call through. So
  each hook starts through `.claude/hooks/run_hook.sh`, which tries the repo's `.venv`, then
  `py`, `python3` and `python` (each must really run Python 3.10+, which rules out the Windows
  Store stub). If none works, it **blocks** (exit 2) and says why.
- If `secret_guard.py` itself hits an unexpected error or malformed input, it **blocks** (fails
  closed) and reports the error.
- `python scripts/verify_agent_guardrails.py` runs the configured hook commands the way a normal
  Claude Code session would, with the venv **not** on PATH. It also proves the launcher blocks
  when no Python exists, and checks that the pre-commit hook is switched on. Run it on every
  machine.
- Project settings, including the hooks, load only when Claude Code is **started from the repo
  folder**. A session started in a parent folder has none of these guardrails. After the first
  launch, check `/permissions` (the deny and ask rules should be listed) and `/hooks`.

### Public repo: treat hook changes as code you execute
This repo is public, and project hooks run repo code on your machine whenever Claude Code opens
the folder. Before opening Claude Code on someone else's branch, read the changes to
`.claude/`, `.githooks/` and `CLAUDE.md`. Never open Claude Code on an unreviewed PR from an
outside fork.

## 2. Runtime agents and tools (MCP gateway) — run time

| MCP tool | Required scope | Can it move money? | Extra checks |
|---|---|---|---|
| `lookup_reference_data` | `payments:read` | No | Read-only mock reference data |
| `queue_second_person_approval` | `payments:queue_approval` | No | Writes to the approval queue only |
| `submit_repaired_payment` | `payments:submit` | Yes (mock ledger) | Re-checks thresholds and beneficiary diff, requires `approval_record_id` when applicable, idempotency key enforced |

- Tokens are injected through environment variables and `src/security/secrets_provider.py`.
  They are never in code, logs or agent context.
- No runtime component uses an LLM to decide a repair. Repairs are deterministic, driven by
  `config/repair_rules.yaml`.
- Every tool call writes a masked audit event (`schemas/audit_event.schema.json`).

## 3. How human review gates every merge
1. `main` is protected: a PR is required, plus one approval from a collaborator other than the
   author. Approvals are dismissed when new commits are pushed, all review conversations must be
   resolved, and force-push and deletion are blocked. The rules apply to admins too.
2. The author runs the `pr-safety-review` skill and pastes the verification output into the PR.
3. The reviewer checks the diff against the same checklist. Refusals and caught defects are
   logged in `docs/agent-review-log.md`.
4. CI (Task 4.2) runs ruff, pytest (which includes these guardrail tests), the retry and security
   probe, and the evaluation gate. Once the CI check is required, a failing gate blocks the merge.

## 4. Setup per clone (humans)
```bash
python -m venv .venv && source .venv/Scripts/activate   # macOS/Linux: .venv/bin/activate
pip install -e ".[dev]"
git config core.hooksPath .githooks        # enable the pre-commit secret, PII, lint and schema hook
python scripts/verify_agent_guardrails.py  # expect "0 failed"
```
Then always start Claude Code from the repo folder.
