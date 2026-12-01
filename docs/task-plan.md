# Task Plan — Payment Exception Repair Workflow (Project 04)

Numbering follows the Role guides. Branch names follow the team conventions: `r<role>/task-<n.n>-<slug>`, one branch and one PR per task, approved by another member before merge. Nobody pushes to `main` directly.

## 1. Tracks

| Track | Owner | Scope |
|---|---|---|
| Track 1 — Domain, Data, Pitch | Role 1 | BRD, schemas, design, ADRs, eval spec, synthetic corpus, deck, audit |
| Track 2 — Repair Engine and Config | Role 2 | `CLAUDE.md`, skills, hooks, `config/*.yaml`, loader, classifier, reference store, engine, orchestrator, baseline |
| Track 3 — MCP, Idempotency and UI | Role 3 | Idempotency store, MCP server and client, FastAPI app and store, operations console, retry probe, demo playbook |
| Track 4 — CI, Security, Deploy, Rollback | Role 4 | Secrets provider, security scans, evaluator, CI, blocked-merge proof, container, deploy, rollback, runbook, README |

## 2. Dependency map

```mermaid
flowchart TD
    T11[1.1 BRD] --> T12[1.2 Schemas + design]
    T11 --> T13[1.3 ADRs + task plan]
    T12 --> T13
    T11 --> T14[1.4 Eval spec]
    T12 --> T14

    T12 --> CR{{Contract review<br/>all four members}}
    CR --> T22[2.2 Rules config + loader]
    T22 --> T15[1.5 Synthetic corpus + eval set]
    T14 --> T15

    T21[2.1 CLAUDE.md, skills, hooks] --> T22
    T31[3.1 Idempotency store] --> T32[3.2 MCP server]
    T22 --> T23[2.3 Classifier + reference store]
    T23 --> T24[2.4 Engine + orchestrator]
    T32 --> T33[3.3 FastAPI workflow]
    T24 --> T33
    T33 --> T34[3.4 Console]
    T32 --> T35[3.5 Retry + boundary probe]
    T33 --> T35

    T14 --> T41[4.1 Security scans + secrets]
    T15 --> T42[4.2 evaluate.py + CI gate]
    T24 --> T42
    T35 --> T42
    T42 --> T43[4.3 Blocked-merge proof]
    T33 --> T44[4.4 Container + deploy]
    T34 --> T44
    T44 --> T45[4.5 Rollback + runbook]
    T45 --> T46[4.6 README + clean clone + demo]

    T15 --> T16[1.6 Summary + deck]
    T42 --> T16
    T43 --> T16
    T46 --> T17[1.7 Pre-pitch audit]
```

## 3. Critical path

**1.1 → 1.2 → contract review (all four) → 2.2 → 1.5 → 2.3 → 2.4 → 3.3 / 2.5 → 4.2 → 4.3 → 1.6 → 1.7**

The contract review is the first gate. It is the only point where all four tracks stop and agree the schemas before anyone builds against them. Until 1.5 lands, Role 2 and Role 3 test against small hand-written fixtures in `tests/fixtures/`, not against the generated corpus. Those fixtures must be replaced by the corpus when it lands.

The longest dependent chain is Role 2 → Role 1 → Role 2 → Role 4. Role 1's corpus is the bottleneck for the evaluator. If it slips, Role 4 can build the evaluator against the schema and the eval spec, and run it once the data exists.

## 4. Handoffs

Each handoff names the artefact, the producer, and the consumer. A consumer does not start until the producer's artefact is merged.

| # | Artefact | Producer | Consumer | Merged by |
|---|---|---|---|---|
| H-1 | `docs/brd.md` (AC-01…AC-15) | 1.1 | All tracks | Wave 1 |
| H-2 | `schemas/*.schema.json` | 1.2 | Roles 2, 3, 4 | Contract review |
| H-3 | `docs/solution-design.md` | 1.2 | Roles 2, 3, 4 | Contract review |
| H-4 | `config/repair_rules.yaml` schema and rule IDs | 2.2 | 1.4 (rule IDs), 1.5 | Before 1.5 |
| H-5 | `docs/eval-spec.md` (formulas, thresholds, case schema) | 1.4 | 4.2, 2.5, 1.5 | Before 1.5 |
| H-6 | `data/eval_exceptions.jsonl` and `data/ref_*.json` | 1.5 | 2.3, 2.5, 3.5, 4.2 | Wave 3 |
| H-7 | `src/engine/orchestrator.py` (the only key generator) | 2.4 | 3.3, 4.2 | Wave 3 |
| H-8 | `src/mcp_gateway/` tools and idempotency store | 3.1, 3.2 | 3.3, 3.5, 4.2 | Wave 2 |
| H-9 | `scripts/evaluate.py` exit codes | 4.2 | 4.3, CI | Wave 3 |

## 5. Deliverables by task

| Task | Track | Deliverables | Clean-clone verification |
|---|---|---|---|
| 1.1 | 1 | `docs/brd.md` | Markdown renders; AC IDs unique and contiguous |
| 1.2 | 1 | `schemas/payment_exception`, `repair_proposal`, `audit_event`; `docs/solution-design.md`; `tests/test_schemas.py` | `pytest tests/test_schemas.py` passes on a clean clone |
| 1.3 | 1 | `docs/adr/001..003`; this file | Each ADR has Context, Decision, Alternatives Rejected, Consequences/Rollback |
| 1.4 | 1 | `docs/eval-spec.md`; `schemas/eval_case.schema.json` | Every metric has a formula, a denominator and a gate |
| 1.5 | 1 | `scripts/generate_synthetic_data.py`; `data/*.json`; `data/eval_exceptions.jsonl`; `tests/test_synthetic_data.py` | Two runs with the same seed produce identical bytes |
| 1.6 | 1 | `docs/pitch/one-page-summary.md`; `docs/pitch/shark-tank-deck.md` | No metric in either file is absent from `reports/` |
| 1.7 | 1 | Role 1 entries in `docs/agent-review-log.md`; `docs/pre-pitch-checklist.md` | Every checklist row names a real path, and the status matches what exists |
| 2.1 | 2 | `CLAUDE.md` (under 150 lines), `.claude/skills/add-repair-rule.md`, hooks | Hook blocks a test secret and a test PII pattern |
| 2.2 | 2 | `config/repair_rules.yaml`, `config/approval_thresholds.yaml`, `src/config/loader.py` | Loader rejects malformed config; config hash stable across runs |
| 2.3 | 2 | Classifier, reference store, classifier tests | Unit tests cover NOT_FOUND and AMBIGUOUS |
| 2.4 | 2 | `src/engine/` (engine, router, orchestrator), engine tests | Zero wrong repairs on the labelled set |
| 2.5 | 2 | `reports/baseline_comparison.json` | Naive baseline shows at least one wrong repair on the traps |
| 3.1 | 3 | `src/mcp_gateway/idempotency.py`, 25-thread test | Exactly one callback execution per key |
| 3.2 | 3 | MCP schemas, auth, server, client, tests | Read-only token denied on write tools |
| 3.3 | 3 | `src/api/app.py`, `src/api/store.py`, API tests | Four-eyes refused on self-approval |
| 3.4 | 3 | `ui/` console mounted at `/` | Loading, empty and error states exist |
| 3.5 | 3 | `scripts/run_retry_and_security_probe.py`, `reports/idempotency_and_boundary_report.json` | Exits 1 on any duplicate or bypass; under 15 seconds |
| 3.6 | 3 | Role 3 review-log entries, `docs/demo-script-role3.md` | Every click in the script is checked against the running app |
| 4.1 | 4 | `src/security/secrets_provider.py`, `.env.example`, `security.yml`, `docs/security-evidence.md` | Scan output is genuine and triaged |
| 4.2 | 4 | `scripts/evaluate.py`, `ci.yml`, `local_ci_gate.sh`, `docs/evaluation-report.md` | Every number in the report matches a live run |
| 4.3 | 4 | `scripts/simulate_blocked_merge.py`, `docs/blocked-merge-evidence.md` | Both injected regressions exit non-zero |
| 4.4 | 4 | `Dockerfile`, `docker-compose.yml`, `deploy_nonprod.sh`, `smoke_test.sh` | Container runs as non-root; no `.env` in image layers |
| 4.5 | 4 | `scripts/rollback.sh`, `docs/runbook.md` | Drill output captured verbatim |
| 4.6 | 4 | `README.md`, `verify_clean_clone.sh`, `run_demo.sh`, `demo-fallback-checklist.md` | `verify_clean_clone.sh` passes from a fresh clone |

## 6. Verification checks

**Per task (before the PR is opened):**

1. `pytest` passes on the task branch.
2. `ruff check` passes with the project's configuration.
3. No file outside the task's deliverables is changed.
4. The agent-review-log entry for any defect caught in the task is in the same PR.

**Per wave (before the next wave starts):**

1. The clean-clone check passes: a fresh clone, a fresh virtual environment, `pip install -e ".[dev]"`, `pytest`.
2. Every handoff in §4 whose producer is in this wave is merged.
3. The contract review has been held if the wave is Wave 2.

**Before the panel (Task 1.7 gate):**

1. Every item in `docs/pre-pitch-checklist.md` is READY or MISSING with an owner. Nothing is marked READY without a check.

## 7. Agent-working rules for every track

- One fresh Claude Code session per numbered task.
- Each session reads `CLAUDE.md`, the BRD, and the solution design before it writes code.
- Repair rules and thresholds are never written into a prompt (AC-03).
- A caught agent defect is logged in `docs/agent-review-log.md` in the same PR that fixes it.
- Synthetic data only. No real names, IBANs, BICs or client data anywhere.
