# Task Tracker and Handover Docs

Each finished task gets a handover doc in this folder (`task-<id>-<slug>.md`). It covers what was
built, how teammates use it, the verification evidence and the next steps. Dependencies below are
taken from the Role 1–4 execution guides, which are the source of truth.

## The dependency gate
```bash
python scripts/check_task_deps.py <task-id>      # exit 0 = ready, 1 = blocked
```
- A dependency is satisfied **only when it's merged to `main`**: its row below reads `Merged` *on
  main* **and** its key outputs exist on main. Work on a branch or in an open PR doesn't count.
- **Each task's own PR sets its row to `Merged`** and links its handover doc, so the row only
  reads `Merged` on main once that PR has actually merged. (On a feature branch the row may say
  `Merged` early. The gate always reads `origin/main`.)
- Statuses: `Not started`, `In progress` (optional, informational), `Merged`. Open PRs are
  listed on GitHub.
- Table format matters to the script: **Depends on** holds task IDs only (or `all`), and **Key
  outputs** holds full paths in backticks. A path ending in `/` is a folder, and `*` is a wildcard.
  `tests/test_task_tracker.py` checks the table for unknown IDs, cycles and bad statuses.

## Can start right now (no unmet dependencies)
- **1.1** BRD (Role 1). This is the critical path: almost everything waits on 1.1 and 1.2.
- **3.1** Idempotency store (Role 3)
- **4.1** Secrets provider and security scans (Role 4). Best started after the 2.1 PR merges,
  because it checks itself against 2.1's settings and boundaries.
- **2.6** Review log can be *initialised* (protocol section) now; it's finalised before the pitch.

## All tasks

| Task | Owner | Title | Depends on | Notes | Key outputs | Status | Handover |
|---|---|---|---|---|---|---|---|
| 1.1 | Role 1 | BRD & acceptance criteria | — | Critical path | `docs/brd.md` | Not started | |
| 1.2 | Role 1 | Canonical schemas & solution design | 1.1 | Contract review with all four after merge | `schemas/payment_exception.schema.json`, `schemas/repair_proposal.schema.json`, `schemas/audit_event.schema.json`, `docs/solution-design.md` | Not started | |
| 1.3 | Role 1 | ADRs & 4-track task plan | 1.1, 1.2 | | `docs/adr/001-*.md`, `docs/adr/002-*.md`, `docs/adr/003-*.md`, `docs/task-plan.md` | Not started | |
| 1.4 | Role 1 | Evaluation & baseline spec | 1.1, 1.2 | | `docs/eval-spec.md` | Not started | |
| 1.5 | Role 1 | Synthetic corpus & labelled eval set | 1.2, 1.4, **2.2** | Needs Role 2's rule config | `scripts/generate_synthetic_data.py`, `data/ref_banks.json`, `data/ref_accounts.json`, `data/ref_customers.json`, `data/sample_rejected_payments.json`, `data/eval_exceptions.jsonl` | Not started | |
| 1.6 | Role 1 | One-page summary & 6-slide deck | 1.1, 1.2, 1.3, 1.4, **2.5**, **4.2** | Role 1 guide says 4.1; evaluation report is 4.2 | `docs/pitch/one-page-summary.md`, `docs/pitch/shark-tank-deck.md` | Not started | |
| 1.7 | Role 1 | Pre-pitch audit & review log | all | Final gate before the panel | `docs/pre-pitch-checklist.md` | Not started | |
| 2.1 | Role 2 | Repo standards, skills, hooks & agent boundaries | — | Re-sync names after 1.1 and 1.2 merge | `CLAUDE.md`, `.claude/settings.json`, `.claude/skills/`, `.claude/hooks/`, `docs/agent-boundaries.md` | Merged | [task-2.1](task-2.1-repo-standards.md) |
| 2.2 | Role 2 | Versioned repair config & validator | 2.1, **1.1**, **1.2** | Must provide `python -m src.config.loader --check` | `config/repair_rules.yaml`, `config/approval_thresholds.yaml`, `src/config/loader.py` | Not started | |
| 2.3 | Role 2 | Classifier & config-driven repair engine | 2.2, **1.2**, **1.5** | Hand-written fixtures until 1.5 lands | `src/engine/reference_store.py`, `src/engine/classifier.py`, `src/engine/repair_engine.py` | Not started | |
| 2.4 | Role 2 | UNREPAIRABLE gate & approval router | 2.2, 2.3 | | `src/engine/router.py`, `src/engine/orchestrator.py` | Not started | |
| 2.5 | Role 2 | Baseline comparison runner | 2.4, **1.4**, **1.5** | | `src/eval/baseline_runner.py`, `src/eval/compare_baseline.py`, `reports/baseline_comparison.json` | Not started | |
| 2.6 | Role 2 | Agent review log & defect audit | 2.1, 2.2, 2.3, 2.4, 2.5 | Initialise early; finalise pre-pitch | `docs/agent-review-log.md` | Not started | |
| 3.1 | Role 3 | Idempotency store & atomic locking | — | | `src/mcp_gateway/idempotency.py` | Not started | |
| 3.2 | Role 3 | Typed MCP server, scoped auth, adapter | 3.1, **1.2**, **2.1**, **2.2** | 4.1 (secrets provider) recommended first | `src/mcp_gateway/schemas.py`, `src/mcp_gateway/auth.py`, `src/mcp_gateway/server.py`, `src/mcp_gateway/client.py` | Not started | |
| 3.3 | Role 3 | FastAPI workflow & four-eyes API | 3.2, **2.4** | | `src/api/app.py`, `src/api/store.py` | Not started | |
| 3.4 | Role 3 | Operations & approval console | 3.3 | | `ui/` | Not started | |
| 3.5 | Role 3 | Forced-retry & boundary probe | 3.2, 3.3, **1.5** | | `scripts/run_retry_and_security_probe.py`, `reports/idempotency_and_boundary_report.json` | Not started | |
| 3.6 | Role 3 | Review log entries & demo playbook | 3.1, 3.2, 3.3, 3.4, 3.5, **2.6** | | `docs/demo-script-role3.md` | Not started | |
| 4.1 | Role 4 | Secrets provider, security scans, evidence | — | Checks itself against 2.1's settings | `.env.example`, `src/security/secrets_provider.py`, `.github/workflows/security.yml`, `scripts/run_security_scans.sh`, `docs/security-evidence.md` | Not started | |
| 4.2 | Role 4 | CI evaluation gate & evaluation report | **1.4**, **1.5**, **2.4**, **2.5**, **3.3**, **3.5** | | `scripts/evaluate.py`, `.github/workflows/ci.yml`, `scripts/local_ci_gate.sh`, `docs/evaluation-report.md` | Not started | |
| 4.3 | Role 4 | Blocked-merge simulation | 4.2, **2.2** | | `scripts/simulate_blocked_merge.py`, `docs/blocked-merge-evidence.md` | Not started | |
| 4.4 | Role 4 | Container non-prod deploy & probes | 4.1, **3.3**, **3.4** | | `Dockerfile`, `docker-compose.yml`, `scripts/deploy_nonprod.sh`, `scripts/smoke_test.sh` | Not started | |
| 4.5 | Role 4 | Rollback script & runbook | 4.4 | | `scripts/rollback.sh`, `docs/runbook.md` | Not started | |
| 4.6 | Role 4 | README, clean-clone check, demo, review log | 4.1, 4.2, 4.3, 4.4, 4.5, **2.6**, **3.6** | | `scripts/verify_clean_clone.sh`, `scripts/run_demo.sh`, `docs/demo-fallback-checklist.md` | Not started | |

**Bold** = an input owned by another role. These are the hand-offs to watch.

## Critical path
1.1 → 1.2 → **contract review (all four)** → 2.2 → 1.5 → 2.3 → 2.4 → 3.3 / 2.5 → 4.2 → 4.3

## Open contract questions (settle at the 1.2 contract review)
1. **`creditor_id`**: the Role 2 guide lists it as a beneficiary-sensitive field
   (`approval_thresholds.yaml`), but the Role 1 guide's field list for
   `payment_exception.schema.json` doesn't include it (it has `customer_ref_id`). Either add it to
   the schema or drop it from the list.
2. **Task numbering across guides**: the Role 2 guide refers to Role 1's tasks by the Master
   Playbook's numbers ("1.3" eval spec, "1.4" data). The Role 1 guide numbers them 1.4 and 1.5,
   and this tracker follows the Role 1 guide, matched by output file. Likewise the Role 1 guide
   names "Role 4 (4.1)" for the evaluation report, which Role 4 produces in **4.2**.
3. **Secrets for the MCP server**: Task 3.2 reads tokens through `src/security/secrets_provider.py`
   "if present" (Task 4.1). Merging 4.1 before 3.2 avoids rework.
