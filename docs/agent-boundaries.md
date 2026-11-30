# Agent Permission Boundaries

Two kinds of agent touch this system. This document states what each may and may not do and
which mechanism enforces it. Where a rule is "documented only", it relies on human review.

## 1. Coding agents (Claude Code, Claude cloud agent, Codex) — build time

| Capability | Allowed? | Enforced by |
|---|---|---|
| Read and edit source, tests, docs and config inside this repo | Yes | — |
| Read `.env`, `.env.*` (except `.env.example`), `*.pem`, `*.key`, `secrets/**` | **No** | `.claude/settings.json` `permissions.deny` and the `secret_guard.py` PreToolUse hook |
| Write content containing credential-like strings | **No** | `secret_guard.py` (PreToolUse), `.githooks/pre-commit`, CI secret scan (Task 4.1) |
| Run `rm -rf`, `git reset --hard`, force-push, push to `main`, `--no-verify` | **No** | `settings.json` deny and `secret_guard.py` Bash checks |
| Merge PRs, change branch protection, delete the repo | **No** | `settings.json` deny (`gh pr merge`, `gh api ... protection`) and GitHub branch protection |
| Deploy anywhere except the local non-prod Docker stack | **No** | `settings.json` deny (`docker push`, `kubectl`, `terraform apply`) and `secret_guard.py` |
| Change `config/approval_thresholds.yaml`, `schemas/`, CI gate thresholds or `.claude/settings.json` | Only when a human asks, and in a PR flagged for approval | `CLAUDE.md` rule and PR review (documented only) |
| Leave lint or config errors in edited files | **No**; the agent is told to fix them | `post_edit_check.py` PostToolUse hook (ruff, YAML and config validation) |
| Commit to a feature branch and open a PR | Yes | — |

The deny lists are a backstop, not a sandbox. A determined command could get around a pattern
match (for example by encoding a path), which is why the CI secret scan and human review stay
mandatory.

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
1. `main` is protected: a PR is required, plus one approval from a member who is not the
   author. Stale approvals are dismissed on a new push. Force-push and deletion are blocked, and
   the rules apply to admins too.
2. The author runs the `pr-safety-review` skill and pastes the verification output into the PR.
3. The reviewer checks the diff against the same checklist. Refusals and caught defects are
   logged in `docs/agent-review-log.md`.
4. CI (Task 4.2) runs ruff, pytest, the guardrail check, the retry and security probe, and the
   evaluation gate. Once it is a required check, a failing gate blocks the merge.

## 4. Setup per clone (humans)
```bash
git config core.hooksPath .githooks       # enable the pre-commit secret and lint hook
python scripts/verify_agent_guardrails.py  # proves hooks and deny rules work
```
The Claude Code hooks call `python` on PATH. On Windows, run Claude Code from a shell where
`python` resolves to Python 3.12.
