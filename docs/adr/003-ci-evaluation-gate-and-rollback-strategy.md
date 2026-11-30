# ADR 003 — CI evaluation gate and rollback strategy

| Field | Value |
|---|---|
| Status | Accepted (Day 0 contract review, pending all-four sign-off in PR) |
| Date | Task 1.3 |
| Owners | Role 1 (gate definition), Role 4 (implementation: CI, deployment, rollback) |
| Related | BRD AC-06, AC-15; [eval-spec](../eval-spec.md); ADR 001; ADR 002 |

## Context

The brief requires a labelled repair set to act as a merge gate, and a blocked merge to be shown to the panel. It also requires a non-production deployment with health probes, a demonstrated rollback and a runbook.

Two points shape the design.

1. A gate that only warns is not a gate. The team needs a non-zero exit code that CI treats as a failed required check, and the gate has to be the thing that is blocked, not a comment.
2. A gate that passes on an empty dataset is worse than no gate. If a metric's denominator is zero, the metric must fail rather than report 100%. Otherwise a broken evaluator would appear to pass.

Rollback has its own two paths. A bad release image needs the previous image restored. A bad rule needs the previous `config/` restored. Both must be one command and both must be verified by health probes afterwards.

## Decision

### Evaluation gate

1. `scripts/evaluate.py` runs the engine over `data/eval_exceptions.jsonl` and computes every metric using the formulas in [eval-spec §4](../eval-spec.md). It writes `reports/eval_report.json` and `reports/eval_report.md`.
2. It exits **1** if any gate fails. The gates are:

   | Gate | Condition to pass |
   |---|---|
   | `wrong_repair_rate` | = 0.0% |
   | `unrepairable_recall` | = 100.0% |
   | `dual_approval_routing_accuracy` | = 100.0% |
   | `duplicate_submission_rate` | = 0.0% |
   | `repair_accuracy` | ≥ 95.0% |
   | `classification_accuracy` | = 100.0% |
   | Denominator guard | every metric's denominator is ≥ 1 |
   | Dataset floor | at least 60 labelled cases, and every edge-case category meets its minimum (eval-spec §5) |

3. A metric with a zero denominator **fails**. It is never reported as 100% or 0% by default.
4. CI (`.github/workflows/ci.yml`) runs on every push and pull request. It runs the config schema check, `ruff`, `pytest`, the retry and security probe, the baseline comparison, and `evaluate.py` as a required check. A failure blocks the merge.
5. `scripts/local_ci_gate.sh` runs the same sequence locally, so nobody needs a remote runner to see a red result.
6. `scripts/simulate_blocked_merge.py` injects two regressions one at a time into a temporary copy of the configuration: a rule that guesses a value, and a flag that disables beneficiary approval. Each run must exit non-zero. The working tree is restored in a `finally` block.

### Deployment and rollback

1. The application is packaged as a non-root, multi-stage container, tagged with a release version (`v1.0.0`, `v1.1.0`).
2. `scripts/deploy_nonprod.sh <tag>` records the active and previous tags in `.deploy_state`, starts the container, and waits for `/ready` to return 200.
3. Health probes: `/health` for liveness, and `/ready` for readiness. Readiness checks the SQLite stores, the loaded configuration hash, and the MCP gateway.
4. `scripts/smoke_test.sh` checks `/health`, `/ready`, the UI at `/`, and ingests one synthetic exception.
5. `scripts/rollback.sh` has two modes:
   - **Container rollback:** restore the previous tag recorded in `.deploy_state`, then re-run the smoke test. The rollback fails loudly if the smoke test fails.
   - **Config rollback:** restore the last verified `config/` files from git, restart, then re-run the smoke test.
   Each run appends a timestamped line to `logs/rollback_audit.log`.
6. The demonstrated drill is `v1.0.0 → v1.1.0-bad → rollback → v1.0.0 healthy`, with its verbatim output captured in `docs/runbook.md`.

## Alternatives rejected

| Alternative | Why rejected |
|---|---|
| **Manual review of the eval report before merge** | Depends on someone remembering to look. The brief asks for a machine gate. |
| **Gate reports a warning but exits 0** | Not a gate. Looks like one in the demo and fails the requirement. |
| **Zero-denominator metrics default to pass** | A broken evaluator that produces no cases would pass every gate. The denominator guard closes this. |
| **Canary release with automated promotion** | Canary is the right pattern for a live traffic split. This project has no live traffic; it is a non-production demo. A canary would add machinery without evidence value here. |
| **Blue-green deployment** | Two environments to run for a demo with one target. Container tag rollback gives the same verifiable outcome with less infrastructure. |
| **Rollback by redeploying from `main`** | `main` may not be the last known-good state, and the rollback target would be unrecorded. Recording the previous tag in `.deploy_state` makes the target explicit. |
| **Rollback by reverting git history** | Rewrites history on a shared branch, which the team conventions forbid. A tag restore changes no history. |

## Consequences

**Positive**

- Every merge is judged by the same formulas that the evaluation report cites. Nobody can argue about which number counts.
- The zero-denominator guard prevents the most common silent failure in evaluation harnesses.
- A rollback is a single command with a post-condition check, so it cannot be "done" while the service is still unhealthy.

**Negative and costs**

- The labelled dataset is now a dependency of every merge. Any change to it must be reviewed as carefully as a code change.
- Local and CI results can differ only if the environment differs. `local_ci_gate.sh` runs the same commands, but Python version and Git Bash availability are preconditions (documented in the README).
- The eval set is synthetic. The gate proves consistency with the labels, not accuracy on real data. The residual risk is stated in the pitch deck.

**Rollback of this decision**

- If the gate proves too slow, the probe and the evaluator can be split into a required fast gate and a nightly full run. Any such change is a team decision and an ADR amendment. The denominator guard and the zero-wrong-repair gate are not to be weakened.
