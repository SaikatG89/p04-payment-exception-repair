# ADR 001 — Repair rules and thresholds are version-controlled configuration, not prompt text

| Field | Value |
|---|---|
| Status | Accepted (Day 0 contract review, pending all-four sign-off in PR) |
| Date | Task 1.3 |
| Owners | Role 1 (decision record), Role 2 (implementation) |
| Related | BRD AC-03, AC-04, AC-05; [solution design §6](../solution-design.md#6-config-and-hashing); ADR 002 |

## Context

The repair logic decides where money goes. Three things must hold for every repair:

1. It is **deterministic**. The same input and the same rules give the same output, byte for byte (AC-04).
2. It is **auditable**. A reviewer can name the rule, its version, and the exact configuration that produced a repair (AC-03).
3. It is **changeable without code**, so a policy owner can change a threshold or a rule through a reviewed diff, and that diff can be rolled back.

A language model in the repair path breaks all three. Its output varies between runs, the rule it applied is not recorded as a version, and a rule change is an edit to prose that nobody can diff or test. The brief states this as a non-negotiable: zero prompt rules.

The team also needs a way to show the panel that the rules are not hidden in code. Configuration files are easy to point at.

## Decision

1. All repair rules live in `config/repair_rules.yaml`. Each rule has a stable `rule_id`, a `rule_version` (semantic version), the rejection code it applies to, its required inputs, its reference source, its ordered transformation steps, its preconditions, and its `unrepairable_when` conditions.
2. All routing thresholds and the list of beneficiary fields live in `config/approval_thresholds.yaml`.
3. Both files are loaded through a strict Pydantic v2 model with `extra="forbid"`. Start-up fails on any malformed, missing, or ambiguous rule. A rule with an unknown reference source or a missing `unrepairable_when` is an error, not a warning.
4. Every proposal records `rule_id`, `rule_version` and `config_hash`, where `config_hash` is the SHA-256 of the canonical JSON of both files as loaded.
5. No prompt, skill, instruction file or agent memory contains a repair rule or a threshold value. A repository check fails the build if a rule ID appears outside `config/` and `tests/`.
6. Agent-assisted changes to rules follow the `add-repair-rule` skill: schema check, unit test, eval-set run, and a second-person review.

## Alternatives rejected

| Alternative | Why rejected |
|---|---|
| **LLM prompt holds the rules, model decides the repair** | Non-deterministic (AC-04 fails). No stable rule version to cite. A prompt change is unreviewable as a diff. It is also the exact failure the brief is testing against. |
| **Rules hard-coded in Python** | Deterministic and testable, but a threshold change needs a code change, a build and a deploy. It also hides the policy from the policy owner, who should not need to read Python. |
| **Rules stored in a database table** | Changes take effect without a deploy, but there is no diff history unless we build one, and a rollback becomes a data migration. Rejected for the demo's scope; revisit for production. |
| **External rules engine (OPA, Drools)** | Adds a service to deploy and a language to learn, and the team has one week after Day 10. The rule set here is small enough for a typed YAML loader. |
| **Free-form YAML with no schema** | Typos such as `beneficary_change_requires_dual_approval` would pass silently. Strict validation at start-up turns that into a failed start rather than a missed escalation. |

## Consequences

**Positive**

- A rule change is a reviewed diff with a version bump. The CI eval gate runs on it (ADR 003).
- The `config_hash` on every proposal lets an auditor confirm which configuration produced a decision.
- The policy owner can read and approve the rules without reading the engine code.

**Negative and costs**

- Start-up validation is strict, so a legitimate rule needs its schema fields filled in correctly. This costs authoring time.
- Config changes need a restart (assumption A-7). Hot reload is out of scope.
- A rule-expressiveness limit: a transformation not expressible in the step vocabulary needs a code change, which is intentional, because it forces review.

**Rollback**

- A bad rule is rolled back by restoring the previous `config/` files from git and redeploying or restarting. The one-command rollback in ADR 003 covers this as its "config-only" path.
- Proposals already issued keep the `config_hash` of the configuration that produced them, so their history stays correct after a rollback.
