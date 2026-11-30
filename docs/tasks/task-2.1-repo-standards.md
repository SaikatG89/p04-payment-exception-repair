# Task 2.1 — Repo Standards, Skills, Hooks & Agent Boundaries

| Owner | Branch | PR | Status | Date |
|---|---|---|---|---|
| Role 2 | `r2/task-2.1-standards` | not opened yet | Ready for PR | 2026-11-30 |

## In short
The repo now has the rules and guardrails every Claude Code session on the team works under:
- `CLAUDE.md`: the project rules every agent reads on each run
- deny rules and hooks that stop an agent from reading secrets, writing credentials or personal
  data, or running destructive commands, in both Bash and PowerShell
- three reusable skills
- a verifier that proves all of this works on your own machine

There is no business logic yet; that starts in Task 2.2.

## Dependencies
- **Needed (inputs):** none. The Role 2 guide says "start immediately".
- **Follow-up owed:** once Role 1 merges Task 1.1 (BRD) and 1.2 (schemas), re-sync field names in
  `CLAUDE.md`, the skills and `docs/team-conventions.md`. In particular, settle whether `creditor_id`
  is a real field (see the open questions in [README.md](README.md)).
- **Provides (outputs):**
  - Every coding task (2.2–2.5, 3.1–3.5, 4.1–4.5) runs under these rules and hooks.
  - Task 4.1 checks itself against `.claude/settings.json` and `docs/agent-boundaries.md`.
  - Task 2.6 builds on the review-log entries.
  - Task 4.2 runs the guardrail tests in CI.
- **Contracts this task sets for later tasks:**
  - **Task 2.2** must make `python -m src.config.loader --check` work, exiting non-zero on invalid
    config. The post-edit hook and the pre-commit hook already call it.
  - **Task 4.1:** agents read secrets only through `src/security/secrets_provider.py`, and
    `.env.example` is the only env file an agent may read or edit.
  - **Task 4.2:** CI must run `ruff check .`, `pytest` (which includes the 50 guardrail tests) and
    `python scripts/verify_agent_guardrails.py`.

## What was delivered
| File | What it does | Who uses it |
|---|---|---|
| `CLAUDE.md` | The rules every Claude session loads: architecture, seven non-negotiables (rules only in config, fail closed, strict `>` threshold, deterministic idempotency key, synthetic data, no secrets or PII), Python conventions, the start/finish routine, verification commands and PR standards | Every teammate's agent, automatically |
| `.claude/settings.json` | Deny rules for secret files (Read and Edit) and for destructive or oversight-bypassing commands in **Bash and PowerShell**. Wires the two hooks below, pinned to Git Bash | Claude Code, automatically |
| `.claude/hooks/secret_guard.py` | Runs before every tool call. Blocks secret paths, credential-like content, real-looking email addresses (PII) and dangerous commands. Its `--staged` mode serves the git hook | Claude Code and the pre-commit hook |
| `.claude/hooks/post_edit_check.py` | Runs after every edit: ruff on Python files, YAML and config validation on `config/*.yaml` | Claude Code |
| `.githooks/pre-commit` | The same secret/PII scan, ruff and config check on human commits | Everyone, after one-time setup |
| `.claude/skills/add-repair-rule/` | Checklist for adding or changing repair rules and thresholds safely | Role 2 (2.2–2.5), Role 4 (4.3) |
| `.claude/skills/pr-safety-review/` | 18-point PR checklist: rules in config, fail closed, thresholds, idempotency, secrets/PII, contracts | Everyone, before opening or approving a PR |
| `.claude/skills/task-workflow/` | `start`: dependency gate. `finish`: handover doc and tracker update | Everyone |
| `docs/agent-boundaries.md` | What agents may and may not do, how each rule is enforced, how the hooks can fail | Role 4 (security evidence, 4.1), panel Q&A |
| `docs/tasks/README.md` | Tracker: all 25 tasks with dependencies, status and handover links | Everyone |
| `scripts/verify_agent_guardrails.py`, `tests/test_agent_guardrails.py` | Proves the deny rules, the hook logic (47 cases) and the real hook wiring all work. Runs in pytest, so CI enforces it too | Everyone (setup), Role 4 (CI) |
| `docs/agent-review-log.md` | Role 2 entries R2-001 to R2-008 | Task 2.6, every member's Q&A |
| `.gitattributes`, `README.md`, `docs/team-conventions.md` | LF line endings for hooks and scripts, setup steps, new working-agreement rules | Everyone |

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
- **If the verifier reports `configured hook ... FAIL OPEN`:** Git Bash can't find `python`.
  Fix your PATH first, because until then the hooks silently do nothing.

### Every task
1. `/task-workflow start <id>`. It stops you if an input task isn't merged to `main`.
2. Work on a branch named `r<role>/task-<id>-<slug>`.
3. Before the PR, run `ruff check .`, `pytest -q` and `python scripts/verify_agent_guardrails.py`,
   then `/pr-safety-review`.
4. `/task-workflow finish <id>` writes the handover doc and updates the tracker.
5. Open the PR. A different teammate approves it.

### When a guardrail blocks you or your agent
| Message | Why | What to do instead |
|---|---|---|
| `Blocked: '.env' is a secret/sensitive path` | Secrets stay out of agent context | Put placeholders in `.env.example`. Edit real values in your local `.env` yourself |
| `Blocked write: content looks like a credential` | Hardcoded secret | Read it from the environment via `secrets_provider.py` (Task 4.1) |
| `Blocked write: real-looking email address at ...` | Possible PII | Use synthetic addresses such as `ops.analyst@bank.example` |
| `Blocked Bash/PowerShell command (recursive delete / force push / push to main / hard reset / git clean)` | Destructive or unreviewed change | Push a branch and open a PR, or ask a human to do it |
| `Blocked ... (hook bypass or hook reconfiguration)` | Hooks are part of the review evidence | Fix the problem the hook reported |
| `ruff failed on ...` right after an edit | Lint error | The agent should fix it. Don't add an ignore without a comment explaining why |
| `[pre-commit] ruff is not installed` | The venv isn't set up | `pip install -e ".[dev]"` |

The deny rules and hooks limit the **agent**. Branch protection limits **everyone**, owner included.

### Notes per role
- **Role 1:**
  - Synthetic email addresses must use reserved domains (`bank.example`, `example.com`, `*.test`),
    or the hooks block them.
  - Bring the three open questions in [README.md](README.md) to the contract review.
- **Role 2:** Task 2.2 must make `python -m src.config.loader --check` work. Use `/add-repair-rule`
  for every rule change.
- **Role 3:**
  - MCP tokens come from `secrets_provider.py`.
  - Audit logs mask account identifiers to the last 4 characters.
  - Never regenerate the idempotency key. Items 8–11 of `/pr-safety-review` check all three.
- **Role 4:**
  - Task 4.1 can cite `docs/agent-boundaries.md` and the deny rules as the agent access-boundary
    evidence.
  - Task 4.2's CI should run `python scripts/verify_agent_guardrails.py` and `pytest`.
  - Making the CI check *required* is a human step (agents are denied from changing branch
    protection), so the repo owner runs that command.

## Verification evidence (2026-11-30, on the task branch)
| Check | Result |
|---|---|
| `python scripts/verify_agent_guardrails.py` | 49 passed, 0 failed, 0 skipped, including the configured hooks run through Git Bash |
| The same check given a deliberately broken hook command (`pythonx`, wrong path) | Correctly reported as FAIL |
| `pytest -q` | 50 passed |
| `ruff check .` | All checks passed |
| `.githooks/pre-commit` on this change set | Passed (exit 0) |
| `.githooks/pre-commit` with a staged fake credential and a real-looking email | Both blocked (exit 1) |
| Simulated Windows checkout (`core.autocrlf=true`) of `.githooks/pre-commit` | LF (`sh\n`). It was `sh\r\n`, which broke the hook, before this fix |

## Decisions and trade-offs
- **Hooks are standard-library Python, not bash.** One script serves the Claude Code hook, the
  git pre-commit hook and CI, works on Windows and Linux, and needs no venv.
- **Two layers: deny rules and hooks.** Claude Code enforces deny rules itself, so they still hold
  if a hook breaks. The hooks catch what a prefix rule can't: reordered flags, chained commands,
  PowerShell aliases and file contents.
- **Env files are listed by name instead of a blanket `.env.*` rule.** Deny rules override allow
  rules, and `.env.example` has to stay editable (R2-002).
- **The PII check covers email addresses only**, with an allowlist of reserved domains, which keeps
  false positives near zero. IBAN and BIC realism is checked by Role 1's generator (Task 1.5),
  because valid synthetic IBANs can't be pattern-blocked.
- **The subprocess lint warnings (S603/S607) are switched off only for tooling folders.**
  Application code under `src/` stays strict (R2-001).
- **Rejected:**
  - `Write(...)` deny rules: they never match in Claude Code (R2-005).
  - Testing the hook scripts alone: that misses broken wiring (R2-007).
  - A throwaway `--no-verify` commit for testing: refused by Claude Code's safety check (R2-008).

## Known limitations
- The command checks match patterns; they aren't a sandbox. An obfuscated command (for example
  `Get-ChildItem -Recurse | Remove-Item`) can get past them. Branch protection, CI and review are
  the real controls.
- A broken hook lets everything through (fail open), because that's how Claude Code treats hook
  errors. The verifier detects this, but only when someone runs it.
- The guardrails load only when Claude Code starts from the repo folder.
- The PII scan doesn't cover names, phone numbers or IBANs.
- **Public repo:** project hooks run repo code when Claude Code opens the folder. Review changes
  to `.claude/`, `.githooks/` and `CLAUDE.md` before opening Claude Code on someone else's branch.
- Until Task 4.2 adds CI, these checks run only locally and in review.

## Next steps
| Who | What | Blocked by |
|---|---|---|
| Role 2 (you) | Push `r2/task-2.1-standards` and open the PR | — |
| Gaurav | Review the PR with `/pr-safety-review` and approve it | Accepting the repo invite |
| Repo owner | Add the remaining two members as collaborators | Their GitHub usernames |
| Everyone | One-time setup (above) | 2.1 merged |
| Role 1 | Start 1.1, then 1.2, and run the contract review including the open questions | — |
| Role 3 | Start 3.1 | — |
| Role 4 | Start 4.1 | Best after 2.1 merges |
| Role 2 | Task 2.2 | **1.1 and 1.2 not merged yet** |
| Role 2 | Optional now: initialise Task 2.6's review protocol section | — |
| Role 2 | Re-sync names in `CLAUDE.md` and the skills | 1.1, 1.2 |
| Repo owner | Add a CODEOWNERS file for `.claude/`, `.githooks/` and `CLAUDE.md` with at least two owners, so an owner's own PR can still be approved | All four collaborators added |
| Repo owner | Make the CI check required on `main` | 4.2 |

## Shark Tank Q&A prep (Role 2)
- **How do you stop the agent reading secrets?** Two layers. Claude Code's own deny rules cover
  Read and Edit on `.env*`, keys and `secrets/`, and a hook checks every tool call, including
  Grep globs and shell commands in both Bash and PowerShell. Secrets reach code only through
  environment variables.
- **What if a hook breaks?** Claude Code treats a hook that crashes as a warning, so it fails open.
  We pinned the hooks to Git Bash and wrote a verifier that runs the exact configured command,
  and we showed that a broken command fails it. The deny rules keep working regardless.
- **Can the agent merge its own work?** No. `gh pr merge` and branch-protection changes are
  denied, and `main` requires an approval from someone other than the author, admins included.
- **Show a defect review caught.** R2-004: PowerShell was unguarded on Windows. R2-005: the
  `Write(...)` deny rules did nothing. R2-008: the agent tried a `--no-verify` commit and the
  safety check refused it.
- **Why rules in YAML rather than prompts?** They're diffable, reviewable and testable, every
  decision cites `rule_id`, `rule_version` and `config_hash`, and CI can block a bad rule change.
  Tasks 2.2 to 2.4 implement this.
