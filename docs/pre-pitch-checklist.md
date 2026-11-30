# Pre-Pitch Checklist — Project 04

Audit date: Task 1.7 (Role 1), against branch `r1/task-1.7-audit`. Source: the Capstone guidelines' pre-pitch deliverables (§02) and the Role 1–4 execution guides.

**Rule.** READY means the artefact exists at the stated path **and** its check passes. Anything else is MISSING, with the owning role. A draft is not READY. Anything not in version control before the panel cannot be claimed.

**Status at this audit: 19 READY · 42 MISSING.** Role 1 scope is complete except for the two pitch documents, which need measured results. Roles 2, 3 and 4 have no code or evidence in the repository yet.

---

## 1. Repository and clean clone

| # | Item | Path | Status | Owner | Action |
|---|---|---|---|---|---|
| 1.1 | Root README with setup, run instructions and architecture diagram | `README.md` | MISSING | Role 4 (Task 4.6) | Currently a 13-line stub. Needs setup, run, test, gate commands and an evidence index. The diagram can be taken from `docs/solution-design.md` §2 |
| 1.2 | Clean-clone verification script | `scripts/verify_clean_clone.sh` | MISSING | Role 4 (Task 4.6) | Create. Must clone to a fresh directory, install, run the gates, and tear down |
| 1.3 | Demo launcher | `scripts/run_demo.sh` | MISSING | Role 4 (Task 4.6) | Create |
| 1.4 | Dependency declaration | `pyproject.toml` | READY | Role 1 (skeleton) | Declares Python 3.12 and dev tools. Verified: `uv pip install -e ".[dev]"` succeeds on Python 3.12.16 |
| 1.5 | Local CI parity script | `scripts/local_ci_gate.sh` | MISSING | Role 4 (Task 4.2) | Create |

## 2. Specification pack

| # | Item | Path | Status | Owner | Action |
|---|---|---|---|---|---|
| 2.1 | BRD with AC-01…AC-15 in Given/When/Then, traceability, success metrics | `docs/brd.md` | READY | Role 1 | Pending team sign-off on open assumptions §10 |
| 2.2 | Solution design (components, sequence flows, data model, failure modes, security boundaries) | `docs/solution-design.md` | READY | Role 1 | Contract review by all four members is still to be held (task plan §3) |
| 2.3 | ADR 001 — config-driven rules over prompts | `docs/adr/001-config-driven-rules-over-prompts.md` | READY | Role 1 | — |
| 2.4 | ADR 002 — idempotency and dual-approval boundaries | `docs/adr/002-idempotency-and-dual-approval-boundaries.md` | READY | Role 1 | — |
| 2.5 | ADR 003 — CI evaluation gate and rollback | `docs/adr/003-ci-evaluation-gate-and-rollback-strategy.md` | READY | Role 1 | — |
| 2.6 | Sequenced task plan, four tracks, handoffs, verification checks | `docs/task-plan.md` | READY | Role 1 | — |
| 2.7 | Canonical JSON Schemas (`additionalProperties: false`, pinned versions) | `schemas/payment_exception.schema.json`, `schemas/repair_proposal.schema.json`, `schemas/audit_event.schema.json`, `schemas/eval_case.schema.json` | READY | Role 1 | Validated by `tests/test_schemas.py` and `tests/test_eval_spec.py` |
| 2.8 | Evaluation specification (formulas, gates, denominator guards, exit codes) | `docs/eval-spec.md` | READY | Role 1 | Role 2 (baseline) and Role 4 (gate) must implement it exactly |
| 2.9 | Team conventions (locked Day 0) | `docs/team-conventions.md` | READY | Team | — |
| 2.10 | CLAUDE.md (under 150 lines) with permission boundary | `CLAUDE.md` | MISSING | Role 2 (Task 2.1) | Create |
| 2.11 | Config: repair rules (versioned) | `config/repair_rules.yaml` | MISSING | Role 2 (Task 2.2) | Create. Must use the rule IDs in eval-spec §3.2 |
| 2.12 | Config: approval thresholds and beneficiary field list | `config/approval_thresholds.yaml` | MISSING | Role 2 (Task 2.2) | Create. Values must match eval-spec §3.3 (Role 4 checks equality) |

## 3. Agent engineering record

| # | Item | Path | Status | Owner | Action |
|---|---|---|---|---|---|
| 3.1 | Reusable skill: add or change a repair rule | `.claude/skills/add-repair-rule.md` | MISSING | Role 2 (Task 2.1) | Create |
| 3.2 | Hooks: block secrets and raw PII; validate rule schema | `.claude/settings.json` (or `scripts/hooks/`) | MISSING | Role 2 (Task 2.1) | Create. Must also deny reads of `.env*` |
| 3.3 | Agent permission boundary document | `docs/agent-boundaries.md` | MISSING | Role 2 (Task 2.1), used by Role 4 (Task 4.1) | Create |
| 3.4 | Agent review log, Role 1 entries | `docs/agent-review-log.md` | READY | Role 1 | 13 entries (R1-01…R1-13), each tied to a commit and a guard |
| 3.5 | Agent review log, Roles 2–4 entries | `docs/agent-review-log.md` | MISSING | Roles 2, 3, 4 | Each role appends real defects in its own PR |

## 4. Synthetic data and labelled evaluation set

| # | Item | Path | Status | Owner | Action |
|---|---|---|---|---|---|
| 4.1 | Deterministic generator with `--seed` and self-verification | `scripts/generate_synthetic_data.py` | READY | Role 1 | Verified: same seed gives byte-identical output (test); exits 1 on any check failure |
| 4.2 | Mock bank directory (ambiguity and name traps) | `data/ref_banks.json` | READY | Role 1 | 9 banks; two verified DE banks share clearing code `55500001` |
| 4.3 | Mock account-format rules | `data/ref_accounts.json` | READY | Role 1 | DE, GB, NL, IE |
| 4.4 | Mock customer master (verified, unverified, incomplete, duplicate rows) | `data/ref_customers.json` | READY | Role 1 | 82 rows covering 80 customer IDs |
| 4.5 | 500-message sample batch | `data/sample_rejected_payments.json` | READY | Role 1 | 500 records, all schema-valid |
| 4.6 | Labelled evaluation set (at least 60 cases, every category and edge tag covered) | `data/eval_exceptions.jsonl` | READY | Role 1 | 63 cases, 12 categories; coverage minimums in eval-spec §5 all met |
| 4.7 | Data README (synthetic-only rules, residual risk) | `data/README.md` | READY | Role 1 | — |
| 4.8 | Evaluation harness (`evaluate.py`) | `scripts/evaluate.py` | MISSING | Role 4 (Task 4.2) | Create. Must exit 0/1/2/3 as eval-spec §7 |
| 4.9 | Naive baseline runner and comparison | `src/eval/baseline_runner.py`, `src/eval/compare_baseline.py` | MISSING | Role 2 (Task 2.5) | Create. Must follow eval-spec §4.7 exactly |
| 4.10 | Baseline comparison output | `reports/baseline_comparison.json` | MISSING | Role 2 (Task 2.5) | Generated by a real run; never hand-written |
| 4.11 | Evaluation report (numbers from live runs only) | `docs/evaluation-report.md`, `reports/eval_report.json`, `reports/eval_report.md` | MISSING | Role 4 (Task 4.2) | Generated by `evaluate.py` |

## 5. Engine, gateway and API

| # | Item | Path | Status | Owner | Action |
|---|---|---|---|---|---|
| 5.1 | Config loader (strict, fails on malformed rules) | `src/config/loader.py` | MISSING | Role 2 (Task 2.2) | Create |
| 5.2 | Classifier, reference store, router | `src/engine/classifier.py`, `src/engine/reference_store.py`, `src/engine/router.py` | MISSING | Role 2 (Tasks 2.3–2.4) | Create |
| 5.3 | Repair engine and orchestrator (only place the key is computed) | `src/engine/repair_engine.py`, `src/engine/orchestrator.py` | MISSING | Role 2 (Task 2.4) | Create |
| 5.4 | Idempotency store (SQLite, `BEGIN IMMEDIATE`) | `src/mcp_gateway/idempotency.py` | MISSING | Role 3 (Task 3.1) | Create |
| 5.5 | MCP server, schemas, auth, client adapter | `src/mcp_gateway/server.py`, `schemas.py`, `auth.py`, `client.py` | MISSING | Role 3 (Task 3.2) | Create |
| 5.6 | FastAPI workflow and four-eyes approval | `src/api/app.py`, `src/api/store.py` | MISSING | Role 3 (Task 3.3) | Create |
| 5.7 | Operations console | `ui/` (mounted at `/`) | MISSING | Role 3 (Task 3.4) | Create. Must include loading, empty and error states |
| 5.8 | Retry and boundary probe | `scripts/run_retry_and_security_probe.py` | MISSING | Role 3 (Task 3.5) | Create. Exits 1 on any duplicate or bypass |
| 5.9 | Probe report | `reports/idempotency_and_boundary_report.json` | MISSING | Role 3 (Task 3.5) | Generated by a real run |
| 5.10 | Live demo script (timed, every click verified) | `docs/demo-script-role3.md` | MISSING | Role 3 (Task 3.6) | Create after the UI runs |
| 5.11 | Recorded offline fallback video | Stored outside the repository | MISSING | Roles 3 and 4 | Record after the demo works; store the link in the demo checklist |

## 6. Security evidence

| # | Item | Path | Status | Owner | Action |
|---|---|---|---|---|---|
| 6.1 | Secrets provider (environment-injected, fails closed) | `src/security/secrets_provider.py` | MISSING | Role 4 (Task 4.1) | Create |
| 6.2 | Environment template with no real values | `.env.example` | MISSING | Role 4 (Task 4.1) | Create |
| 6.3 | Scan workflow | `.github/workflows/security.yml`, `scripts/run_security_scans.sh` | MISSING | Role 4 (Task 4.1) | Create. Run locally; record genuine output |
| 6.4 | Security evidence: scan output, triage, secrets lifecycle, permission matrix | `docs/security-evidence.md` | MISSING | Role 4 (Task 4.1) | Create from real scan output |

## 7. CI gate, blocked merge and deployment

| # | Item | Path | Status | Owner | Action |
|---|---|---|---|---|---|
| 7.1 | CI workflow (schema check, ruff, pytest, probe, baseline, evaluate as blocking gate) | `.github/workflows/ci.yml` | MISSING | Role 4 (Task 4.2) | Create |
| 7.2 | Blocked-merge simulation (two injected regressions) | `scripts/simulate_blocked_merge.py` | MISSING | Role 4 (Task 4.3) | Create |
| 7.3 | Blocked-merge evidence | `docs/blocked-merge-evidence.md` | MISSING | Role 4 (Task 4.3) | Create from real output |
| 7.4 | Container image (non-root, multi-stage) | `Dockerfile` | MISSING | Role 4 (Task 4.4) | Create |
| 7.5 | Compose stack with persistent volumes | `docker-compose.yml` | MISSING | Role 4 (Task 4.4) | Create |
| 7.6 | Deploy script (records active and previous tags) | `scripts/deploy_nonprod.sh` | MISSING | Role 4 (Task 4.4) | Create |
| 7.7 | Smoke test (health, ready, UI, ingest) | `scripts/smoke_test.sh` | MISSING | Role 4 (Task 4.4) | Create |
| 7.8 | Rollback script (container and config modes) | `scripts/rollback.sh` | MISSING | Role 4 (Task 4.5) | Create |
| 7.9 | Runbook with captured rollback drill output | `docs/runbook.md` | MISSING | Role 4 (Task 4.5) | Create. The drill must be run for real |
| 7.10 | Fallback checklist | `docs/demo-fallback-checklist.md` | MISSING | Role 4 (Task 4.6) | Create |

## 8. Pitch documents

| # | Item | Path | Status | Owner | Action |
|---|---|---|---|---|---|
| 8.1 | One-page summary | `docs/pitch/one-page-summary.md` | MISSING | Role 1 (Task 1.6) | Text complete. Not READY: measured-results table reads PENDING until `reports/` exists |
| 8.2 | Six-slide deck blueprint with timing and Q&A ownership | `docs/pitch/shark-tank-deck.md` | MISSING | Role 1 (Task 1.6) | Text complete. Not READY: slides 4 and 5 hold PENDING items that depend on Roles 3 and 4 |
| 8.3 | Pre-pitch audit (this file) | `docs/pre-pitch-checklist.md` | READY | Role 1 (Task 1.7) | Re-run the audit before the panel; update every status |

## 9. Role 1 verification

| # | Check | Result |
|---|---|---|
| 9.1 | Schema tests (`tests/test_schemas.py`) | 52 passing |
| 9.2 | Eval-spec consistency tests (`tests/test_eval_spec.py`) | 7 passing |
| 9.3 | Generator and corpus tests (`tests/test_synthetic_data.py`) | 18 passing |
| 9.4 | Lint (`ruff check scripts tests`) | Clean |
| 9.5 | Generator reproduces committed data (seed 42) | Byte-identical (test) |
| 9.6 | Fresh clone of `r1/task-1.7-audit` (tip recorded in the PR), Python 3.12.16, `pytest` | 78 passing (52 schema, 7 spec, 18 corpus, 1 skeleton) |
| 9.7 | Fresh clone: `ruff check scripts tests` | Clean |
| 9.8 | Fresh clone: committed dataset bytes equal the generator's output | Yes. `data/eval_exceptions.jsonl` SHA-256 `75CACF44544FAA32480234A9BA1956AB645031F2BF48C83110D85EDCD0058EE9` (replaces the earlier `72D62F…`, which changed when malformed payment IDs were made unique, R1-15) |

---

## Open items the panel will ask about

1. The contract review of `schemas/` and `docs/solution-design.md` by all four members has not yet been held.
2. Eval-spec rule IDs and thresholds must be checked against `config/` once Role 2 lands it (task plan H-4).
3. Open assumptions in `docs/brd.md` §10 are not yet confirmed by the team. Assumption A-1 (beneficiary fields, which decides that BE04 and BIC enrichment always route for approval) and the threshold values in A-2 must be confirmed by the team. A change to either means regenerating the labelled set.
4. An independent reading of `docs/eval-spec.md` and the labelled cases was done by an AI reviewer working from the documents only. It found the defects logged as R1-15 to R1-19 (fixed) and raised minor points that are now resolved in the text. A human reading by a team member is still needed.
5. Roles 2 and 4 must implement the formulas in `docs/eval-spec.md` and report results only from a live run. Until they do, no metric can be checked against the spec.
6. Nothing else has been re-checked: no PR from Roles 2, 3 or 4 exists, so this checklist cannot be re-run against their work yet. Re-run it once those PRs are open.
7. Open gap: the format of `approval_record_id` is defined only by the audit schema pattern, not in the BRD. Define it in the solution design before the MCP work starts.
