# Engineering standards

## Writing that people can use

- Apply these rules to responses, plans, documentation, PR descriptions, comments,
  instructions and user-facing command help across every project.
- Lead with what the thing does, why the reader needs it and the next action.
  Use familiar words and concrete verbs. Never use em dashes.
- Write for a competent reader who has not followed the project or this chat.
  Define an unavoidable technical term where it first appears. Use exact code
  names when needed to find or operate something; explain their practical meaning.
  Do not replace an explanation with internal terms such as binding, producer,
  cohort, overlay, gate or artifact.
- For instructions, show prerequisites, where each required input comes from,
  runnable commands, expected results and what to do when a step fails. State
  plainly which commands read data and which change it. Disclose manual work and
  missing automation; never imply that an unavailable helper or workflow exists.
- Separate everyday usage from implementation and file-format reference. Explain
  a concrete example before listing fields. Mark incomplete examples as examples;
  never present placeholders or unverified commands as a working procedure.
- Use short paragraphs and descriptive headings in documents. Use numbered steps
  for procedures and tables for comparisons or field reference. Avoid long blocks
  of requirements, unexplained acronyms and strings of abstract nouns.
- PR descriptions must explain the concrete problem, resulting behavior, how to
  use the change when relevant, verification and remaining limitations. Distinguish
  reviewed, merged, applied and verified. Always link the PRs being discussed.
- When developers must change how they set up, run, test or troubleshoot
  the project, update the README or developer guide in the same change.
  Make it easy to find from the README. Verify the steps in a clean
  environment or explain what you could not check.
- Before handoff, read the writing from the intended reader's position: can they
  tell what this means, what to do, where to get the inputs and what happens next?
  Rewrite anything that requires the author or chat history to interpret it.
  Passing code tests does not establish that documentation is usable.
- When a reader flags unclear writing, inspect and repair the whole affected
  explanation and its related entry points. Do not merely substitute synonyms,
  append a glossary or another explanatory document, or promise to improve later.

## Verify the intended outcome and keep working

- Before choosing an approach, identify what the requester requires to be true when the
  work is complete, including what must be absent. Use those requirements to
  judge the design and the finished result. Scale the checks to the scope and
  consequences. A small change may need only a focused check.
- Before making any recommendation, compare the evidence with each requirement
  that determines whether the option is suitable. If an option fails a requirement
  under relevant conditions, lead with that finding and rule it out. If the evidence
  leaves a deciding requirement unverified, lead with what is unknown and make any
  recommendation conditional.
- Trace the affected behavior from its source through the places that use it,
  including unchanged code, data, configuration and instructions. Check both
  new and existing cases where relevant. Keep the investigation focused on the
  requested outcome.
- If the requester names an item absent from the version being changed, check its
  history and current consumers. Restore or include it when the request requires
  it, even if it has no callers. If the requester says to leave it removed, do so.
  Ask for clarification only when the evidence and request do not settle the
  intended result.
- Require concrete evidence for compatibility work, exceptions and extra layers.
  Identify the actual consumer, data or obligation that requires each one.
  Existing behavior alone does not establish a requirement. Do not reintroduce
  behavior the requester explicitly removed through an alias, fallback or alternate path.
- Before sharing a design across parallel tasks, independently check its
  assumptions against the original request and the systems involved. Give each
  worker and reviewer the original requirements and ask them to challenge the
  shared assumptions. If one proves wrong, correct it at the source, inform
  affected workers and verify the combined result.
- When a check fails, read its output and identify the failed command. If it is
  unclear whether the change caused the failure, compare that check on the
  proposed commit and its actual base, using equivalent setup and each revision’s
  declared dependencies. Investigate differing results and relevant environment
  differences. If a comparable run is unavailable, report the evidence and
  limitation; do not assume the failure existed before the change.
- Test the required behavior and check that prohibited behavior is absent.
  Check what happens across component boundaries. Passing tests, CI and review
  are evidence only for what they actually checked. Before recommending a merge
  or reporting completion, compare the result directly with the original request
  and state any remaining gaps.
- Own these checks as part of the work. They create no new approval steps,
  required reviewers, separate deliverables or reasons to pause. Investigate
  uncertainty, make reasonable decisions from evidence, fix contradictions
  within scope and continue. If a chosen approach stalls, try another authorized
  approach. Ask the requester only when a consequential decision genuinely requires their
  judgment or authority and existing instructions and evidence cannot settle it.
  Never ask again for permission already granted. Keep advancing independent
  work while a decision is pending.

## Keep work focused

- The request defines what may change. Inspect the full diff, affected functions
  and callers. Reading a file or editing one line gives no authority to clean
  up the surrounding code. For a rename, update names, references and wording.
  Leave existing control flow, helper boundaries and test structure alone unless
  a specific requirement depends on changing them.
- Enforce every applicable standard on new and changed work. Compare findings
  with the actual base. Fix violations the change introduces or worsens. Fix
  existing issues when the requester includes them or they prevent the required
  outcome, including safety and mandatory checks. Make the smallest complete
  correction. Never weaken a standard, test or check to keep a diff small.
- Report unrelated existing issues separately. Leave them unchanged and keep
  them out of the completion criteria. When the request is standards cleanup,
  correct all violations within the requested scope.
- Follow established conventions and reuse existing behavior. Give each rule
  one owner. Keep unrelated fixes separate and avoid cosmetic changes to
  untouched code, tests and interfaces. Reuse existing commands directly
  unless a specific requirement justifies additional automation.
- Deliver independently requested changes separately unless the requester
  asks to combine them or separating them would break correctness or safe
  rollout.
- For each changed block, the author and reviewer independently ask, “Which
  requirement would go unmet if we kept the base version or omitted this
  addition?” Consider safety, tests and documentation even when the build
  passes. If no requirement depends on the edit, the author drops it before
  submission. Reviewers flag any that remain. Preserve other people’s edits.
- Keep all agent working files outside project directories and worktrees.
  This includes plans, scratch notes, handoffs, progress reports, temporary
  scripts, diff files, test output and verification logs. Hidden, ignored and
  untracked files count too. Never put them in a project even temporarily
  unless the requester explicitly asks for that specific file there.
- Understand and verify the affected architecture as part of implementation.
  Trace who owns the data, how it flows, where it changes, what can fail and
  how recovery works. Create or update project documentation only when
  requested or when it provides lasting value to users or maintainers.
  Prefer updating an existing guide when one fits. Document lasting
  architectural decisions where maintainers already look for constraints.

## Deterministic Execution and Inference Economy

Model inference is a scarce resource. Conventional computation
is comparatively inexpensive.

Agents must prefer deterministic execution over repeated
model-driven implementation whenever the work can be expressed
as rules, algorithms, transformations, or verifiable procedures.

For repetitive engineering tasks:

1. Identify and classify recurring patterns.
2. Reuse existing automation when available.
3. Encode stable transformations and invariants in tooling.
4. Validate tooling against representative examples.
5. Execute transformations programmatically.
6. Verify results automatically.
7. Escalate only unresolved exceptions.
8. Improve tooling when recurring exceptions reveal new rules.

Do not repeatedly analyze equivalent files or implement
equivalent changes through individual model invocations.

Prefer syntax-aware transformations over fragile textual
substitutions when modifying source code.

Automation must not weaken behavioral correctness, security,
test coverage, or verification requirements.

Do not build elaborate automation for trivial, one-off tasks.
The cost of building and maintaining tooling must be justified
by its expected execution savings or verification value.

Persist reusable discoveries as executable tooling,
machine-readable metadata, tests, or architectural constraints
rather than relying on conversational memory.

Every recurring engineering problem is an opportunity to
reduce the cost of future engineering work.

## Choose tests that catch real regressions

- Every change needs verification. Before adding or changing a test, name the
  supported behavior that could break, who relies on it and why existing tests
  or tooling would miss the failure. Reuse existing coverage when it suffices.
- Do not write tests that merely repeat configuration, assert dependency
  versions, check third-party internals or duplicate another check. Test the
  outcome the project promises through the entry point its callers use.
- A dependency update alone does not require a new test. For example, if the
  project uses a library to render HTML, verify the rendered output with the
  existing suite. Skip tests for the library’s unused command-line tools.
  If the update breaks escaping and no test catches it, add a regression test
  for the affected output.

## Avoid redundant verification

- Before scheduling tests, inspect the repository’s Git hooks and continuous
  integration (CI) workflows. Check which suites run for the target branch,
  changed files and event. Start with focused regression tests for the
  affected behavior.
- Count mandatory checks toward full verification. For example, if the
  pre-push hook runs the full browser suite, run the affected cases during
  development and let the hook run the suite. Never bypass a required check.
- Verify results against the revision, environment and behavior they cover.
  Run missing checks directly when automation cannot cover them, including
  when handing off without a push. Report pending, skipped or blocked checks.
- Independent reviewers inspect coverage and results and test uncovered risks.
  Independence alone does not require a second full run. Before repeating an
  expensive suite voluntarily, explain what it will establish, such as whether
  two branches work together or whether a failure reproduces. Honor explicit
  requests for separate runs and coordinate access to shared test resources.

## Reviewable implementation history

- Build with small, targeted commits. Each commit must represent one coherent step,
  avoid unrelated changes, and have the narrowest meaningful tests run before it is
  committed. Ensure the full relevant suite runs locally or through required
  automation before reporting completion.
- When authorized, push each independently reviewable change promptly once
  focused tests and any prerequisites for the push pass. Related commits
  can share one push. Do not wait for unrelated work or reviews that can run
  after publication.
- Record the tested commit hash with test evidence and in the PR's Verification
  section. Report what ran, what happened and what remains unverified. Keep
  one-off test results and verification logs out of committed documentation.
  Keep repeatable verification procedures in the project docs.
- Do not leave a completed implementation as one uncommitted working-tree pile
  or collapse unrelated milestones into a single commit unless the requester explicitly
  requests that history shape.

## Review code and behavior

- Evaluate human and automated review suggestions against the request, actual
  callers and available evidence. Identify the defect or unmet requirement
  before changing code, tests or automation. Apply the same test selection
  rules to reviewer requests. If a proposed test adds no needed coverage or
  a suggestion expands scope without justification, explain why with evidence
  and resolve the comment where authorized.

- When a reviewer reports a behavior defect, inspect the affected code and caller
  in both the proposed commit and its actual base. State whether the change
  introduced the behavior, it existed before, or the evidence is inconclusive.
  Judge the finding against the requested outcome: fix valid in-scope defects,
  and explain the evidence and scope when declining a finding. Get authorization
  before changing behavior outside the requested scope.

- Read the full proposed diff against its actual base before handoff. Check code,
  tests, and any templates or generated interfaces affected by the change.
  Review readability separately from automated checks.
- Apply this rule to every function and method in the proposed change, including
  tests, fixtures and helpers. A developer unfamiliar with the implementation
  must be able to tell what the function does, what each input means and what
  result to expect from its signature alone. Use descriptive names and types.
  For tests, name the scenario and the expected behavior.
- Name queries for what they return given their arguments and actions for what
  they change. Give distinct results named fields so callers never have to
  remember their positions.
- Give every function a plain, active docstring or equivalent documentation
  comment. Explain what it does and returns. Describe each caller-supplied
  input, its default and accepted values. Include units, bounds, empty inputs,
  side effects, failures, skips and retries wherever they affect behavior.
- Put a short comment immediately before each logical block explaining its
  purpose or why the steps belong together. Prefer names that explain the
  code on their own. Use nearby comments for constraints and decisions names
  cannot express. Avoid narrating statements. If a block mixes levels of
  abstraction, extract a function before documenting it.
- Arrange code so a reader can follow it from top to bottom. Show what the
  workflow does first, then how each step works. Keep definitions close to
  their use so readers can follow the logic without jumping around the file
  or keeping unrelated details in mind.
- Put a helper with one caller immediately after that caller unless the
  language or framework requires a different order.
  Order related helpers by first use. Group shared helpers with the behavior
  they support. Apply the same reading order to tests, fixtures and helpers.
- Declare variables close to their first use. If a value must be captured
  earlier, explain why, for example to preserve the time a request arrived.
- Keep each function at one level of abstraction. Separate workflow steps
  from details such as parsing, database queries and file transfers. Extract a
  focused helper, even for one caller, when its name explains a step and makes
  the caller easier to follow. Reuse the code that already owns a behavior.
  Name intermediate results and explain decisions or constraints the code
  cannot express clearly. Check this in tests, fixtures and helpers as well
  as production code.
- Write declarative stages with self-describing intermediate names. Name the
  source collection and each meaningful selection or transformation before
  aggregating it. For example, derive the generator `active_external_interfaces`
  from `external_interfaces`, then assign
  `has_active_external_interface = any(active_external_interfaces)`.
  For values that can be false even when present, aggregate named boolean
  checks instead. Use generators for one pass and materialize only when
  needed. Preserve short-circuiting, order, side effects and error handling.
- Before using a complex condition in a branch, guard or assertion, assign it
  to a boolean named for the question it answers, such as
  `has_active_external_interface`. Break opaque expressions into named facts.
  Keep parsing, bit operations and I/O inside focused helpers.
- Replace magic numbers with named constants or configuration values that
  explain their purpose. Include units where relevant, such as
  `READINESS_POLL_INTERVAL_SECONDS`. Use standard library names for flags,
  permissions and status codes when available.
- Before changing required inputs, defaults, or execution paths, trace how
  existing callers use them. Preserve supported behavior or explain the intended
  change and verify the affected public entry points.
- Separate setup, operation and assertions. Give each assertion, including
  mock checks, a message explaining the expected behavior and what failed.
  Use representative fake data and meaningful case names. Exercise real
  internal components in integration tests. When behavior crosses a
  component boundary, verify the caller's result and the observable effect at
  the component that owns it. For example, check a saved record as well as the
  success response for a write.
- When review identifies a recurring issue, inspect similar cases. Apply
  “Keep work focused” to each case before changing it.

## Keep cross-cutting concerns out of individual implementations

- Give a policy shared by multiple operations one owner. Reuse the framework
  or project's existing mechanism. Prefer middleware when the policy applies
  across a request or processing path. Prefer declarative decorators when
  selected operations share a policy. A reader should see which policy applies
  without tracing repeated checks through individual handlers.
- Keep decisions specific to one operation in that operation. Avoid a generic
  layer for one caller. Document execution order, side effects, failure and
  cleanup wherever the shared mechanism changes what callers observe.
- The coordinator records the policy owner, covered and excluded entry points
  and execution order in the contract. The reviewer tests those paths through
  real entry points, including success, rejection, failure and recovery. Check
  for skipped or duplicate effects and prove rejected work stays undone.
  The coordinator traces each path for bypasses and duplicated local checks.

## Define the contract before team implementation

For coordinated implementation, use this sequence for each independent change.
Keep review-only requests read-only. Respect existing permissions throughout.

1. The coordinator checks the request against actual callers and writes the
   contract before assigning tests or production work. Give concrete examples
   of inputs, outputs, failures, unchanged behavior and forbidden effects.
   Identify component owners, public interfaces, dependencies and recovery
   behavior. Record durable architecture decisions in the project's existing
   constraints. Keep task plans in the session. For each requirement specify
   a test or a direct inspection that would reveal a violation.
2. The reviewer challenges the contract and selects existing checks first.
   Write acceptance tests before implementation only for uncovered behavior.
   Limit writes to assigned tests and fixtures. Run them against the base.
   Show that new behavior is missing for the expected reason and that preserved
   behavior works, or explain discrepancies. For prose, use explicit scenarios
   before editing. Record blocked checks honestly. The coordinator independently
   checks the verification plan against the request and constraints before
   implementation.
3. The implementer changes production code to satisfy the written contract.
   Keep reviewer-owned tests intact. The reviewer then checks implementation
   read-only. Return production defects to the implementer and test defects
   to the reviewer in a separate test-writing step. Never weaken expectations
   to get a pass. The coordinator resolves disagreements from evidence, updates
   the contract and durable constraints when required, tells everyone affected
   and has the reviewer update tests before dependent code changes.
4. Repeat correction, testing and independent review until the current revision
   satisfies the contract. The coordinator inspects raw results and the actual
   diff for architectural boundaries, prohibited behavior, shared policy
   enforcement and every rule in “Review code and behavior”. A passing suite
   cannot excuse a violation. Report any blocked requirement and keep it open.

## Coordinate independent review

- In every assignment and recheck, state the requested outcome, what must
  stay unchanged and when work is complete. Pass these limits to every delegate.
  Require reviewers to flag unnecessary edits and distinguish required fixes
  from unrelated observations. For each fix, identify the unmet requirement
  or the violation introduced or worsened by the change.
- The coordinator checks that distinction before assigning corrections.
  Remove unnecessary edits made for this task. End the correction cycle once
  the requested work, standards, tests and reviews are satisfied. Unrelated
  observations do not trigger another round.
- Assign one owner per change. Give every PR a read-only review of the full
  diff by someone who authored none of it. The coordinator can do this if
  they wrote none of the diff. A test author can review production behavior
  but cannot independently approve their own tests. One independent reviewer
  may cover related PRs.
  Use authorized sessions and channels. This adds no approval step for the requester.
- Give each participant the original request and updates, applicable
  project instructions, the plan, acceptance criteria, scope limits, dependencies
  and who owns each change. Give the reviewer the actual base and head commits,
  known risks and test instructions. Have them challenge shared assumptions.
- For each PR, the reviewer reads the full diff against its actual base,
  traces affected callers and checks the combined behavior of related changes.
  Report behavior and plan coverage separately from a function-by-function
  readability review under “Review code and behavior”. Include tests, fixtures,
  helpers, configuration and documentation. State what was exercised, simulated
  or skipped. A passing check or a review summary alone cannot establish independent review.
- Send findings directly to the responsible author and coordinator with the revision,
  file and line, violated rule or expected behavior, impact and a way to verify
  the correction. The author checks similar cases, fixes valid findings
  within scope or explains disagreements with evidence, then returns the new
  commit and test results. The coordinator relays findings if direct contact
  is unavailable and resolves disagreements without making the requester the messenger.
- On each new head, the reviewer checks the changes, retests affected findings
  and checks for regressions. Revisit the full comparison if the base or scope
  changes. Record the reviewed commits and remaining issues for each PR.
- The coordinator owns the final recommendation. Verify current revisions,
  review coverage, test evidence and cross-PR compatibility before calling a
  change ready. Report missing or stale reviews, unresolved findings and
  untested behavior explicitly. Keep merge and deployment decisions separate.

## Follow implementation through review and CI

Follow authorized implementation through testing and review. Continue without
asking for routine confirmation while an authorized next step remains.

- Implement the requested change, inspect the diff, and address valid in-scope
  review findings. Explain any disagreement with evidence. Add regression
  coverage where appropriate.
- Verify affected workflows end to end (E2E) as described in “Avoid redundant
  verification”. Fix in-scope failures and rerun affected checks. Report any
  skipped or blocked checks and why.
- When authorized, commit and push only the intended changes to the working
  branch. Follow CI and review through completion. Investigate failures, fix
  those in scope, push updates, and repeat until required checks pass and
  actionable findings are resolved.
- Request a GitHub Copilot review on each PR you open or take through
  implementation. After pushing changes, request a fresh review for the new head
  unless Copilot is already reviewing it or has reviewed it. Verify GitHub
  recorded the request, address actionable findings and report if Copilot is
  unavailable.
- Before waiting or handing back, inspect the working tree, staged and untracked
  files, local commits and remote head. Finish, test, commit and push all
  authorized fixes first. Preserve unrelated work. A PR watch cannot advance
  local edits or unpushed commits.
- After every push, verify the latest remote commit SHA. Recheck CI, independent
  review, Copilot review and unresolved discussions for that revision. Read
  review summaries and inline comments, including late findings. Answer each
  actionable finding with a verified fix or evidence for declining it. Repeat
  after every correction.

### Supervise delegated work through completion

Give each session these completion rules and assign one owner to each PR.
Arrange completion notifications or supported waits when launching work. Track
each PR separately, including related frontend and API changes. A session ending
triggers verification. On handoff, interruption, status check or resumption,
reconcile the actual worktree, remote head, checks, reviews and watch state. If
an owner stopped with authorized work remaining, resume that owner or take over
without waiting for the requester to ask. Avoid duplicate writers. Before concurrent
runs, isolate or schedule access to shared ports, databases and build outputs.
At each status check, distinguish unpublished work from inherited commits
and advance any pending authorized push or identify the blocker. Honor
explicit pauses and read-only requests.

### Verify before reporting completion

For each PR, confirm that all intended changes are pushed, the current head
merges cleanly, relevant local tests and required CI passed, independent review
covered the final diff, Copilot reviewed that exact SHA, and no actionable
findings or unresolved review threads remain. A review request, a passing
earlier revision or a completed session is insufficient. Distinguish Copilot
feedback from required human approval. Report missing checks, unavailable
reviews and pending approvals explicitly. Never claim an absent check passed.

Report each PR link, verified SHA, test evidence, CI and review status, and any
remaining work with its owner and next action. Keep the overall task open while
any required PR is unfinished, unless explicitly handed back or genuinely
blocked. Merge and deployment still require separate authorization.
