---
name: task-workflow
description: Use when starting or finishing a capstone task, for example "start task 2.2", "/task-workflow start 3.1" or "task 2.1 is done". Start runs a dependency gate against docs/tasks/README.md and origin/main, and stops if an input task isn't merged. Finish writes the task handover doc and updates the tracker.
argument-hint: "start <task-id> | finish <task-id>"
---

# Task workflow: dependency gate and handover doc

`docs/tasks/README.md` is the tracker. It lists every task with its owner, hard dependencies,
key outputs, status and handover doc. Task IDs use the Role-guide numbering (for example 2.2).

## start <task-id>: dependency gate
1. `git fetch origin` so you check the real `main`, not a stale local copy.
2. Find the task's row in `docs/tasks/README.md` and read its **Depends on** column.
3. For each dependency, confirm its key outputs exist on `origin/main`:
   ```bash
   git cat-file -e origin/main:<path> && echo present || echo MISSING
   ```
   A dependency counts as satisfied **only when merged to `main`**. Work on someone's branch or
   in an open PR does not count.
4. **If anything is missing: STOP.** Do not start coding. Report:
   - each missing input, its task ID, its owner role and its current tracker status
   - what can be done safely meanwhile (dependency-free tasks, reviewing the blocking PR)
   Don't stub, mock or recreate another role's deliverable to get around the gate unless the
   human explicitly says so. If they do, record that decision in the handover doc.
5. If everything is present, create the branch from fresh `main`:
   `git switch -c r<role>/task-<id>-<slug> origin/main`, then set the tracker row to
   `In progress`.

## finish <task-id>: handover doc
1. Run every command in CLAUDE.md "Before you say a task is done" and keep the real output.
   Never write a result you did not observe.
2. Write `docs/tasks/task-<id>-<slug>.md` using the template below. The audience is all four
   teammates: say how *they* use the output, not only what changed.
3. Update the task's tracker row: status `In review`, plus the handover doc link and PR number
   if known. When the PR merges, its row is already correct, so don't make a follow-up commit
   just to change the status.
4. Add any defects caught during the task to `docs/agent-review-log.md` in the same PR.

### Handover doc template
```markdown
# Task <id> — <title>
| Owner | Branch | PR | Status | Date |
|---|---|---|---|---|
| Role <n> | `r<n>/task-<id>-<slug>` | #<n> or "not opened" | In review | YYYY-MM-DD |

## In short
Two or three sentences: what exists now that didn't before, and why it matters.

## Dependencies
- **Needed (inputs):** each input task and whether it was merged when this task started.
- **Provides (outputs):** which tasks consume this task's outputs.
- **Follow-ups owed:** anything to redo when an upstream task lands.

## What was delivered
| File | What it does | Who uses it |

## How to use it
Steps per audience (everyone / a specific role). Include exact commands.

## Verification evidence
Commands run and their real results.

## Decisions and trade-offs
What was chosen, what was rejected, and why.

## Known limitations
What it doesn't do, and the residual risk.

## Next steps
| Who | What | Blocked by |

## Shark Tank Q&A prep
Questions the panel may ask about this task, each with a short answer.
```
