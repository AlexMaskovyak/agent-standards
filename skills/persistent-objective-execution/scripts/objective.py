#!/usr/bin/env python3
"""Single-controller durable objective queue; no provider or subprocess calls."""
import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate(plan):
    for key in ("objective", "base_revision"):
        require(isinstance(plan.get(key), str) and plan[key].strip(), f"missing {key}")
    for key in ("constraints", "acceptance"):
        require(isinstance(plan.get(key), list) and plan[key] and
                all(isinstance(x, str) and x.strip() for x in plan[key]), f"invalid {key}")
    tasks = plan.get("tasks")
    require(isinstance(tasks, list) and tasks, "missing tasks")
    ids = {}
    for task in tasks:
        for key in ("id", "goal"):
            require(isinstance(task.get(key), str) and task[key].strip(), f"invalid task {key}")
        require(task["id"] not in ids, "duplicate task ID")
        ids[task["id"]] = task
        require(isinstance(task.get("depends_on"), list) and
                all(isinstance(x, str) for x in task["depends_on"]), "invalid dependencies")
        require(isinstance(task.get("checks"), list) and task["checks"] and
                all(isinstance(x, str) and x.strip() for x in task["checks"]), "missing checks")
        require(task.get("status", "pending") in
                ("pending", "running", "done", "blocked"), "invalid status")
        require(type(task.get("attempts", 0)) is int and task.get("attempts", 0) >= 0,
                "invalid attempts")
        require(type(task.get("max_attempts", 2)) is int and task.get("max_attempts", 2) > 0,
                "invalid max_attempts")
        if task.get("status") in ("done", "blocked"):
            require(bool(task.get("evidence")), "terminal task lacks evidence")
    walked, visiting = set(), set()

    def visit(key):
        require(key in ids, f"unknown dependency {key}")
        require(key not in visiting, f"dependency cycle at {key}")
        if key not in walked:
            visiting.add(key)
            for dep in ids[key]["depends_on"]:
                visit(dep)
            visiting.remove(key)
            walked.add(key)
    for key in ids:
        visit(key)
    require(sum(t.get("status") == "running" for t in tasks) <= 1, "multiple active tasks")
    for task in tasks:
        if task.get("status") in ("running", "done"):
            require(all(ids[d].get("status") == "done" for d in task["depends_on"]),
                    "active or completed task has unfinished dependency")
    return ids


def dispatchable(plan):
    session = plan.get("session")
    return bool(session and not session.get("ended_at") and
                time.time() < session["deadline"] and session["starts"] < session["max_starts"])


def next_task(plan, tasks):
    active = next((t for t in tasks.values() if t.get("status") == "running"), None)
    if active:
        return {"state": "running", "task": active}
    if all(t.get("status") == "done" for t in tasks.values()):
        return {"state": "complete"}
    if not dispatchable(plan):
        return {"state": "paused", "reason": "no open execution capacity"}
    for task in tasks.values():
        if (task.get("status", "pending") == "pending" and
                task.get("attempts", 0) < task.get("max_attempts", 2) and
                all(tasks[d].get("status") == "done" for d in task["depends_on"])):
            return {"state": "ready", "task": task}
    return {"state": "blocked", "reason": "no dependency-ready task"}


def save(path, plan):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump(plan, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def execute(plan, args):
    tasks = validate(plan)
    cmd = args.command
    if cmd == "status":
        return {"objective": plan["objective"], "session": plan.get("session"),
                "queue": [{"id": t["id"], "status": t.get("status", "pending"),
                           "attempts": t.get("attempts", 0)} for t in tasks.values()],
                "next": next_task(plan, tasks)}, False
    if cmd == "next":
        return next_task(plan, tasks), False
    session = plan.get("session")
    active = next((t for t in tasks.values() if t.get("status") == "running"), None)
    if cmd == "begin":
        require(not active, "reconcile active task first")
        require(not session or session.get("ended_at"), "end prior run first")
        require(args.minutes > 0 and args.max_starts > 0, "positive limits required")
        now = time.time()
        plan["session"] = {"started_at": now, "deadline": now + args.minutes * 60,
                           "max_starts": args.max_starts, "starts": 0}
    elif cmd == "end":
        require(session and not session.get("ended_at"), "no open run")
        require(not active, "checkpoint active task first")
        require(args.reason.strip(), "reason required")
        session.update(ended_at=time.time(), reason=args.reason)
        plan.setdefault("runs", []).append(dict(session))
    elif cmd == "start":
        result = next_task(plan, tasks)
        require(result["state"] == "ready" and result["task"]["id"] == args.task,
                "task is not next ready task or run capacity unavailable")
        task = tasks[args.task]
        task.update(status="running", attempts=task.get("attempts", 0) + 1)
        session["starts"] += 1
    else:
        require(active and active["id"] == args.task, "task is not active")
        require(args.evidence.strip(), "evidence required")
        status = {"done": "done", "block": "blocked", "retry": "pending", "pause": "pending"}[cmd]
        if status == "pending" and active["attempts"] >= active.get("max_attempts", 2):
            status = "blocked"
        active.update(status=status, evidence=args.evidence)
        active.setdefault("history", []).append({"action": cmd, "at": time.time(),
                                                "evidence": args.evidence})
    validate(plan)
    return next_task(plan, tasks), True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("status", "next"):
        commands.add_parser(name)
    begin = commands.add_parser("begin")
    begin.add_argument("--minutes", type=int, default=60)
    begin.add_argument("--max-starts", type=int, default=3)
    end = commands.add_parser("end")
    end.add_argument("--reason", required=True)
    commands.add_parser("start").add_argument("task")
    for name in ("done", "retry", "pause", "block"):
        sub = commands.add_parser(name)
        sub.add_argument("task")
        sub.add_argument("--evidence", required=True)
    args = parser.parse_args()
    try:
        plan = json.loads(args.ledger.read_text())
        result, changed = execute(plan, args)
        if changed:
            save(args.ledger, plan)
        print(json.dumps(result, indent=2))
    except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
        print(f"objective: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
