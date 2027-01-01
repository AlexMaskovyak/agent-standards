# Local objective ledger

Prefer the existing task tracker if it offers an equivalent dependency queue and durable evidence. Otherwise use one JSON file per objective in the project's approved planning location. A single controller owns the ledger; workers return results to it. Do not put secrets or large logs in the ledger. Do not overwrite an existing objective or edit status by hand to bypass limits. The helper records operator-supplied evidence, not proof that a test actually ran.

Create a plan with this shape (replace the example with real scope and executable checks):

```json
{
  "objective": "Restructure frontend without changing behavior",
  "constraints": ["No merge or deploy", "Preserve approved visual baselines"],
  "acceptance": ["All required unit, browser and build checks pass"],
  "base_revision": "actual base revision",
  "tasks": [
    {"id": "inventory", "goal": "Generate dependency inventory and move map", "depends_on": [], "checks": ["Verify complete collision-free classification"]},
    {"id": "move", "goal": "Validate and apply a bounded move batch", "depends_on": ["inventory"], "checks": ["Run targeted checks and resolve all imports"]},
    {"id": "acceptance", "goal": "Run mandatory integration verification", "depends_on": ["move"], "checks": ["Run all required checks and compare approved baselines"]}
  ]
}
```

Use Python 3 (standard library only). Substitute the actual skill script path and ledger path:

```sh
python3 objective.py plan.json status
python3 objective.py plan.json begin --minutes 60 --max-starts 3
python3 objective.py plan.json next
python3 objective.py plan.json start inventory
python3 objective.py plan.json done inventory --evidence 'command; exit 0; revision; artifact path'
python3 objective.py plan.json next
python3 objective.py plan.json block move --evidence 'failure; scope; next action'
python3 objective.py plan.json end --reason 'time limit or checkpoint'
```

- `next` returns a ready task in plan order; reports terminal, paused, running, or blocked state otherwise. A task is ready only when all prerequisites are done.
- `begin` sets a soft deadline and milestone-start limit for a new user-authorized run. It refuses to replace an open run. Count each started attempt, including interrupted and failed work.
- `start` refuses a second active task, unmet dependencies, expired/ended sessions, or exhausted limits. Never dispatch without checking the native token/spend caps separately.
- `done` records the actual verification evidence; `retry` records failed-attempt evidence and returns to pending, blocking on attempt exhaustion; `block` records why human intervention or a future repair is needed. Each transition requires the active task.
- `pause` checkpoints an interrupted active task, with the same attempt limit as retry. Reconcile actual work and verify uncertain changes before using it. `end` refuses an active task; pause or resolve that task first. Evidence should be concise, cite actual revision/checks or partial state, and identify the next step.
- To alter a blocked task or invalidate stale results, explicitly reconcile the plan and affected downstream evidence; do not reset limits silently. Do not mark a failed task done to unlock dependencies.
- This helper does not execute commands, launch models, schedule runs, meter tokens, guarantee test truth, cancel in-flight work, or impose a hard timeout. It implements a local single-controller state machine. Call it at dispatch boundaries; use native runtime limits where present. Do not run concurrent controllers against the same file.
