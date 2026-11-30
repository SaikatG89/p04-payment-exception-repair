# Payment Exception Repair Workflow — One-Page Summary

**Project 04 · C5i Claude Coders Capstone · Banking & Financial Services · AI-Powered Automation & Workflows**

Synthetic data only. Results below are **targets** unless marked as measured. Measured values appear only once `reports/eval_report.json` and `reports/baseline_comparison.json` exist.

---

## The problem

Payments that fail validation come back with a coded reason: a missing creditor address (BE04), an invalid account or IBAN (AC01), an invalid or missing BIC (RC01), or a beneficiary name that does not match the account (BE01). They wait in a repair queue, worked by hand against cut-off times. Each case starts from scratch, although the codes are standard and the fixes follow written rules.

The cost is concrete. A payment repaired wrongly reaches the wrong party. A payment left in the queue misses its value date. A retried resubmission can send the same payment twice. None of these costs has been measured for the client yet; that is a stated assumption (BRD A-8).

## What we built

A deterministic repair engine with four controls:

| Control | What it does |
|---|---|
| **Config-driven rules** | Every repair rule and threshold lives in version-controlled YAML, never in prompt text. Each proposal records `rule_id`, `rule_version` and a `config_hash`. |
| **Verified references only** | Repairs use verified customer and bank records. A missing or ambiguous match is declared `UNREPAIRABLE` with a reason, never guessed. |
| **Dual approval** | A payment above the per-currency threshold, or any change to a beneficiary field, goes to a second person. The rule applies at any amount, including $1. |
| **Idempotent submission** | Each submission carries a content-addressed SHA-256 key. A retry returns the original receipt. Reusing a key with a different payload is refused with HTTP 409. |

The MCP gateway that moves money re-checks thresholds and beneficiary changes itself. It does not trust the caller's flags.

## Architecture

Payment → classifier → repair engine (rules from config, checked against verified references) → router → orchestrator (the only place the key is computed) → scoped MCP gateway (idempotency store, ledger, approval check) → audit log. A FastAPI service and an operations console sit on top. CI runs the labelled evaluation as a merge gate. Full diagram and sequence flows: `docs/solution-design.md`.

## Rejected alternatives

| Rejected | Reason |
|---|---|
| LLM making repair decisions | Non-deterministic; no stable rule version to cite; fails the zero-prompt-rule requirement |
| Rules hard-coded in Python | A threshold change would need a build and a deploy, and the policy owner could not read it |
| Random key per request | Every retry looks new, so duplicates cannot be detected |
| Key from `payment_id` alone | A legitimate re-repair under a new rule version would be silently discarded |
| Approval as a request flag | The caller controls the flag; the gateway must verify an approval record instead |
| Approval checked only in the UI | Bypassed by any direct API or MCP call |

## Measured baseline

**Not yet measured.** The evaluation spec fixes the formulas and gates (`docs/eval-spec.md`). The naive baseline is defined there too, so its numbers can be reproduced. The labelled dataset has 63 cases in 12 categories, generated deterministically from seed 42. The committed dataset passes the generator's coverage checks.

| Metric | Gate (target) | Measured |
|---|---|---|
| Repair accuracy | ≥ 95.0% | PENDING — `reports/eval_report.json` |
| Wrong-repair rate | = 0.0% | PENDING |
| Unrepairable recall | = 100.0% | PENDING |
| Dual-approval routing accuracy | = 100.0% | PENDING |
| Duplicate-submission rate under forced retries | = 0.0% | PENDING — `reports/idempotency_and_boundary_report.json` |
| Naive baseline wrong-repair rate | > 0.0% (proves the dataset can detect the failure) | PENDING — `reports/baseline_comparison.json` |

## Residual risks

- **Synthetic data.** Results prove consistency with our labels, not accuracy on real payments. Real reference data, real cut-off behaviour and real rejection mixes are untested.
- **Bank identifiers are synthetic.** IBANs use reserved bank identifiers and BICs use the `SYN` prefix. Nothing here is a registered bank or account.
- **Single-node SQLite.** The idempotency store and mock ledger use SQLite transactions. That is correct at demo scale and is not a throughput claim.
- **Config changes need a restart.** Hot reload is out of scope (assumption A-7).
- **Crash during submission.** A receipt left in `IN_PROGRESS` needs an operator to resolve it through the runbook. This is a manual step.
- **Agent-written code.** Every agent defect caught in review is logged in `docs/agent-review-log.md`. Coverage is only as good as the review.

## What the system deliberately refuses to do

1. Guess a value when a reference is missing or ambiguous.
2. Repair an amount, currency, value date, debtor or payment purpose.
3. Submit any beneficiary change without a second person, however small.
4. Submit any payment above threshold without a second person.
5. Submit without a valid approval record when one is required.
6. Let an approver approve their own case.
7. Resubmit a payment whose idempotency key has already completed.
8. Write raw account numbers, IBANs or full names to logs.
9. Use a rule held in a prompt.
10. Handle rejection codes outside AC01, BE04, RC01 and BE01. These are declared `UNREPAIRABLE` for a human.

## Next steps

Replace synthetic reference data with the client's verified sources. Measure handling time and cut-off breaches on the manual queue to ground the cost case. Add hot-reload of rules with a versioned rollback. Move the ledger from SQLite to a managed store before any throughput target is set.
