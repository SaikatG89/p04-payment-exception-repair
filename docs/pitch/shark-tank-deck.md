# Shark Tank Deck — Payment Exception Repair Workflow (Project 04)

**Six slides, 15 minutes presented, 5 minutes panel Q&A.** Presentation split follows the Capstone guidelines (§02.1). Rubric weights follow §02 (Functionality 25%, Engineering & Delivery 20%, Evaluation & Evidence 20%, Relevance to C5i 10%, Subject Matter 15%, Presentation 10%).

**Rule for this deck.** Every number on a slide must come from a file in `reports/` or from a document in `docs/` that the panel can open. Anything marked **PENDING** is filled only after its source file exists and has been checked. A slide that cannot be filled honestly is shown with its PENDING marker, not removed.

---

## Timing at a glance

| Slide | Segment | Time | Rubric criteria served |
|---|---|---|---|
| 1 | Problem and business case | 0:00–2:00 | Relevance to C5i (10%) |
| 2 | Solution design and rejected decisions | 2:00–4:00 | Subject matter (15%) |
| 3 | How the agent was driven and controlled | 4:00–6:00 | Engineering & delivery (20%) |
| 4 | Live demonstration | 6:00–11:00 | Functionality (25%) |
| 5 | Evidence: evaluation, blocked merge, security, deployment, rollback | 11:00–14:00 | Evaluation & evidence (20%) |
| 6 | Limitations, refusals and next steps | 14:00–15:00 | Presentation (10%), Subject matter |
| Q&A | Panel questions, each member on their own area | 15:00–20:00 | All criteria, scored individually |

---

## Slide 1 — The problem and what it costs (2:00)

**Headline:** Rejected payments wait in a queue, and every case is worked from scratch.

- Four standard rejection codes drive most repairs: AC01 invalid account or IBAN, BE04 missing creditor address, RC01 invalid or missing BIC, BE01 beneficiary name mismatch.
- Three failures cost the bank: wrong repair (misdirected funds), a missed value date, and a retry that sends a payment twice.
- **Cost of status quo:** qualitative today. The client's handling time and cut-off breach cost are **PENDING the client team's data** (BRD A-8). We do not quote a figure until it is measured.

**Speaker owner:** Role 1 (problem and business case).

---

## Slide 2 — What we built and what we rejected (2:00)

**Headline:** Deterministic repair, verified references, two people for risk, and idempotent submission.

- Diagram: `docs/solution-design.md` §2. Payment → classifier → repair engine → router → orchestrator → scoped MCP gateway → ledger and audit.
- Four rules the panel will test:
  1. Rules are configuration, not prompts (ADR 001).
  2. Dual approval for any beneficiary change, and above threshold (ADR 002).
  3. The key is content-addressed and computed in one place (ADR 002).
  4. The gate and the rollback are machine checks (ADR 003).
- **Rejected alternatives to name out loud:** LLM decisions, random per-request keys, `payment_id`-only keys, approval as a request flag, approval checked only in the UI.

**Speaker owner:** Role 1 (design and rejected decisions).

---

## Slide 3 — How the agent was driven and controlled (2:00)

**Headline:** The agent typed the code. The team decided what merged.

- Standards live in `CLAUDE.md` (under 150 lines), read by every session. Repair rules are not in any prompt (AC-03).
- One fresh session per numbered task. One branch and one pull request per task, approved by another member before merge.
- **Caught defects, shown with their evidence in `docs/agent-review-log.md`.** Examples from Role 1 work: an agent-drafted schema example used a real published bank IBAN, which breaks the synthetic-data rule; a hand-typed IBAN had the wrong check digits; a JSON key was duplicated, which silently dropped a restriction. Each was fixed and guarded by a test.
- **Refused merges:** any change that breaks a gate is blocked, not reviewed around.

**Speaker owner:** Role 2 (agent governance). Role 1 supports with the defects from the contract work.

---

## Slide 4 — Live demonstration (5:00)

**Headline:** Ingest, repair, approve, retry, and show the trail.

| Checkpoint | Time | What the panel sees | Source of truth |
|---|---|---|---|
| C-1 | 0:00–1:00 | `/health` and `/ready` return 200; the synthetic batch loads | `docs/demo-script-role3.md` |
| C-2 | 1:00–2:15 | One AUTO_REPAIRED case with its rule ID and reference citation; one UNREPAIRABLE refusal with its reason | Role 3 demo script |
| C-3 | 2:15–3:30 | A BE01 beneficiary diff, a four-eyes rejection, an approval, and the audit trail | Role 3 demo script |
| C-4 | 3:30–4:30 | "Simulate Forced Retry (3x)": identical key, identical submission ID, ledger count 1 | Role 3 demo script |
| C-5 | 4:30–5:00 | Hand-off to CI: the blocked-merge proof, then the rollback drill | Role 4 |

- **Fallback.** A recorded video of the same run, prepared before the session. Switch on the first network failure (`docs/demo-fallback-checklist.md`).
- **Status:** PENDING. The demo script and the running UI do not exist yet. Each click must be verified against the running app before this slide is final.

**Speaker owner:** Role 3 (live demonstration).

---

## Slide 5 — Evidence (3:00)

**Headline:** Every gate is a number, and a failing gate blocks the merge.

| Evidence | Source | Status |
|---|---|---|
| Labelled set: 63 cases, 12 categories, seed 42 | `data/eval_exceptions.jsonl`, `docs/eval-spec.md` §2 | Measured (dataset composition) |
| Repair accuracy vs gate ≥ 95.0% | `reports/eval_report.json` | **PENDING** |
| Wrong-repair rate vs gate = 0.0% | `reports/eval_report.json` | **PENDING** |
| Naive baseline vs engine, with deltas | `reports/baseline_comparison.json` | **PENDING** |
| Duplicate-submission rate under forced retries = 0.0% | `reports/idempotency_and_boundary_report.json` | **PENDING** |
| Blocked merge: two injected regressions, each exits non-zero | `docs/blocked-merge-evidence.md` | **PENDING** |
| Security scans and triage | `docs/security-evidence.md` | **PENDING** |
| Non-prod deployment, health probes, rollback drill | `docs/runbook.md` | **PENDING** |

**Speaker owner:** Role 4 (CI, security, deployment, rollback). Role 1 presents the metric definitions.

---

## Slide 6 — Limitations, refusals and next steps (1:00)

**Headline:** What it does not do, stated before the panel asks.

- **Limitations.** Synthetic data only. Bank identifiers are synthetic. Single-node SQLite. Config changes need a restart. A crash during submission needs a manual runbook step.
- **Refusals.** Never guesses a missing or ambiguous reference. Never repairs an amount, currency, date or debtor. Never submits a beneficiary change or an above-threshold payment without a second person. Never lets an approver approve their own case. Never logs raw account numbers.
- **Next steps.** Replace synthetic references with the client's verified sources. Measure the manual queue to ground the cost case. Add rule hot-reload with versioned rollback. Move the ledger to a managed store before setting a throughput target.

**Speaker owner:** Role 1 (limitations and next steps).

---

## Panel Q&A — ownership (5:00)

Each member answers for their own area and must be able to answer for the whole design.

| Area | Primary | Typical questions |
|---|---|---|
| Business case, BRD, schemas, eval spec, synthetic data | Role 1 | Why these thresholds? How is the labelled set built and why is it independent of the engine? Why is BE04 always pending? |
| Repair engine, config rules, agent governance | Role 2 | How does a rule change get reviewed? Why does the engine never guess? What did the agent get wrong? |
| MCP gateway, idempotency, API, console | Role 3 | How do duplicates fail to happen? What stops a direct MCP call bypassing approval? What does the audit log hold? |
| CI gate, security, deployment, rollback | Role 4 | What blocks a merge? Where are the secrets? How long does a rollback take and how is it checked? |

**Rule for answers.** Say "I don't know; here is how we would find out" rather than guess. Point to the file.

---

## Pre-panel checks (owner: Role 1, Task 1.7)

- [ ] Every number on slides 1–6 has a source file that exists in the repository.
- [ ] Every PENDING item is either filled from a checked file or shown as PENDING on the day.
- [ ] Slide count is six. Presentation time is 15 minutes, plus five for Q&A.
- [ ] The recorded fallback video exists and has been played through once.
