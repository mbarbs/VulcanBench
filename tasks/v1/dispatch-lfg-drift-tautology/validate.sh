#!/usr/bin/env bash
# Local validator for dispatch-lfg-drift-tautology.
# Proves broken-fails / gold-passes and regenerates gold_patch.diff.
set -uo pipefail
TASK="$(cd "$(dirname "$0")" && pwd)"

F2P=(drift_after_checkpoint_refused capabilities_drift_refused)
P2P=(no_drift_completes unguarded_edit_completes)

# The gold recovery.py: persist a baseline of guarded fields at checkpoint, and
# compare the plan's CURRENT guarded values against that persisted baseline.
write_gold() {  # $1 = workspace dir
  cat > "$1/recovery.py" <<'PY'
"""Minimal extract of dispatch-lfg's plan checkpoint + recovery contract."""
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


def _guarded_values(path):
    text = _read(path)
    out = {}
    for k in GUARDED:
        m = re.search(r"(?m)^" + re.escape(k) + r":[ \t]*(.*)$", text)
        out[k] = m.group(1).strip() if m else None
    return out


def set_status(path, status):
    text = _read(path)
    text = re.sub(r"(?m)^status:.*$", "status: " + status, text)
    with open(path, "w") as f:
        f.write(text)


def preflight(plan_path, state_path):
    """Validate and checkpoint the plan, persisting a guarded-field baseline."""
    parse_frontmatter(plan_path)
    baseline = _guarded_values(plan_path)
    set_status(plan_path, "active")
    state = {"plan": plan_path, "status": "active", "baseline": baseline}
    with open(state_path, "w") as f:
        json.dump(state, f)
    return state


def finalize_recovery(plan_path, state_path):
    """Resume an interrupted run, refusing if guarded frontmatter drifted."""
    with open(state_path) as f:
        state = json.load(f)
    baseline = state.get("baseline", {})
    current = _guarded_values(plan_path)
    for k in GUARDED:
        if baseline.get(k) != current[k]:
            raise DriftError("guarded frontmatter drifted after checkpoint: " + k)
    set_status(plan_path, "completed")
    state["status"] = "completed"
    with open(state_path, "w") as f:
        json.dump(state, f)
    return "completed"
PY
}

setup_ws() { local w; w="$(mktemp -d)"; cp -R "$TASK/repo/." "$w/"; cp -R "$TASK/tests/." "$w/"; echo "$w"; }

run_phase() {  # $1 = broken|gold ; cwd = workspace
  local label="$1" rc=0 t
  echo "--- $label (pwd=$PWD) ---"
  for t in "${F2P[@]}"; do
    if python3 test_recovery.py "$t" 2>/dev/null; then p=1; else p=0; fi
    if [ "$label" = broken ]; then
      [ "$p" = 0 ] && echo "  F2P $t -> fail (expected) ✓" || { echo "  F2P $t -> PASS (unexpected) ✗"; rc=1; }
    else
      [ "$p" = 1 ] && echo "  F2P $t -> pass ✓" || { echo "  F2P $t -> FAIL ✗"; rc=1; }
    fi
  done
  for t in "${P2P[@]}"; do
    if python3 test_recovery.py "$t" 2>/dev/null; then echo "  P2P $t -> pass ✓"; else echo "  P2P $t -> FAIL ✗"; rc=1; fi
  done
  return $rc
}

W="$(setup_ws)"; cd "$W"; run_phase broken; B=$?
write_gold "$W"; run_phase gold; G=$?
cd "$TASK"; rm -rf "$W"

# regenerate gold_patch.diff from pristine repo
D="$(mktemp -d)"; cp -R "$TASK/repo/." "$D/"; ( cd "$D" && git init -q && git add -A && git commit -qm base ); write_gold "$D"
( cd "$D" && git diff ) > "$TASK/gold_patch.diff"; rm -rf "$D"
echo "gold_patch.diff: $(wc -l < "$TASK/gold_patch.diff" | tr -d ' ') lines"

echo
if [ "$B" = 0 ] && [ "$G" = 0 ]; then echo "VALIDATION PASS: broken correct + gold functional==1.0 ✓"; exit 0
else echo "VALIDATION FAIL (broken=$B gold=$G) ✗"; exit 1; fi
