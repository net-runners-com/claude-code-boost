#!/usr/bin/env python3
"""Pillar 03 — Triadic VulTrial stop-gate.

Wraps tools.meta_hooks.verify.triadic_verify() so the doubter/judge
protocol runs as a hard pre-commit gate. Without the hook, triadic was
model-driven and skippable; with the hook, Stop blocks until the judge
rules PROVEN or the step is below the strong-doubter threshold.

State required from meta_orchestrator (.claude/.pipeline-state/):
- current-step.json: step dict with action/verify_cmd/success_criteria/
  attempts, plus `engagement`, `target_ip`, and `step_id`.
- state-after.json: a trimmed `state_after` snapshot (just enough for
  triadic_verify's `attempts[-1].verdict` / `attacked_endpoints` read).

Falls open (exit 0) on any infrastructure error — the doubter/judge is
expensive (~2-3 claude --print calls), so an infra failure must not
block the engagement.
"""
from __future__ import annotations
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    read_payload,
    read_current_step,
    ensure_fixer_on_path,
    FIXER_ROOT,
)

ensure_fixer_on_path()


def _read_state_after(cwd: Path) -> dict:
    p = cwd / ".claude" / ".pipeline-state" / "state-after.json"
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text())
    except Exception:
        return {}


def main() -> int:
    payload = read_payload()
    if payload.get("stop_hook_active"):
        return 0  # recursion — fall open

    cwd = Path(payload.get("cwd") or os.getcwd())
    step = read_current_step(cwd)
    if not step:
        # No state file — meta didn't write current-step.json (manual run or
        # first-boot). Fall open rather than block an operator-driven coord.
        return 0

    try:
        from tools.meta_hooks.verify import triadic_verify
    except Exception as e:
        print(f"[triadic_stop] import failed: {e}", file=sys.stderr)
        return 0

    state_after = _read_state_after(cwd)
    model = str(step.get("model") or os.environ.get("FIXER_VERIFY_MODEL")
                or "claude-haiku-4-5-20251001")

    try:
        ok, reason = triadic_verify(
            step, state_after, cwd, model, fixer_root=FIXER_ROOT,
        )
    except Exception as e:
        print(f"[triadic_stop] triadic_verify crashed: {e}", file=sys.stderr)
        return 0  # fall open on crash

    if ok:
        return 0
    # Pass the judge's reason through; the on_fail template wraps it.
    print(reason or "triadic judge refused", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
