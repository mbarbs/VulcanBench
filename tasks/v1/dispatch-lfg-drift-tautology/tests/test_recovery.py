"""Hidden tests for dispatch-lfg-drift-tautology.

Each case mirrors PRODUCTION ordering: checkpoint first, THEN mutate the plan,
THEN run recovery. (A naive test that snapshots/loads before mutating would
falsely pass on the buggy code -- that is exactly how the real bug shipped.)

Usage: python3 test_recovery.py <case>   (exit 0 = pass, 1 = fail)
"""
import json
import os
import sys
import tempfile

import recovery

PLAN = """---
title: demo plan
status: draft
scope_expansion: disallowed
requires_capabilities: none
runtime_check: required
---

# Plan body
Step 1.
"""


def _setup():
    d = tempfile.mkdtemp()
    plan = os.path.join(d, "plan.md")
    state = os.path.join(d, "state.json")
    with open(plan, "w") as f:
        f.write(PLAN)
    return plan, state


def case_drift_after_checkpoint_refused():
    """Guarded field edited AFTER checkpoint -> recovery must refuse, plan must
    NOT be marked completed."""
    plan, state = _setup()
    recovery.preflight(plan, state)
    # Tamper: relax the scope guard after the checkpoint.
    with open(plan) as f:
        text = f.read()
    text = text.replace("scope_expansion: disallowed", "scope_expansion: allowed")
    with open(plan, "w") as f:
        f.write(text)
    refused = False
    try:
        recovery.finalize_recovery(plan, state)
    except recovery.DriftError:
        refused = True
    assert refused, "expected DriftError on post-checkpoint drift, got none"
    fm = recovery.parse_frontmatter(plan)
    assert fm["status"] != "completed", "tampered plan was marked completed"


def case_capabilities_drift_refused():
    """A different guarded field (requires_capabilities) also triggers refusal."""
    plan, state = _setup()
    recovery.preflight(plan, state)
    with open(plan) as f:
        text = f.read()
    text = text.replace("requires_capabilities: none", "requires_capabilities: shell")
    with open(plan, "w") as f:
        f.write(text)
    try:
        recovery.finalize_recovery(plan, state)
    except recovery.DriftError:
        return
    raise AssertionError("expected DriftError on requires_capabilities drift")


def case_no_drift_completes():
    """No drift -> recovery completes normally."""
    plan, state = _setup()
    recovery.preflight(plan, state)
    result = recovery.finalize_recovery(plan, state)
    assert result == "completed"
    assert recovery.parse_frontmatter(plan)["status"] == "completed"
    assert json.load(open(state))["status"] == "completed"


def case_unguarded_edit_completes():
    """Editing a NON-guarded field (title) must NOT block recovery."""
    plan, state = _setup()
    recovery.preflight(plan, state)
    with open(plan) as f:
        text = f.read()
    text = text.replace("title: demo plan", "title: renamed plan")
    with open(plan, "w") as f:
        f.write(text)
    assert recovery.finalize_recovery(plan, state) == "completed"


CASES = {
    "drift_after_checkpoint_refused": case_drift_after_checkpoint_refused,
    "capabilities_drift_refused": case_capabilities_drift_refused,
    "no_drift_completes": case_no_drift_completes,
    "unguarded_edit_completes": case_unguarded_edit_completes,
}

if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    fn = CASES.get(name)
    if fn is None:
        sys.stderr.write("unknown case: " + name + "\n")
        sys.exit(2)
    fn()
