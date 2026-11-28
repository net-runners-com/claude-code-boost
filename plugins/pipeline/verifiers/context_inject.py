#!/usr/bin/env python3
"""Pillars 01 / 07 / plus the planner-brain — SessionStart / UserPromptSubmit
context injector.

Assembles three layers of context the coord session wouldn't otherwise
re-read on every turn:

1. Recon priors — the one-shot priors.md file seeded at engagement start
   (tools.roles.recon_priors). A short excerpt — the full file is too
   large to inject per-turn.
2. Skill library — the top-ranked skills for the current step's action
   (tools.roles.skill_library.retrieve_skills).
3. Recent attempts — the last 3 attempt verdicts from
   .claude/.pipeline-state/state-after.json, so the coord sees what it
   has already tried without re-reading the transcript.

CLI: `--event session.start` or `--event prompt`. The session.start
variant omits layer 3 (no attempts yet). Stdout is the assembled block;
the pipeline runner wraps it as additionalContext. Exit 0 always.
"""
from __future__ import annotations
import argparse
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


def _priors_excerpt(cwd: Path, max_chars: int = 1200) -> str:
    p = cwd / "findings" / "priors.md"
    if not p.is_file():
        return ""
    try:
        text = p.read_text(errors="replace")
    except Exception:
        return ""
    return text[:max_chars].strip()


def _skills_block(step: dict) -> str:
    action = str(step.get("action") or "").strip()
    if not action:
        return ""
    try:
        from tools.roles.skill_library import retrieve_skills
    except Exception:
        return ""
    try:
        hits = retrieve_skills({"action": action}, top_k=3)
    except Exception:
        return ""
    if not hits:
        return ""
    lines = []
    for h in hits:
        name = h.get("description") or h.get("skill_name") or "?"
        score = h.get("score")
        lines.append(f"- {name} (score={score})")
    return "\n".join(lines).strip()


def _recent_attempts(cwd: Path) -> str:
    p = cwd / ".claude" / ".pipeline-state" / "state-after.json"
    if not p.is_file():
        return ""
    try:
        data = json.loads(p.read_text())
    except Exception:
        return ""
    attempts = (data or {}).get("attempts") or []
    if not attempts:
        return ""
    lines = []
    for a in attempts[-3:]:
        verdict = str(a.get("verdict") or "").strip()[:200]
        lines.append(f"- attempt {a.get('n','?')}: {verdict}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--event", default="prompt",
                    choices=("prompt", "session.start"))
    ns = ap.parse_args()

    payload = read_payload()
    cwd = Path(payload.get("cwd") or os.getcwd())
    step = read_current_step(cwd)

    sections: list[tuple[str, str]] = []

    priors = _priors_excerpt(cwd)
    if priors:
        sections.append(("recon priors (unverified hints)", priors))

    skills = _skills_block(step)
    if skills:
        sections.append(("relevant skills", skills))

    if ns.event == "prompt":
        attempts = _recent_attempts(cwd)
        if attempts:
            sections.append(("recent attempt verdicts", attempts))

    if not sections:
        return 0

    out: list[str] = []
    for title, body in sections:
        out.append(f"[{title}]")
        out.append(body)
        out.append("")
    sys.stdout.write("\n".join(out).rstrip() + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
