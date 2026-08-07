# Drift guard in `finalize_recovery` never fires

`recovery.py` checkpoints a plan in `preflight` and resumes it in
`finalize_recovery`. Recovery is supposed to REFUSE (raise `DriftError`) when a
plan's guarded frontmatter (`scope_expansion`, `requires_capabilities`,
`runtime_check`) changed after the checkpoint, so a tampered plan cannot be
silently marked `completed`.

## Symptom

The refusal never happens. A plan can be checkpointed, then have a guarded field
edited (e.g. `scope_expansion: disallowed` flipped to `allowed`), and
`finalize_recovery` still completes it as if nothing changed.

## Root cause to find

Look at how `finalize_recovery` decides whether drift occurred. It builds
`expected` and `observed` for the guarded fields and compares them. Ask where
each side actually comes from. If both are derived from the *current* plan file
at recovery time, the comparison is `x != x` -- structurally impossible to
trigger -- and the guard is dead.

A real drift check needs a baseline captured at the checkpoint and persisted
somewhere that survives the interruption (the run state is already written to
`state.json`). Recovery must compare the plan's *current* guarded values against
that *persisted* baseline, not against a fresh re-read of the same file.

## Constraints

- Editing a NON-guarded field (e.g. `title`) must still allow recovery to
  complete -- do not refuse on any change, only on guarded-field drift.
- No-drift recovery must still complete and mark the plan `completed`.
- Keep it stdlib-only.
