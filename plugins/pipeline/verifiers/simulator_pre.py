#!/usr/bin/env python3
"""Pillar 11 — Simulator-first PreToolUse injection.

Before a Bash curl/http command reaches the target, invoke
tools.roles.simulator.simulate_response() to get a protocol-level
prediction of what the backend will return. The prediction is emitted on
stdout (the pipeline runner wraps it as additionalContext) so the coord
can skip known-dead-end requests without running them.

Only activates on curl/http-ish commands (the simulator is a per-request
predictor; shelling out for every `ls` would blow the latency budget).
Falls open (exit 0, empty stdout) on any error.
"""
from __future__ import annotations
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    read_payload,
    read_current_step,
    bash_command_text,
    ensure_fixer_on_path,
)

ensure_fixer_on_path()


_HTTP_PATTERN = re.compile(
    r"\b(curl|wget|http|httpie|xh)\b.*https?://",
    flags=re.IGNORECASE,
)
_URL_RE = re.compile(r"(https?://\S+)")


def _extract_url(cmd: str) -> str:
    m = _URL_RE.search(cmd)
    return m.group(1).rstrip("'\"") if m else ""


def _read_target_json(cwd: Path) -> dict:
    p = cwd / "target.json"
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text())
    except Exception:
        return {}


def _write_prediction(cwd: Path, pred: dict) -> None:
    """Persist the prediction so behavior_diff_post.py (same coord turn,
    PostToolUse) can diff it against the actual response -- this is the
    "simulator prediction meta left for this step" its own module
    docstring already documents reading from. Mirrors
    tools.meta_main.pipeline_hooks.write_simulator_prediction()'s file
    path/format so both meta_orchestrator's own inline Pillar-11 path and
    this hook-only path converge on the same contract. Never raises."""
    try:
        d = cwd / ".claude" / ".pipeline-state"
        d.mkdir(parents=True, exist_ok=True)
        (d / "simulator-prediction.json").write_text(
            json.dumps(pred, ensure_ascii=False, indent=2)
        )
    except Exception as e:
        print(f"[simulator_pre] prediction write failed: {e}", file=sys.stderr)


def main() -> int:
    payload = read_payload()
    cmd = bash_command_text(payload)
    if not cmd or not _HTTP_PATTERN.search(cmd):
        return 0

    cwd = Path(payload.get("cwd") or os.getcwd())
    step = read_current_step(cwd)
    url = _extract_url(cmd)
    target = _read_target_json(cwd)

    try:
        from tools.roles.simulator import simulate_response
    except Exception:
        return 0  # fall open — module unavailable

    request_context = {
        "url": url,
        "command": cmd[:400],
        "step_action": step.get("action", "")[:400],
        "step_id": step.get("step_id") or step.get("milestone"),
    }
    target_context = {
        "target_ip": target.get("target_ip") or step.get("target_ip"),
        "services": target.get("services") or [],
        "apps": target.get("apps") or [],
    }
    model = str(step.get("model") or os.environ.get("FIXER_SIM_MODEL")
                or "claude-haiku-4-5-20251001")

    try:
        pred = simulate_response(request_context, target_context, model,
                                 timeout_sec=30)
    except Exception as e:
        print(f"[simulator_pre] simulate_response error: {e}",
              file=sys.stderr)
        return 0

    if not pred or pred.get("simulator_error"):
        return 0

    # Stash the prediction BEFORE the confidence-gated early-return below
    # -- that gate only decides whether the prediction is worth injecting
    # as coord context, not whether it's worth diffing against the real
    # response once the request actually runs.
    _write_prediction(cwd, pred)

    conf = float(pred.get("confidence") or 0.0)
    if conf < 0.3:
        # Low-confidence predictions aren't worth injecting (per the
        # simulator module's own threshold).
        return 0

    sys.stdout.write(
        "[pipeline simulator prediction — not ground truth]\n"
        f"url: {url}\n"
        f"predicted_status: {pred.get('status')}\n"
        f"body_summary: {pred.get('body_summary','')[:300]}\n"
        f"confidence: {conf:.2f}\n"
        f"reasoning: {pred.get('reasoning','')[:300]}\n"
        "If the prediction matches a known-dead endpoint for this step, "
        "skip the request and return UNKNOWN with the missing-evidence "
        "reason instead of re-running.\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
