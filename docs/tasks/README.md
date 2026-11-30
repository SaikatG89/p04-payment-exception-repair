# Task Tracker and Handover Docs

Each finished task gets a handover doc in this folder (`task-<id>-<slug>.md`). It covers what was
built, how teammates use it, the verification evidence and the next steps. Dependencies below are
taken from the Role 1–4 execution guides, which are the source of truth.

**Rules**
- A dependency is satisfied **only when its outputs are merged to `main`**. Work on a branch or in
  an open PR doesn't count.
- Before starting a task, run `/task-workflow start <id>`. It checks this table against `origin/main`
  and stops if an input is missing.
- Each task's PR updates its own row. Statuses: `Not started` → `In progress` → `Ready for PR` →
  `In review` → `Merged`.

Status is as known on 2026-11-30. Owners keep their own rows current.

## Can start right now (no unmet dependencies)
- **1.1** BRD (Role 1). This is the critical path: almost everything waits on 1.1 and 1.2.
- **3.1** Idempotency store (Role 3)
- **4.1** Secrets provider and security scans (Role 4). It checks itself against Task 2.1's
  `.claude/settings.json` and `docs/agent-boundaries.md`, so it's best started after the 2.1 PR merges.
- **2.6** Review log can be *initialised* (protocol section) now; it's finalised before the pitch.

## All tasks

| Task | Owner | Title | Depends on (hard) | Key outputs (checked by the gate) | Status | Handover |
|---|---|---|---|---|---|---|
| 1.1 | Role 1 | BRD & acceptance criteria | — | `docs/brd.md` | Not started | |
| 1.2 | Role 1 | Canonical schemas & solution design | 1.1 | `schemas/payment_exception.schema.json`, `schemas/repair_proposal.schema.json`, `schemas/audit_event.schema.json`, `docs/solution-design.md` | Not started | |
| 1.3 | Role 1 | ADRs & 4-track task plan | 1.1, 1.2 | `docs/adr/001-*.md`…`003-*.md`, `docs/task-plan.md` | Not started | |
| 1.4 | Role 1 | Evaluation & baseline spec | 1.1, 1.2 | `docs/eval-spec.md` | Not started | |
| 1.5 | Role 1 | Synthetic corpus & labelled eval set | 1.2, 1.4, **2.2** | `scripts/generate_synthetic_data.py`, `data/ref_banks.json`, `data/ref_accounts.json`, `data/ref_customers.json`, `data/sample_rejected_payments.json`, `data/eval_exceptions.jsonl` | Not started | |
| 1.6 | Role 1 | One-page summary & 6-slide deck | 1.1–1.4, 2.5, 4.2 | `docs/pitch/one-page-summary.md`, `docs/pitch/shark-tank-deck.md` | Not started | |
| 1.7 | Role 1 | Pre-pitch audit & review log | all tasks | `docs/pre-pitch-checklist.md` | Not started | |
| 2.1 | Role 2 | Repo standards, skills, hooks & agent boundaries | — (re-sync names after 1.1/1.2) | `CLAUDE.md`, `.claude/settings.json`, `.claude/skills/`, `.claude/hooks/`, `docs/agent-boundaries.md` | Ready for PR | [task-2.1](task-2.1-repo-standards.md) |
| 2.2 | Role 2 | Versioned repair config & validator | 2.1, **1.1, 1.2** | `config/repair_rules.yaml`, `config/approval_thresholds.yaml`, `src/config/loader.py` | Not started | |
| 2.3 | Role 2 | Classifier & config-driven repair engine | 2.2, **1.5** (ref data), 1.2 | `src/engine/reference_store.py`, `src/engine/classifier.py`, `src/engine/repair_engine.py` | Not started | |
| 2.4 | Role 2 | UNREPAIRABLE gate & approval router | 2.3, 2.2 | `src/engine/router.py`, `src/engine/orchestrator.py` | Not started | |
| 2.5 | Role 2 | Baseline comparison runner | 2.4, **1.4, 1.5** | `src/eval/baseline_runner.py`, `src/eval/compare_baseline.py`, `reports/baseline_comparison.json` | Not started | |
| 2.6 | Role 2 | Agent review log & defect audit | 2.1–2.5 (initialise early) | `docs/agent-review-log.md` | Not started | |
| 3.1 | Role 3 | Idempotency store & atomic locking | — | `src/mcp_gateway/idempotency.py` | Not started | |
| 3.2 | Role 3 | Typed MCP server, scoped auth, adapter | 3.1, **1.2, 2.1, 2.2** (4.1 soft) | `src/mcp_gateway/schemas.py`, `auth.py`, `server.py`, `client.py` | Not started | |
| 3.3 | Role 3 | FastAPI workflow & four-eyes API | 3.2, **2.4** | `src/api/app.py`, `src/api/store.py` | Not started | |
| 3.4 | Role 3 | Operations & approval console | 3.3 | `ui/` | Not started | |
| 3.5 | Role 3 | Forced-retry & boundary probe | 3.2, 3.3, **1.5** | `scripts/run_retry_and_security_probe.py`, `reports/idempotency_and_boundary_report.json` | Not started | |
| 3.6 | Role 3 | Review log entries & demo playbook | 3.1–3.5, 2.6 | `docs/demo-script-role3.md` | Not started | |
| 4.1 | Role 4 | Secrets provider, security scans, evidence | — (check against 2.1) | `.env.example`, `src/security/secrets_provider.py`, `.github/workflows/security.yml`, `scripts/run_security_scans.sh`, `docs/security-evidence.md` | Not started | |
| 4.2 | Role 4 | CI evaluation gate & evaluation report | **1.4, 1.5, 2.4, 2.5, 3.3, 3.5** | `scripts/evaluate.py`, `.github/workflows/ci.yml`, `scripts/local_ci_gate.sh`, `docs/evaluation-report.md` | Not started | |
| 4.3 | Role 4 | Blocked-merge simulation | 4.2, 2.2 | `scripts/simulate_blocked_merge.py`, `docs/blocked-merge-evidence.md` | Not started | |
| 4.4 | Role 4 | Container non-prod deploy & probes | 4.1, **3.3, 3.4** | `Dockerfile`, `docker-compose.yml`, `scripts/deploy_nonprod.sh`, `scripts/smoke_test.sh` | Not started | |
| 4.5 | Role 4 | Rollback script & runbook | 4.4 | `scripts/rollback.sh`, `docs/runbook.md` | Not started | |
| 4.6 | Role 4 | README, clean-clone check, demo, review log | 4.1–4.5, 2.6, 3.6 | `README.md` (full), `scripts/verify_clean_clone.sh`, `scripts/run_demo.sh`, `docs/demo-fallback-checklist.md` | Not started | |

**Bold** = an input owned by another role. These are the hand-offs to watch.

## Critical path
1.1 → 1.2 → **contract review (all four)** → 2.2 → 1.5 → 2.3 → 2.4 → 3.3 / 2.5 → 4.2 → 4.3

## Open contract questions (settle at the 1.2 contract review)
1. **`creditor_id`**: the Role 2 guide lists it as a beneficiary-sensitive field
   (`approval_thresholds.yaml`), but the Role 1 guide's field list for
   `payment_exception.schema.json` doesn't include it (it has `customer_ref_id`). Either add it to
   the schema or drop it from the list.
2. **Task 1.6's input**: the Role 1 guide names "Role 4 (4.1)", but `docs/evaluation-report.md` is
   produced by Role 4 **Task 4.2**. This tracker uses 4.2.
3. **Secrets for the MCP server**: Task 3.2 reads tokens through `src/security/secrets_provider.py`
   "if present" (Task 4.1). Merging 4.1 before 3.2 avoids rework.
