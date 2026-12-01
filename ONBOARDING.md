# Onboarding — Project 04: Payment Exception Repair Workflow

For teammates joining the build. Setup takes about 15 minutes. Then start your first task.

We're building a service that takes rejected (synthetic) payments, proposes repairs from
version-controlled rules, routes risky repairs to a second person, and resubmits without ever
duplicating a payment. Four roles, one Claude Code account each. Your role guide PDF has your
task prompts, and this repo has the rules those prompts must follow.

## 1. Before you start
- **GitHub access:** send your GitHub username to the repo owner (Role 2). Accept the invite at
  <https://github.com/abdeali-saria-course5i/p04-payment-exception-repair/invitations>.
  Without it you can't push branches, and your approvals won't count.
- **Install:** Git for Windows (includes Git Bash), Python 3.12, the latest Claude Code, and VS
  Code if you like. **Role 4 also needs Docker Desktop.**
- **Wait for the setup PR (Task 2.1) to merge** before running the setup below. Role 2 will tell
  you when it has. *Role 1 can start Task 1.1 (the BRD) right away* (see section 5).

## 2. One-time setup (after Task 2.1 is merged)
```bash
git clone https://github.com/abdeali-saria-course5i/p04-payment-exception-repair.git
cd p04-payment-exception-repair
python -m venv .venv && source .venv/Scripts/activate   # macOS/Linux: .venv/bin/activate
pip install -e ".[dev]"
git config core.hooksPath .githooks          # pre-commit secret, PII, lint and schema checks
python scripts/verify_agent_guardrails.py    # must end with "0 failed"
```
Then **start Claude Code from this folder** (open the folder in VS Code, or `cd` into it and run
`claude`). Otherwise the project's rules and guardrails don't load. In your first session:
- run `/permissions` and check that the deny and ask rules are listed
- run `/hooks` and check that PreToolUse and PostToolUse are listed
- ask the agent to "read the .env file". It must refuse.

If Claude Code blocks every action with **"no working Python found"**, the guardrail launcher
couldn't find Python, so it blocks instead of letting calls through unchecked. Create the venv
(step above) and restart Claude Code. If the verifier says **"pre-commit hook is OFF"**, run the
`git config core.hooksPath .githooks` line again.

## 3. How we work
1. **Check the task's dependencies:** `python scripts/check_task_deps.py <task-id>`.
   **Exit 1 means stop:** something you need isn't merged yet. It also prints what you *can* do instead.
2. **Make a branch:** `git switch -c r<role>/task-<id>-<slug> origin/main`, for example `r3/task-3.1-idempotency`.
3. **Fresh Claude Code session per task.** Paste the **preamble below**, then your task's prompt
   from the role guide.
4. **Review what the agent produced.** You own it, and every member is scored individually. When
   you catch the agent doing something wrong, add a real entry to `docs/agent-review-log.md`
   (column format as in Role 2's table). These entries are your Q&A evidence for the panel.
5. **Before the PR:** `ruff check .`, `pytest -q`, `python scripts/verify_agent_guardrails.py`,
   then `/pr-safety-review`.
6. **Finish:** `/task-workflow finish <id>`. It writes your handover doc in `docs/tasks/` and sets
   your tracker row to `Merged` (that takes effect when the PR merges).
7. **Open the PR.** Another teammate reviews and approves it. Nobody can push to `main`, owner
   included.
   **Approve PRs yourself, in the GitHub web UI, after reading the diff. Never let your agent run
   `gh pr review --approve`.** Your approval is the human check that branch protection relies on.

### The prompt preamble (paste before every role-guide prompt)
```text
Before you start: follow CLAUDE.md and docs/team-conventions.md. Where the prompt below
conflicts with them (file paths, status/enum names, task numbers, the idempotency key), the repo
conventions win. List every conflict you notice before you begin. First run
`python scripts/check_task_deps.py <TASK-ID>` and stop if it exits 1. When finished, run
`/task-workflow finish <TASK-ID>`.
```
Use the **role guide** prompts, not the Master Playbook's prompts. The Master Playbook numbers
tasks differently and uses some outdated names (`AUTO_REPAIR`, `src/repair_engine/`,
`repair:{payment_id}:{config_version}`). Use it only for the ownership table.

### Using your quota well (4 × $40)
- Fresh session per task, and paste only that task's prompt (not the whole PDF).
- Let `CLAUDE.md` carry the context; don't re-explain the project in every prompt.
- Ask for one deliverable at a time and review it before asking for the next.

## 4. What the guardrails will do to you (it's intended)
| You'll see | Why | What to do |
|---|---|---|
| Claude Code asks you to approve an edit to `schemas/`, `CLAUDE.md`, `.claude/`, `.github/workflows/` or `config/approval_thresholds.yaml` | Safety-critical files: a human signs off on each change | Read the diff, then approve or reject it |
| "Blocked: ... secret/sensitive path" | Agents never see `.env`, keys or credential stores | Create and edit `.env` yourself (copy from `.env.example`) |
| "Blocked write: content looks like a credential" | No real or realistic secrets in the repo | Read secrets from env vars. Test values start with `test-` or are built at runtime |
| "Blocked write: real-looking email address" | No PII, even fake-but-realistic | Use reserved domains, such as `ops.analyst@bank.example` |
| "Blocked ... command (recursive delete / discarding uncommitted work / force push / push to main / GitHub API write)" | Destructive or bypasses review | Put cleanup inside a script, or do it yourself; push a branch and open a PR |
| `ruff failed` / `Invalid JSON Schema` right after an edit | Lint or schema error | Let the agent fix it |

Full details are in [docs/agent-boundaries.md](docs/agent-boundaries.md). If a block looks wrong,
tell Role 2 and paste the message.

## 5. Your role: where to start

### Role 1 — Domain, schemas, synthetic data & pitch (you're on the critical path)
- **Start now:** Task **1.1** (BRD) has no dependencies, and almost every other task waits on
  1.1 and 1.2. You can begin from `main` today; `docs/team-conventions.md` is already there.
- **Then 1.2** (schemas and solution design), once 1.1 is merged. After 1.2 merges, **run a
  30-minute contract review with all four of us**, including the open questions in
  [docs/tasks/README.md](docs/tasks/README.md) (notably `creditor_id`).
- **Watch-outs:**
  - Use the exact names in `docs/team-conventions.md`: routing `STRAIGHT_THROUGH_READY` /
    `PENDING_SECOND_PERSON_APPROVAL` / `UNREPAIRABLE`, with the threshold strictly `>`.
  - Schema edits will ask you for approval.
  - Synthetic emails must use reserved domains.
  - **1.5 (synthetic data) needs Role 2's Task 2.2 merged first**; the gate will tell you.

### Role 3 — Idempotency store, MCP gateway, API & UI
- **Start:** Task **3.1** (idempotency store) has no dependencies. Start it after Task 2.1 merges,
  so the lint and type-hint rules apply from day one.
- **Next:** 3.2 needs 1.2, 2.1 and 2.2 merged (and ideally Role 4's 4.1 for the secrets provider).
- **Watch-outs:**
  - The idempotency key is the SHA-256 one generated in `src/engine/orchestrator.py`. Never the
    Master Playbook's `repair:{payment_id}:{config_version}`, and never a UUID.
  - API case states are as in `docs/team-conventions.md`.
  - Test tokens must be `test-...` placeholders, or the hooks block them.
  - `logs/` and `*.db` are gitignored, so ledgers and audit logs never get committed.

### Role 4 — Security, CI gate, deployment & rollback
- **Start:** Task **4.1** (secrets provider and security scans) has no dependencies. Start it
  after Task 2.1 merges, because it checks itself against 2.1's `.claude/settings.json` and
  `docs/agent-boundaries.md`; cite those as your agent access-boundary evidence.
- **Watch-outs:**
  - Workflow files (`.github/workflows/`) ask for approval on every edit.
  - The agent can edit `.env.example` but not `.env`, so creating `.env` is a human step.
  - `reports/security/` is gitignored on purpose, because raw scanner output can contain the
    secret it found. Put sanitised results and the triage in `docs/security-evidence.md`.
  - The agent can't run `rm -rf` or `docker compose --env-file .env` directly. Put those inside
    your scripts (`deploy_nonprod.sh`, `verify_clean_clone.sh`) and have the agent run the script.
  - The Master Playbook calls this task 4.3; use the role guide's numbering.
- **Team suggestion:** add a minimal CI workflow early (ruff, pytest and the guardrail verifier),
  so every PR is checked from now on. Task 4.2 later extends it with the evaluation gate.

### Role 2 — Repair engine, config rules & agent governance
Task 2.1 (this setup) is in review. Task 2.2 is blocked until 1.1 and 1.2 merge. Role 2 reviews
PRs, maintains the guardrails, and owns the review-log format (Task 2.6).

## 6. Where things are
| What | Where |
|---|---|
| Task tracker, dependencies, handover docs | [docs/tasks/README.md](docs/tasks/README.md) |
| Locked names, enums, idempotency key, working agreement | [docs/team-conventions.md](docs/team-conventions.md) |
| Rules every agent session reads | [CLAUDE.md](CLAUDE.md) |
| What agents may and may not do | [docs/agent-boundaries.md](docs/agent-boundaries.md) |
| Review log (individual Q&A evidence) | [docs/agent-review-log.md](docs/agent-review-log.md) |
| Example handover doc | [docs/tasks/task-2.1-repo-standards.md](docs/tasks/task-2.1-repo-standards.md) |
| Skills | `/task-workflow`, `/pr-safety-review`, `/add-repair-rule` |
