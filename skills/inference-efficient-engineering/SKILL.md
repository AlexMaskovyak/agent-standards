---
name: inference-efficient-engineering
description: Execute engineering objectives with deterministic automation, economical model delegation, and independent verification. Use for repository-wide changes, migrations, refactoring, repetitive implementations, codemods, CI/CD, test automation, architectural enforcement, multi-agent orchestration, long-running objectives, or work where inference cost, repeated human intervention, and reliable resumability matter.
---

# Inference-Efficient Engineering

Minimize the total cost of producing accepted, correct engineering outcomes, including model inference, human supervision, rework, and tooling maintenance. Never trade correctness, security, or required verification for lower inference consumption.

## 1. Route work by actual need

Act as the controller: own scope, architecture, sequencing, invariants, integration, risk, and acceptance. Select the least costly execution mechanism capable of satisfying the task's requirements.

| Priority | Executor | Appropriate work |
|---|---|---|
| 1 | Deterministic computation | Inventories, dependency graphs, known transformations, file moves, generation, checks, tests, comparisons, reporting |
| 2 | Economical reasoning model | Bounded classification, implementation, tool construction, debugging, test construction, exception repair |
| 3 | Strong reasoning model/controller | Novel architecture, ambiguous semantics, complex failures, sensitive lifecycle/security decisions, consequential tradeoffs |
| 4 | Independent reviewer of sufficient capability | Risk-based semantic review, security, verification integrity, unresolved correctness concerns |

Use available model and delegation capabilities rather than assuming any provider, model name, price, or orchestration tool. Choose for demonstrated capability, risk, and expected total cost (including rework and context overhead), not price alone. Use existing tools directly when they suffice. Do not delegate a deterministic operation to a model merely because delegation exists.

Delegate substantial lower-level reasoning and tooling implementation to suitable cheaper models when available and beneficial. Do not make the controller the default implementation worker. Avoid delegation overhead for trivial tasks. If delegation or cost information is unavailable, proceed economically with existing capabilities; disclose material limitations rather than fabricating model routing. Do not silently substitute expensive workers or purchase additional inference.

Give each worker a bounded objective, necessary context, exact ownership, constraints, acceptance criteria, and verification commands. Require a concise result with changed files, commands/results, evidence, and unresolved exceptions. Avoid sending entire repositories, repeated logs, or unrelated conversation history. Reuse worker outputs instead of independently rediscovering them. Use isolated worktrees or equivalent ownership controls when concurrent edits warrant it. Prevent recursive spawning and conflicting ownership unless explicitly authorized. Honor user/runtime concurrency limits; default to at most one concurrently active delegated worker when unspecified. Sequential delegation is permitted.

## 2. Establish the objective and execution envelope

Read applicable repository instructions, existing automation, and relevant architectural constraints. Record the intended outcome, non-goals, observable acceptance criteria, authoritative behavioral references, required checks, risks, dependencies, and authorized operations.

Partition substantial work into independently verifiable milestones. Reuse existing task plans and machine-readable inventories; invalidate and refresh only the portions affected by changed inputs. Record the base revision, pending work, active ownership, and completion evidence. Use user-specified time, inference, concurrency, and spending limits. If no limit is given, select a bounded milestone appropriate to the objective; do not assume permission to consume unlimited resources. Do not invent telemetry or claim a prompt-level budget is mechanically enforced. When reliable telemetry is unavailable and budget matters, bound execution by milestone and checkpoint. Do not spend beyond authorization or infer permission for destructive work, publication, merging, or deployment.

## 3. Convert recurring reasoning into computation

Before performing repetitive engineering work:

1. Discover representative patterns and existing tools; inventory and classify inputs programmatically.
2. Define transformation rules, preconditions, invariants, expected output, and unsupported cases once.
3. Reuse existing automation when practical. Compare the cost of new tooling with repeated manual/model execution and its expected future verification value.
4. Delegate necessary tool implementation to an economical capable model, then validate it on representative positive, negative, boundary, and unsupported examples.
5. Execute deterministic transformations in batches. Record machine-readable outputs and exceptions.
6. Verify independently using appropriate tests and invariants.
7. Route bounded exceptions to economical reasoning first; escalate only when complexity or risk warrants it.
8. Encode newly discovered recurring patterns in the tool or contract, revalidate, and repeat.

Use syntax-aware parsers, compiler APIs, AST transforms, or established codemods for source code where appropriate; avoid fragile textual substitutions when syntax or semantics matter. For bulk edits, consider dry runs, explicit manifests, collision/omission detection, base-state checks, reproducible ordering, idempotence or explicit detection of prior execution, scoped changes, and reversible batches. Refuse or report unsupported cases rather than guessing. Preserve unrelated changes.

Do not build elaborate automation for trivial one-offs, introduce overlapping tooling, or overgeneralize from an unrepresentative example. Do not confuse syntactic similarity with semantic equivalence, particularly for authorization, lifecycle, concurrency, state transitions, and external interfaces.

Persist useful discoveries as executable tooling, structured metadata, fixtures, tests, or enforceable architectural rules in agreed repository locations. Make reusable tools discoverable through existing repository documentation. Aim to eliminate the next occurrence of a human correction rather than simply fixing the present instance.

## 4. Protect verification integrity

Establish existing behavior and relevant baseline evidence before modifying sensitive or migration-critical code. Validate transformation tooling itself independently of the transformation output. Prefer actual observable behavior and authoritative contracts over implementation assumptions.

- Preserve approved baselines, assertions, required gates, security invariants, accessibility, and existing coverage. Do not weaken, skip, suppress, or rewrite expected results to make work pass. Changes to acceptance criteria or protected references require explicit authorization.
- Use deterministic checks wherever they can establish correctness: compiler/type checking, static analysis, contract tests, dependency rules, integration tests, browser tests, visual comparisons, and domain-specific invariants.
- Demonstrate that new enforcement detects a prohibited case and accepts a valid one. Treat a green result as insufficient if checks are skipped, stale, incorrectly selected, or unable to detect the claimed defect.
- Run focused verification during iteration; run all required broader checks at integration and acceptance boundaries. Do not eliminate required verification merely because it is expensive.
- Use independent review when semantic judgment or risk warrants it; use a reviewer distinct from the implementer. Do not duplicate extensive analysis where deterministic evidence is conclusive. Keep reviewers' acceptance criteria independent of implementer claims.
- Distinguish pre-existing defects from regressions. Investigate failures, repair within scope, and re-run relevant checks. Report unavailable, failed, or unexecuted verification explicitly; never claim parity or completion without evidence.
- Use synthetic or appropriately authorized data and avoid exposing secrets, sensitive records, or credentials in tools, logs, test artifacts, or delegated context.

## 5. Execute and resume without babysitting

For each authorized milestone, classify -> specify -> implement or delegate -> run tools -> verify -> resolve exceptions -> integrate -> checkpoint. Continue independent authorized work when one item is blocked and sufficient budget remains. Avoid unnecessary progress requests or repeated approval for reversible, in-scope decisions. Escalate genuine missing requirements, authorization, consequential ambiguity, unsafe actions, and conflicts in authoritative criteria; record ordinary failures and work through them.

Maintain a compact checkpoint in the repository's established planning location, including:

- Objective, scope, acceptance criteria, and base/current revisions.
- Completed and remaining milestones, dependencies, and ownership.
- Reusable tools, input manifests, transformation rules, and verification commands.
- Evidence: exact checks executed, results, relevant artifacts, and unresolved failures.
- Decisions, exceptions, resource usage when observable, and the next executable step.

On resumption, read the checkpoint and changed inputs; do not repeat valid discovery or verification. Stop at the authorized milestone or budget boundary; leave a coherent, recoverable state and do not claim completion of outstanding work.

## 6. Measure leverage, not activity

Report accepted outcomes, verification evidence, remaining gaps, reusable automation, delegation used, and consequential decisions. Where measurable, compare premium inference consumption, total cost, human interventions, elapsed time, and rework against prior execution. Do not invent usage or savings; distinguish observations from estimates.

Optimize for more independently verified work accomplished with less human intervention and less repeated inference. Prefer durable reductions in future cost over raw commit count, agent count, or tool count.
