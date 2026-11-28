#!/usr/bin/env python3
"""Pillar 05 + Pillar 11 — PostToolUse behavior-diff recorder.

After a Bash HTTP call completes, parse the response (status + body
summary + headers hint), compare against any simulator prediction meta
left for this step at .claude/.pipeline-state/simulator-prediction.json,
and persist a row via tools.db.record_behavior_diff(). This is what
previously ran in meta Python after the coord returned — moving it here
means the diff is recorded while the coord is still alive, so a
follow-up injection or hypothesis_gen trigger can land on the same turn.

Exit 0 regardless; this verifier never blocks.
"""
from __future__ import annotations
import hashlib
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
    bash_result_text,
    ensure_fixer_on_path,
)

ensure_fixer_on_path()


_HTTP_PATTERN = re.compile(
    r"\b(curl|wget|http|httpie|xh)\b.*https?://",
    flags=re.IGNORECASE,
)
_URL_RE = re.compile(r"(https?://\S+)")
_STATUS_RE = re.compile(r"HTTP/[\d.]+\s+(\d{3})")


def _extract_url(cmd: str) -> str:
    m = _URL_RE.search(cmd)
    return m.group(1).rstrip("'\"") if m else ""


def _parse_response(text: str) -> dict:
    """Best-effort parse of a curl response (or any mixed stdout). Pulls
    the first HTTP status line and a body summary (last ~500 chars)."""
    status = None
    m = _STATUS_RE.search(text)
    if m:
        try:
            status = int(m.group(1))
        except Exception:
            status = None
    body_summary = text[-500:] if text else ""
    return {"status": status, "body_summary": body_summary, "headers": {}}


def _read_prediction(cwd: Path) -> dict:
    p = cwd / ".claude" / ".pipeline-state" / "simulator-prediction.json"
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text())
    except Exception:
        return {}


def main() -> int:
    payload = read_payload()
    cmd = bash_command_text(payload)
    if not cmd or not _HTTP_PATTERN.search(cmd):
        return 0
    body = bash_result_text(payload)
    if not body:
        return 0

    cwd = Path(payload.get("cwd") or os.getcwd())
    step = read_current_step(cwd)
    engagement = step.get("engagement") or cwd.name
    iter_num = int(step.get("iter") or step.get("attempts") or 0)

    actual = _parse_response(body)
    expected = _read_prediction(cwd)
    payload_hash = hashlib.sha256(cmd.encode("utf-8", "replace")).hexdigest()[:16]

    try:
        from tools.roles.simulator import diff_magnitude
        mag = diff_magnitude(expected, actual) if expected else 0.0
    except Exception:
        mag = 0.0

    try:
        from tools.db import record_behavior_diff, ensure_migrations
        ensure_migrations()
        record_behavior_diff(
            engagement=engagement,
            iter_num=iter_num,
            endpoint=_extract_url(cmd),
            payload_hash=payload_hash,
            expected_json=json.dumps(expected, ensure_ascii=False)[:4000],
            actual_json=json.dumps(actual, ensure_ascii=False)[:4000],
            diff_magnitude=float(mag),
            notes=f"pipeline:behavior_diff_post step={step.get('step_id','?')}",
        )
    except Exception as e:
        print(f"[behavior_diff_post] record failed: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
