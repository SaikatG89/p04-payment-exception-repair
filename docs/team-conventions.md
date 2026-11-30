# Team Conventions (locked Day 0)

The Master Playbook and the Role 1–4 guides disagree in places. **The Role 1–4 guides are the
source of truth.** Use the Master Playbook only for the ownership table. Change anything below
only through a PR that all four members approve.

## Module paths
| Concern | Path | Owner |
|---|---|---|
| Config loader | `src/config/loader.py` | Role 2 |
| Reference store, classifier, repair engine | `src/engine/{reference_store,classifier,repair_engine}.py` | Role 2 |
| Router, orchestrator, `SubmissionGatewayProtocol` | `src/engine/{router,orchestrator}.py` | Role 2 |
| Baseline runner / comparison | `src/eval/{baseline_runner,compare_baseline}.py` | Role 2 |
| Idempotency store, MCP server/client | `src/mcp_gateway/` | Role 3 |
| FastAPI app + store | `src/api/{app,store}.py` | Role 3 |
| Secrets provider | `src/security/secrets_provider.py` | Role 4 |
| Repair rules / thresholds | `config/repair_rules.yaml`, `config/approval_thresholds.yaml` | Role 2 |
| JSON Schemas | `schemas/*.schema.json` | Role 1 |

Do **not** use `src/repair_engine/...` (Master Playbook naming).

## Enums
- Proposal `status`: `REPAIR_PROPOSED` | `UNREPAIRABLE`
- `routing_decision`: `STRAIGHT_THROUGH_READY` | `PENDING_SECOND_PERSON_APPROVAL` | `UNREPAIRABLE`
- API case state: `AUTO_REPAIRED` | `PENDING_SECOND_PERSON_APPROVAL` | `APPROVED_SUBMITTED` | `REJECTED_MANUAL` | `UNREPAIRABLE`
- Rejection codes in scope: `AC01`, `BE04`, `RC01`, `BE01`

Do **not** use `AUTO_REPAIR`, `DUAL_APPROVAL_REQUIRED` or `PENDING_APPROVAL`.

## Idempotency key
`idempotency_key = sha256(canonical_json({payment_id, rule_id, rule_version, config_hash, repaired_payload}))`

The key is generated **only** in `src/engine/orchestrator.py`. The API and the MCP layer never
regenerate or randomise it. (This replaces the Master Playbook's `repair:{payment_id}:{config_version}`.)

## Thresholds
Per-currency thresholds live in `config/approval_thresholds.yaml`, not in `repair_rules.yaml`.
- `amount == threshold` → straight-through
- `amount > threshold` → second-person approval
- Any beneficiary-field change → second-person approval, whatever the amount

## Task numbering
Use the Role-guide numbers in branch names and PR titles (for example, eval-spec is **1.4**, not 1.3).

## Working agreement
- One branch per task, named `r<role>/task-<n.n>-<slug>`, for example `r2/task-2.3-repair-engine`.
- One PR per task. Another member must approve it. Nobody pushes directly to `main`.
- Start a fresh Claude Code session per task.
- Log a caught agent defect in `docs/agent-review-log.md` **in the same PR that fixes it**.
- Synthetic data only. Never put real names, IBANs, BICs or client data anywhere in the repo.
  Synthetic email addresses use reserved domains (`bank.example`, `example.com`, `*.test`).
- **Dependency gate:** before starting a task, run `/task-workflow start <id>`. If an input isn't
  merged to `main`, don't start; review or unblock the upstream PR instead.
- **Handover doc:** every task PR includes `docs/tasks/task-<id>-<slug>.md` and updates its row
  in `docs/tasks/README.md` (`/task-workflow finish <id>` writes both).
- Start Claude Code from the repo folder, or none of the project guardrails load.

## Critical-path order
1.1 → 1.2 → **contract review (all 4)** → 2.2 → 1.5 → 2.3 → 2.4 → 3.3 / 2.5 → 4.2 → 4.3.
Full dependency table and status: [docs/tasks/README.md](tasks/README.md).
Until 1.5 lands, Role 2 tests against small hand-written fixtures under `tests/fixtures/`.
