"""Shared helpers for the fixer pipeline verifiers.

Each verifier is a small subprocess invoked by `tools/pipeline/bin/pipeline`
on a Claude Code hook. The common I/O contract:

- stdin   : the hook payload JSON (tool_name, tool_input, tool_response, ...)
- stdout  : context to inject (inject stages only)
- stderr  : operator-facing reason, surfaced through `on_fail` template
- exit    : 0 = pass; non-0 = block (gate stages) or just a warning (non-gate)

Verifiers must be side-effect-light and fast — they run inline on every
coord turn. The heavy triadic verify is the one exception; it runs on
`stop` only.
"""
from __future__ import annotations
import json
import os
import sys
from pathlib import Path


# Fixer repo root — three parents up from this file
# (tools/pipeline/verifiers/_common.py).
FIXER_ROOT = Path(__file__).resolve().parents[3]


def ensure_fixer_on_path() -> None:
    """Prepend FIXER_ROOT to sys.path so `tools.*` imports resolve when a
    verifier is executed from an engagement cwd by the pipeline CLI."""
    root = str(FIXER_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)


def read_payload() -> dict:
    """Parse the hook payload from stdin. Empty dict on error — verifiers
    must fall open (exit 0) when the payload is missing so we never block
    on infrastructure glitches."""
    try:
        raw = sys.stdin.read()
    except Exception:
        return {}
    if not raw.strip():
        return {}
    try:
        return json.loads(raw)
    except Exception:
        return {}


def read_current_step(cwd: Path | None = None) -> dict:
    """Return the per-coord-turn step context meta_orchestrator writes to
    `<eng>/.claude/.pipeline-state/current-step.json` before each spawn.

    Keys expected (all optional — verifier must tolerate missing):
      step_id, milestone, action, verify_cmd, success_criteria,
      attempts, target_ip, engagement.
    """
    base = Path(cwd or os.getcwd())
    p = base / ".claude" / ".pipeline-state" / "current-step.json"
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text())
    except Exception:
        return {}


def read_config(name: str) -> dict:
    """Read a `tools/config/<name>` JSON file. Empty dict on missing or
    malformed; verifiers never crash the coord loop on config errors."""
    p = FIXER_ROOT / "tools" / "config" / name
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text())
    except Exception:
        return {}


def read_engagement_config(cwd: Path | None, name: str) -> dict:
    """Read a per-engagement override at `<eng>/.claude/<name>`."""
    base = Path(cwd or os.getcwd())
    p = base / ".claude" / name
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text())
    except Exception:
        return {}


def bash_command_text(payload: dict) -> str:
    """Pull the `command` field out of a Bash PreToolUse payload. Empty
    string for non-Bash calls."""
    if (payload.get("tool_name") or "") != "Bash":
        return ""
    cmd = (payload.get("tool_input") or {}).get("command") or ""
    return str(cmd)


def bash_result_text(payload: dict) -> str:
    """Pull a readable chunk of a PostToolUse Bash result — either
    stdout+stderr, or the `output` field, truncated. Empty string if we
    can't find it."""
    if (payload.get("tool_name") or "") != "Bash":
        return ""
    tr = payload.get("tool_response") or payload.get("tool_result") or {}
    if isinstance(tr, str):
        return tr[:8000]
    out = str(tr.get("stdout") or tr.get("output") or "")
    err = str(tr.get("stderr") or "")
    return (out + ("\n" + err if err else ""))[:8000]
