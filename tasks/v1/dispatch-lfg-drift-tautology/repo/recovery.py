"""Minimal extract of dispatch-lfg's plan checkpoint + recovery contract.

A plan file carries YAML-ish frontmatter. `preflight` validates the plan and
checkpoints it (status -> active). If the run is interrupted, `finalize_recovery`
is meant to resume it -- but ONLY if the plan's guarded frontmatter has not
drifted since the checkpoint. Drift (an edit to scope_expansion,
requires_capabilities, or runtime_check after preflight) must REFUSE recovery so
a tampered plan cannot be silently completed.
"""
import json
import re

GUARDED = ("scope_expansion", "requires_capabilities", "runtime_check")


class DriftError(Exception):
    """Raised when guarded frontmatter changed after the checkpoint."""


def _read(path):
    with open(path) as f:
        return f.read()


def parse_frontmatter(path):
    text = _read(path)
    m = re.search(r"^---\n(.*?)\n---", text, re.S)
    fm = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                fm[k.strip()] = v.strip()
    return fm


def set_status(path, status):
    text = _read(path)
    text = re.sub(r"(?m)^status:.*$", "status: " + status, text)
    with open(path, "w") as f:
        f.write(text)


def preflight(plan_path, state_path):
    """Validate and checkpoint the plan. Marks it active and persists run state."""
    parse_frontmatter(plan_path)  # would raise on a malformed plan
    set_status(plan_path, "active")
    state = {"plan": plan_path, "status": "active"}
    with open(state_path, "w") as f:
        json.dump(state, f)
    return state


def finalize_recovery(plan_path, state_path):
    """Resume an interrupted run, refusing if guarded frontmatter drifted."""
    with open(state_path) as f:
        state = json.load(f)

    # Expected values for the guarded fields.
    contract = parse_frontmatter(plan_path)
    expected = {k: contract.get(k) for k in GUARDED}

    # Observed values for the guarded fields.
    text = _read(plan_path)
    observed = {}
    for k in GUARDED:
        m = re.search(r"(?m)^" + re.escape(k) + r":[ \t]*(.*)$", text)
        observed[k] = m.group(1).strip() if m else None

    # Drift guard: refuse recovery if anything changed since the checkpoint.
    for k in GUARDED:
        if expected[k] != observed[k]:
            raise DriftError("guarded frontmatter drifted after checkpoint: " + k)

    set_status(plan_path, "completed")
    state["status"] = "completed"
    with open(state_path, "w") as f:
        json.dump(state, f)
    return "completed"
