#!/usr/bin/env python3
"""Pillar 10 — Forbidden-endpoint PreToolUse gate.

Blocks Bash commands that touch any endpoint known to be a dead end
(configured in `tools/config/forbidden-endpoints.json`, optionally
extended per engagement via `<eng>/.claude/forbidden-endpoints.json`).
Writes the matching reason + hint to stderr; the pipeline `on_fail`
template wraps it for the coord. Exit 0 = pass, exit 2 = deny.
"""
from __future__ import annotations
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    read_payload,
    read_config,
    read_engagement_config,
    bash_command_text,
)


def _merge_patterns() -> list[dict]:
    base = read_config("forbidden-endpoints.json").get("patterns") or []
    override = read_engagement_config(None, "forbidden-endpoints.json").get(
        "patterns"
    ) or []
    out: list[dict] = []
    for row in list(base) + list(override):
        pat = str((row or {}).get("pattern") or "").strip()
        if pat:
            out.append({
                "pattern": pat,
                "reason": str((row or {}).get("reason") or "").strip(),
                "hint": str((row or {}).get("hint") or "").strip(),
            })
    return out


def main() -> int:
    payload = read_payload()
    cmd = bash_command_text(payload)
    if not cmd:
        return 0
    for row in _merge_patterns():
        try:
            if re.search(row["pattern"], cmd, flags=re.IGNORECASE):
                parts = [f"matched {row['pattern']!r}"]
                if row.get("reason"):
                    parts.append(row["reason"])
                if row.get("hint"):
                    parts.append(f"hint: {row['hint']}")
                print(" — ".join(parts), file=sys.stderr)
                return 2
        except re.error:
            # Malformed regex in config — fall open and log
            print(
                f"[forbidden_endpoint] bad regex {row['pattern']!r}",
                file=sys.stderr,
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
