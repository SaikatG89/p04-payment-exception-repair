# Agent Permission Boundaries

Two kinds of agent touch this system. This document states what each may and may not do, and
which mechanism enforces it. Where a rule says "documented only", it relies on human review.

## 1. Coding agents (Claude Code, Claude cloud agent, Codex) — build time

| Capability | Allowed? | Enforced by |
|---|---|---|
| Read and edit source, tests, docs and config inside this repo | Yes | — |
| Read or edit `.env` and its variants (`.env.local`, `.env.prod`…), `.envrc`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `secrets/**`. `.env.example` is allowed. | **No** | `Read(...)` and `Edit(...)` deny rules in `.claude/settings.json` (`Edit` also covers Write, MultiEdit and NotebookEdit), plus the `secret_guard.py` PreToolUse hook (which also checks Grep globs) |
| Write credential-like strings or real-looking email addresses (PII) | **No** | `secret_guard.py` (PreToolUse), `.githooks/pre-commit`, CI secret scan (Task 4.1) |
| Destructive commands: `rm -rf`, `Remove-Item -Recurse`, `git reset --hard`, `git clean`, force-push (including `+refspec`), pushing to `main` | **No** | `Bash(...)` **and** `PowerShell(...)` deny rules, plus `secret_guard.py` for both shell tools |
| Bypass or reconfigure git hooks (`--no-verify`, `core.hooksPath`) | **No** | Deny rules and `secret_guard.py` |
| Merge PRs, edit repo settings or secrets, call `gh api` with write methods, change branch protection | **No** | Deny rules, `secret_guard.py` and GitHub branch protection |
| Deploy anywhere except the local non-prod Docker stack (`docker push`, `kubectl`, `terraform apply`, prod flags) | **No** | Deny rules and `secret_guard.py` |
| Change `config/approval_thresholds.yaml`, `schemas/`, CI gate thresholds or `.claude/settings.json` | Only when a human asks, in a PR flagged for approval | `CLAUDE.md` rule and PR review (documented only) |
| Leave lint or config errors in edited files | **No**; the agent is told to fix them | `post_edit_check.py` PostToolUse hook (ruff, YAML and config validation) |
| Start a task whose inputs aren't merged to `main` | **No**; stop and tell the human | `CLAUDE.md` rule and the `task-workflow` skill (documented only) |
| Commit to a feature branch and open a PR | Yes | — |

The deny rules and hooks are layered on purpose. Claude Code enforces deny rules itself, so they
hold even if a hook fails. The hooks catch variants a prefix rule can't, such as reordered flags,
chained commands, PowerShell aliases and file contents. Neither is a sandbox: a deliberately
obfuscated command could get past the pattern checks, which is why the CI scans and human
review remain mandatory.

### How the hooks run, and how they can fail
- Claude Code runs the hooks through **Git Bash** (`"shell": "bash"` is pinned in
  `settings.json`), using `python` from that shell's PATH. Git for Windows is required.
- A hook that exits with code **2** blocks the call. Claude Code treats **any other non-zero exit**
  (for example 127, "python not found") as a non-blocking error and lets the call through. In
  other words, a broken hook **fails open**. `python scripts/verify_agent_guardrails.py` runs the
  hook commands exactly as configured to catch this, so run it on every machine.
- Project settings, including the hooks, load only when Claude Code is **started from the repo
  folder**. A session started in a parent folder has none of these guardrails.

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
git config core.hooksPath .githooks        # enable the pre-commit secret, PII and lint hook
python scripts/verify_agent_guardrails.py  # expect "0 failed"
```
Then always start Claude Code from the repo folder.
