# Task 2.1 — Repo Standards, Skills, Hooks & Agent Boundaries

| Owner | Branch | PR | Date |
|---|---|---|---|
| Role 2 | `r2/task-2.1-standards` | not opened yet | 2026-11-30 |

## In short
The repo now has the rules and guardrails every Claude Code session on the team works under:
- `CLAUDE.md`: the project rules every agent reads on each run
- deny rules and hooks that stop an agent from reading secrets, writing credentials or personal
  data, or running destructive commands, in both Bash and PowerShell
- `ask` rules that make Claude Code get a human's approval before an agent edits its own
  guardrails or the safety-critical config
- three reusable skills
- a deterministic dependency gate
- a verifier that proves all of this works on your own machine

The task went through three review rounds: two of my own, and one by an independent reviewer
agent given only the code. Together they logged 21 entries (R2-001 to R2-021). All
high-severity findings are fixed; six medium and low findings are deferred to a follow-up PR
(see Known limitations). There is no business logic yet; that starts in Task 2.2.

## Dependencies
- **Needed (inputs):** none. The Role 2 guide says "start immediately".
- **Follow-up owed:** once Role 1 merges Task 1.1 (BRD) and 1.2 (schemas), re-sync field names in
  `CLAUDE.md`, the skills and `docs/team-conventions.md`. In particular, settle whether `creditor_id`
  is a real field (see the open questions in [README.md](README.md)).
- **Provides (outputs):**
  - Every coding task (2.2–2.5, 3.1–3.5, 4.1–4.5) runs under these rules and hooks.
  - Task 4.1 checks itself against `.claude/settings.json` and `docs/agent-boundaries.md`.
  - Task 2.6 builds on the review-log entries.
  - Task 4.2 runs the guardrail and tracker tests in CI.
- **Contracts this task sets for later tasks:**
  - **Task 2.2** must make `python -m src.config.loader --check` work, exiting non-zero on invalid
    config. The post-edit hook and the pre-commit hook already call it.
  - **Task 4.1:** secrets are read only through `src/security/secrets_provider.py`, and
    `.env.example` is the only env file an agent may read or edit.
  - **Task 4.2:** CI must run `ruff check .`, `pytest` and `python scripts/verify_agent_guardrails.py`.
  - **Every task** starts with `python scripts/check_task_deps.py <id>` and ships a handover doc.

## What was delivered
| File | What it does | Who uses it |
|---|---|---|
| `CLAUDE.md` | The rules every Claude session loads (92 lines): architecture, seven non-negotiables (rules only in config, fail closed, strict `>` threshold, deterministic idempotency key and no randomness in anything reproducible, synthetic data, no secrets or PII), Python conventions (Pydantic v2, `Decimal` money, UTC timestamps, dependency rule), the start/finish routine, verification commands and PR standards | Every teammate's agent, automatically |
| `.claude/settings.json` | **Deny:** secret files and home credential stores (Read and Edit); destructive, work-discarding, secret-printing and oversight-bypassing commands, for **Bash and PowerShell**. **Ask:** edits to `.claude/`, `.githooks/`, `CLAUDE.md`, CI workflows, `approval_thresholds.yaml` and `schemas/` need human approval. Bypass mode is disabled. Wires two hooks via Git Bash | Claude Code, automatically |
| `.claude/hooks/secret_guard.py` | Runs before every tool call. Blocks secret files and folders (by tool, shell argument, wildcard, Grep folder or glob, recursive repo-root search, Windows name tricks), credentials, real-looking emails (PII), dangerous, work-discarding or secret-revealing commands, hook bypasses, edits inside `.git/`, and agent PR approvals. Shell commands are split into simple commands (line continuations joined, quotes respected) before checking. Blocks rather than allows if it hits an error itself (fails closed). Its `--staged` mode serves the git hook, and also reads UTF-16 files | Claude Code and the pre-commit hook |
| `.claude/hooks/run_hook.sh` | Starts each hook with a working Python (repo `.venv`, then `py`/`python3`/`python`, each verified), and **blocks** if none exists. Without it, a missing Python would let every call through | Claude Code, automatically |
| `.claude/hooks/post_edit_check.py` | Runs after every edit: ruff on Python, YAML and config validation on `config/*.yaml`, JSON Schema validation on `schemas/*.json` | Claude Code |
| `.githooks/pre-commit` | The same secret/PII scan, ruff, schema validation and config check on human commits | Everyone, after one-time setup |
| `.claude/skills/add-repair-rule/` | Checklist for adding or changing repair rules and thresholds safely | Role 2 (2.2–2.5), Role 4 (4.3) |
| `.claude/skills/pr-safety-review/` | 20-point PR checklist: rules in config, fail closed, thresholds, idempotency, secrets/PII, contracts, dependencies, task gate | Everyone, before opening or approving a PR |
| `.claude/skills/task-workflow/` | `start`: runs the dependency gate and stops if it's blocked. `finish`: writes the handover doc and updates the tracker | Everyone |
| `scripts/check_task_deps.py` | **Dependency gate.** Exit 0 = ready, 1 = blocked (shows what's missing and what could start instead), 2 = tracker or git error. Trusts only what is merged on `origin/main` | Everyone, before every task |
| `docs/tasks/README.md` | Tracker: all 25 tasks with dependencies, outputs, status and handover links | Everyone |
| `docs/agent-boundaries.md` | What agents may and may not do, how each rule is enforced, how the hooks can fail | Role 4 (security evidence, 4.1), panel Q&A |
| `scripts/verify_agent_guardrails.py` | Proves the settings, the hook logic (134 block/allow cases), raw UTF-8 input handling, fail-closed behaviour, the *real* hook wiring through Git Bash (venv not on PATH), the launcher blocking without Python, that the pre-commit hook is switched on, and post-edit lint and schema checks | Everyone (setup), Role 4 (CI) |
| `tests/test_agent_guardrails.py`, `tests/test_task_tracker.py` | The same checks as pytest tests (147 tests, about 14 s), so CI enforces them | Role 4 (CI) |
| `docs/agent-review-log.md` | Role 2 entries R2-001 to R2-021 | Task 2.6, every member's Q&A |
| `pyproject.toml`, `.python-version` | Python 3.12+ (3.12 recommended); ruff now enforces type hints (`ANN`) | Everyone |
| `.gitattributes`, `.gitignore`, `README.md`, `docs/team-conventions.md` | LF line endings for hooks and scripts; more secret files ignored (so Grep and git skip them); setup steps; working-agreement rules | Everyone |

## How to use it

### One-time setup (everyone, after this PR merges)
```bash
git switch main && git pull
python -m venv .venv && source .venv/Scripts/activate   # macOS/Linux: .venv/bin/activate
pip install -e ".[dev]"
git config core.hooksPath .githooks
python scripts/verify_agent_guardrails.py               # must end with "0 failed"
```
- **Requirements:** Python 3.12, Git for Windows (Git Bash), and `python` working inside Git Bash
  (`which python` should print a path).
- **Always start Claude Code from the repo folder** (open that folder in VS Code, or `cd` into it
  before running `claude`). Otherwise none of these guardrails load.
- **After the first launch, confirm the guardrails loaded:** run `/permissions` (the deny and ask
  rules should be listed) and `/hooks` (PreToolUse and PostToolUse should be listed).
- **If Claude Code blocks every action with "no working Python found":** the launcher couldn't
  find Python, so it blocks rather than letting calls through unchecked. Create the venv
  (`python -m venv .venv`) and try again.
- **If the verifier reports `pre-commit hook is OFF`:** run `git config core.hooksPath .githooks`.
- **If it reports `SKIP ... no .venv`:** create the venv, or the post-edit lint can't run.

### Every task
1. `python scripts/check_task_deps.py <id>` (or `/task-workflow start <id>`). **Exit 1 means stop.**
2. Work on a branch named `r<role>/task-<id>-<slug>`.
3. Before the PR, run `ruff check .`, `pytest -q` and `python scripts/verify_agent_guardrails.py`,
   then `/pr-safety-review`.
4. `/task-workflow finish <id>` writes the handover doc and sets the tracker row to `Merged`, which
   takes effect when the PR merges.
5. Open the PR. A different teammate approves it.

### When a guardrail stops you or your agent
| You see | Why | What to do |
|---|---|---|
| Claude Code asks you to approve an edit to `.claude/`, `CLAUDE.md`, `schemas/`, CI or `approval_thresholds.yaml` | These files control safety; a human signs off on each change | Read the diff, then approve or reject it |
| `Blocked: '...' is a secret/sensitive path` | Secrets stay out of agent context | Placeholders go in `.env.example`; edit real values in `.env` yourself |
| `Blocked write: content looks like a credential` | Hardcoded secret | Read it from the environment via `secrets_provider.py` (Task 4.1). In tests, use `test-...` placeholder values |
| `Blocked write: real-looking email address at ...` | Possible PII | Use synthetic addresses such as `ops.analyst@bank.example` |
| `Blocked ... command (printing credentials / dumping environment variables)` | Would put secrets into the session | Don't print secrets; check that a variable is *set* without showing its value |
| `Blocked ... command (recursive delete / discarding uncommitted work / hard reset / git clean)` | Could destroy your work | Do it yourself if you really mean it |
| `Blocked ... command (force push / push to main / merge ... via gh / GitHub API write call)` | Bypasses review | Push a branch and open a PR |
| `Blocked: secret_guard could not check this call` | The guard hit an error and blocked to be safe | Report it to Role 2 with the message |
| `ruff failed on ...` or `Invalid JSON Schema in ...` right after an edit | Lint or schema error | The agent should fix it |

The deny rules, hooks and ask rules limit the **agent**. Branch protection limits **everyone**, owner included.

### Notes per role
- **Role 1:**
  - Schema edits will prompt you for approval; that's intended.
  - Synthetic email addresses must use reserved domains (`bank.example`, `example.com`, `*.test`).
  - Bring the three open questions in [README.md](README.md) to the contract review.
- **Role 2:** Task 2.2 must make `python -m src.config.loader --check` work. Use `/add-repair-rule`
  for every rule change.
- **Role 3:**
  - MCP tokens come from `secrets_provider.py`.
  - Audit logs mask account identifiers to the last 4 characters.
  - Never regenerate the idempotency key. Items 8–11 of `/pr-safety-review` check all three.
- **Role 4:**
  - Task 4.1 can cite `docs/agent-boundaries.md` and the deny and ask rules as the agent
    access-boundary evidence.
  - Task 4.2's CI should run `pytest` and the verifier. Workflow edits will prompt for approval.
  - Making the CI check *required* is a human step for the repo owner.

## Verification evidence (2026-11-30, on the task branch)
| Check | Result |
|---|---|
| `ruff check .` (now including the type-hint rule) | All checks passed |
| `pytest -q` | 146 passed, 1 failed in 13.7 s. The failure is `test_pre_commit_hook_is_enabled_in_this_clone`, because Role 2's clone hadn't run `git config core.hooksPath .githooks` yet (the agent is not allowed to) |
| `python scripts/verify_agent_guardrails.py` | 139 passed, 1 failed (the same hooksPath check), 0 skipped. Includes 134 hook-logic cases, raw UTF-8 and fail-closed process checks, and the configured hooks via Git Bash **with the venv removed from PATH** |
| Launcher with no usable Python (`HOOK_PYTHON_CANDIDATES` forced empty, no `.venv`) | Exit 2: "Blocked: no working Python found…". The old configuration returned 127, which Claude Code treats as allow |
| Independent review's 34 high-severity inputs, rerun against the fix | 34 of 34 blocked; 0 of 32 normal developer commands wrongly blocked; 0 regressions in the earlier cases |
| Same check with a deliberately broken hook command (`pythonx`, wrong path) | Correctly reported as FAIL |
| `python scripts/check_task_deps.py 2.2` against the real `origin/main` | `BLOCKED: 3 of 3 inputs are not merged` (exit 1); suggests 1.1, 2.1, 3.1, 4.1 |
| `.githooks/pre-commit` on this change set | Passed |
| `.githooks/pre-commit` with a staged prefixed-key credential, a real-looking email, or an invalid schema | All blocked (exit 1) |
| Simulated Windows checkout (`core.autocrlf=true`) of `.githooks/pre-commit` | LF (`sh\n`) |
| Claude Code skill discovery | Claude Code listed all three project skills, with their descriptions, once the session worked inside the repo |
| Gap probe before the second review | 20 of 21 risky actions allowed; afterwards 0 of 27 allowed, and 0 of 23 normal developer actions wrongly blocked |

## Decisions and trade-offs
- **Three enforcement layers:**
  - Claude Code's own deny and ask rules, which hold even if a hook breaks
  - hooks, which catch reordered flags, chained commands, PowerShell aliases and file contents
  - human review and branch protection
- **Guardrail files need human approval (`ask`) instead of being fully denied.** Role 2 still has
  to maintain them through the agent, but never silently (R2-011).
- **The guard fails closed on its own errors**, unlike a crashed hook, which Claude Code lets
  through. A broken guard stops work visibly instead of silently disabling protection.
- **Credential detection uses a randomness check (length, letters and digits, entropy) for keyed
  values**, so secret *names* and placeholders aren't flagged (R2-013). Known token formats are
  matched exactly.
- **The dependency gate is a script, not agent judgment.** It trusts only `origin/main`: both the
  tracker status and the outputs must be there (R2-014).
- **The hooks are standard-library Python, not bash.** One script serves Claude Code, git and
  CI, on Windows and Linux.
- **Env files are listed by name** because deny rules beat allow rules, and `.env.example` has to
  stay editable (R2-002).
- **Rejected:**
  - `Write(...)` deny rules: they never match (R2-005).
  - Testing the hook scripts in isolation only: that misses broken wiring (R2-007).
  - A throwaway `--no-verify` commit: refused by Claude Code (R2-008).

## Known limitations
- **Open findings from the independent review, deferred to a follow-up PR (R2-021):**
  - #7: credentials in JSON-quoted keys and short passwords
  - #8: some force-push, delete and push variants (`push -fu`, `refs/heads/main`, `--mirror`,
    `rm --recursive`, `find -delete`)
  - #9: staged files with non-ASCII names
  - #10: post-edit hook output decoding on Windows
  - #11: `export`/`os.environ` environment dumps
  - #12: nine false positives, such as `git rm -r --cached`, `docker run --rm` and
    an image filename with an `@` and a `2x` suffix read as an email
- **Pattern matching is a backstop, not a sandbox.** A deliberately obfuscated command, or a
  script that does something dangerous internally, can get past it. Branch protection, CI and
  review are the real controls.
- **A hook can still be broken by a bad edit to the hook files themselves.** Those edits need
  human approval (ask rules), and the verifier catches a broken launcher or hook.
- **Windows 8.3 short names** (such as `ENV~1` for `.env`) aren't recognised.
- **The guardrails load only when Claude Code starts from the repo folder.** Ask rules and bypass
  blocking also depend on Claude Code honouring the project settings, which is why
  `/permissions` is in the setup steps.
- **The PII scan covers email addresses only**, not names, phone numbers or IBANs. Role 1's
  generator checks data realism.
- **Public repo:** project hooks run repo code when Claude Code opens the folder. Review changes
  to `.claude/`, `.githooks/` and `CLAUDE.md` before opening Claude Code on someone else's branch.
- **No CI yet:** until Task 4.2 adds it, these checks run only locally and in review.

## Next steps
| Who | What | Blocked by |
|---|---|---|
| Role 2 (you) | In your clone, run `git config core.hooksPath .githooks`, then the verifier should show 0 failed | — |
| Role 2 (you) | Push `r2/task-2.1-standards` and open the PR | — |
| Role 2 | Follow-up PR for the deferred medium and low findings (R2-021) | — |
| Gaurav | Review the PR with `/pr-safety-review` and approve it | Accepting the repo invite |
| Repo owner | Add the remaining two members as collaborators | Their GitHub usernames |
| Everyone | One-time setup (above), including the `/permissions` check | 2.1 merged |
| Role 1 | Start 1.1, then 1.2, and run the contract review including the open questions | — |
| Role 3 | Start 3.1 | — |
| Role 4 | Start 4.1 | Best after 2.1 merges |
| Role 2 | Task 2.2 | **1.1, 1.2 and 2.1 not merged** (the gate exits 1) |
| Role 2 | Optional now: initialise Task 2.6's review protocol section | — |
| Role 2 | Re-sync names in `CLAUDE.md` and the skills | 1.1, 1.2 |
| Repo owner | Add a CODEOWNERS file for `.claude/`, `.githooks/` and `CLAUDE.md` with at least two owners | All four collaborators added |
| Repo owner | Make the CI check required on `main` | 4.2 |

## Shark Tank Q&A prep (Role 2)
- **How do you stop the agent reading secrets?** Three layers:
  - Claude Code's own deny rules on `.env*`, keys, `secrets/` and home credential stores
  - a hook that also blocks Grep globs and secret-revealing commands, such as `gh auth token`
    and environment dumps
  - secrets reach code only through environment variables
- **Can the agent weaken its own guardrails?** Not silently. Every edit to `.claude/`,
  `CLAUDE.md`, CI, thresholds or schemas triggers a human approval prompt, and bypass mode is
  disabled. Every change still goes through a reviewed PR.
- **What if a hook breaks?**
  - If the hook can't start, Claude Code lets the call through (fails open). The verifier runs
    the exact configured command, and we showed that a broken command fails it.
  - If the guard hits an error itself, it blocks (fails closed).
  - The deny rules keep working regardless.
- **Can the agent merge its own work?** No. Merging, branch-protection changes and GitHub API
  writes are blocked, and `main` requires an approval from someone other than the author, admins
  included.
- **How do you stop people building on unfinished work?** `check_task_deps.py` exits 1 unless
  every input is merged on `origin/main`, and every agent session runs it before starting.
- **Show a defect review caught.**
  - R2-009: `gh auth token` would have printed the GitHub token into the agent's context.
  - R2-010: `gh api -f` sends an implicit POST, so the agent could have created a webhook.
  - R2-008: the agent tried a `--no-verify` commit and Claude Code refused it.
- **How did you check your own guardrails?** We commissioned an independent reviewer agent and
  gave it only the code, not our conclusions. It found 12 issues our own two passes had missed;
  we reproduced each one before fixing it. The best stories:
  - R2-020: an agent could have approved its own PR on a teammate's behalf.
  - R2-018: a hook with a missing Python silently allows everything.
  - R2-017: our first reproduction said "not a bug". A regex-level debug showed that shell
    escaping had stripped the line breaks from our test strings, so the finding was real.
- **Why rules in YAML rather than prompts?** They're diffable, reviewable and testable, every
  decision cites `rule_id`, `rule_version` and `config_hash`, and CI can block a bad rule change.
  Tasks 2.2 to 2.4 implement this.
