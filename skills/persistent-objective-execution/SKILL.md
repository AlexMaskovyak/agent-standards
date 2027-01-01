---
name: persistent-objective-execution
description: Run and resume multi-milestone engineering objectives autonomously with explicit spending and time envelopes, deterministic task selection, economical delegation, checkpointed evidence, and bounded recovery. Use for persistent-mode goals, unattended engineering sessions, multi-session migrations, or repeatable long-running work that must avoid babysitting and exhausting inference allowances.
---

# Persistent Objective Execution

Own the objective as a controller, not as its primary implementer. Apply the inference-efficient-engineering skill when available; use relevant domain skills for verification. This skill adds an execution lifecycle and durable state, not a replacement architecture or a new agent platform.

## Establish once

- Read applicable repository instructions and existing task state. Use the runtime's native persistent goal/plan and an existing durable task tracker when they support the workflow. Do not invent commands, provider APIs, scheduling, budget telemetry, or model availability.
- Write the objective, non-goals, acceptance checks, authorized operations, ordered dependency milestones, known constraints, budget, and stopping rules. Keep milestones small enough to finish or checkpoint independently. Reuse existing inventories, tools and tests.
- Use an existing project planning location for durable state. If no suitable tracker exists, use the bundled local ledger: see [ledger protocol](references/ledger.md). Record the objective and task evidence outside ephemeral conversation history. Keep sensitive data and full logs out of the ledger.
- Establish an execution envelope once per authorized run. Honor the user's limits. When unspecified, use a conservative 60-minute soft deadline, at most three milestone attempts, one active delegated worker, and at most two attempts per milestone before blocking it. Do not buy inference or assume permission for an overnight run. Use a native hard wall-clock/token/spend cap when actually available. An elapsed-time/task-count checkpoint is not a token cap.
- If reliable provider usage is exposed, budget premium and worker consumption together, tracking each provider separately; default to reserving at least 90% of the weekly allowance available at the start of a run, unless the user explicitly chooses a different allowance. Never infer usage from elapsed time or number of files. If the user requires a hard token/spend cap and it cannot be enforced, ask for an alternative envelope before proceeding. Otherwise use bounded task counts and deadlines and label usage unknown.

## Dispatch loop

Continue across authorized milestones without asking for routine approvals. At each boundary:

1. Read the compact checkpoint, current revision and changed inputs. Reuse valid analysis and evidence; refresh affected inputs only.
2. Select the next dependency-ready task, prioritize high-leverage enabling work, and record ownership before dispatch. Use the ledger or native tracker, not repeated inference to reconstruct the queue.
3. Route by capability and expected total cost: existing deterministic tools first; cheaper capable models for bounded classification, tooling implementation, tests, debugging and exception correction; controller for design, acceptance decisions and difficult cases. Delegate substantial implementation by default when an economical capable worker exists. Independent review is risk-based. Never send a worker a whole repository or entire history without a specific need. Prevent recursive delegation, overlap, and unapproved concurrency. Report missing delegation capabilities rather than pretending to route.
4. Give workers a single bounded task with relevant paths, input revision, invariants, expected artifacts, verification commands, and structured result. Keep provider/model choice configurable, based on availability and actual pricing/allowances. Do not silently substitute a more expensive worker. Avoid waiting in repeated polling/model loops; use completion callbacks or blocking waits when supported.
5. For repeatable transformations, specify and validate a script/codemod once, then execute it on classified inputs and collect terse machine-readable exceptions. Prefer existing tools. Fix recurring failures at the rule/tool level; do not build elaborate tools for one-offs.
6. Verify before accepting: execute focused tests and required integration gates, preserve approved baselines/security/coverage, record exact commands, results, revision or diff identity, and artifact locations. Do not mark a task done on a worker's assertion alone. A green but skipped check is not evidence. If inputs change, invalidate affected evidence. Reserve time for required verification.
7. Record completion, failures or a recoverable partial state. Resolve ordinary failures with bounded retries; on repeated or non-progressing failure, block the task with evidence and continue independent authorized work. Escalate only genuine missing requirements, permissions, consequential tradeoffs, or risks that cannot be resolved within scope.
8. Check elapsed time, actual usage if available, attempts, remaining work, and budget before starting any new work, expensive check, or delegation. Stop dispatching before the envelope is exhausted. Checkpoint and release worker ownership; cancel or safely finish owned work as supported. Do not leave unauthorized detached work.

Keep going until all required acceptance criteria are demonstrated, the execution envelope is exhausted, every remaining task is blocked, or the user stops the run. Do not stop merely because a milestone completed while authorized capacity remains. Do not expand scope to keep a persistent loop busy. Distinguish task completion from final integration acceptance.

## Resume and report

Resume the same objective from durable state in a subsequent authorized run. Reconcile interrupted work, live workers and dirty files before another dispatch; do not overwrite unrelated work, blindly retry an interrupted mutation, or reset consumption counters to evade the cap. Check for stale baseline/revision evidence. Reuse the objective and verified outputs instead of asking the user to paste the original prompt.

Report verified outcomes, remaining tasks, blocked cases, actual vs unknown usage, worker routing, reusable tooling, and the next executable step. Record a terminal checkpoint with completion evidence or a truthful pause reason. Native persistent mode may continue within its authorized envelope; a skill alone cannot run in the background, automatically restart a stopped session, or enforce provider billing. Use a native scheduler or external runner only when available and explicitly authorized; do not build a custom daemon just to keep a model running.

## Reusable invocation

Use this skill with a concrete goal, scope, acceptance criteria and an optional envelope. Example: “Execute the repository restructuring objective, preserving API and UI behavior. Use economical delegated implementation and deterministic transformations. Run for up to 60 minutes or 10% of my weekly allowance if measurable. Continue independently across ready milestones; checkpoint and stop at the first limit. Do not merge or deploy.” Subsequent invocation: “Resume the existing objective using its recorded state and the same limits.”
