#!/usr/bin/env python3
"""Pillar 10 — Stop-gate null-hypothesis promoter.

Reuses tools.meta_hooks.verify.promoter_check against the coord's
stop-time text. Blocks the Stop event when the verdict reads UNKNOWN /
DISPUTED without reproducible evidence (verify_cmd + its output).

Payload shape (Claude Code Stop hook): `transcript_path` points at a
JSONL transcript; `stop_hook_active` is True on recursive calls (we
fall open to avoid a block-loop). We read the assistant's final message
from the transcript for the promoter_check text.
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
)

ensure_fixer_on_path()


def _final_assistant_text(transcript_path: str) -> str:
    if not transcript_path or not os.path.isfile(transcript_path):
        return ""
    try:
        last = ""
        with open(transcript_path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except Exception:
                    continue
                role = (msg.get("role") or msg.get("type") or "").lower()
                if role == "assistant":
                    content = msg.get("content") or msg.get("text") or ""
                    if isinstance(content, list):
                        parts = [
                            str(p.get("text") or "")
                            for p in content
                            if isinstance(p, dict)
                        ]
                        content = "\n".join(p for p in parts if p)
                    if content:
                        last = str(content)
        return last
    except Exception:
        return ""


def main() -> int:
    payload = read_payload()
    if payload.get("stop_hook_active"):
        # Already in a stop-hook recursion — fall open, let the surrounding
        # loop decide.
        return 0

    try:
        from tools.meta_hooks.verify import promoter_check
    except Exception as e:
        print(f"[null_hypothesis_stop] import failed: {e}", file=sys.stderr)
        return 0  # fall open on infra errors

    text = _final_assistant_text(str(payload.get("transcript_path") or ""))
    if not text:
        # Nothing to judge — fall open so empty-transcript edge cases don't
        # block completion.
        return 0

    status, reason = promoter_check(text)
    if status == "PROVEN":
        return 0

    step = read_current_step()
    step_id = step.get("step_id") or step.get("milestone") or "?"
    print(
        f"promoter={status} for step={step_id} — {reason}",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
