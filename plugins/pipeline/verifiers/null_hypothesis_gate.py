#!/usr/bin/env python3
"""Pillar 10 — PreToolUse null-hypothesis gate.

Denies Bash commands that look like a credential-sweep / endpoint spray
before they burn an iter. The matcher is intentionally conservative —
compounded with the semantic promoter_check at Stop, not a substitute for
it. Patterns are regexes; exit 0 = pass, exit 2 = deny.
"""
from __future__ import annotations
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import read_payload, bash_command_text  # noqa: E402


# Each tuple: (regex, operator-facing reason). Regexes are matched with
# IGNORECASE; keep them narrow enough that legitimate recon (nmap/ffuf
# single calls) is not swept up.
_PATTERNS: list[tuple[str, str]] = [
    (r"\bhydra\b",
     "hydra invocation — credential brute-forcer; verify cred source first"),
    (r"\bmedusa\b",
     "medusa invocation — credential brute-forcer; verify cred source first"),
    (r"\bpatator\b",
     "patator invocation — credential brute-forcer; verify cred source first"),
    (r"--userlist(\s|=)",
     "--userlist flag — wordlist sweep; needs a verified user source"),
    (r"--passlist(\s|=)",
     "--passlist flag — wordlist sweep; needs a verified password source"),
    (r"for\s+\w+\s+in\s+.*(PASSWORDS|USERS|CREDS)",
     "shell for-loop over PASSWORDS/USERS — credential-spray pattern"),
    (r"while\s+read\s+\w+.*<\s*\S*(password|user|cred)",
     "while-read loop over a credential list — brute-force pattern"),
]


def main() -> int:
    payload = read_payload()
    cmd = bash_command_text(payload)
    if not cmd:
        return 0
    for pat, reason in _PATTERNS:
        try:
            if re.search(pat, cmd, flags=re.IGNORECASE):
                print(f"matched {pat!r} — {reason}", file=sys.stderr)
                return 2
        except re.error:
            continue
    return 0


if __name__ == "__main__":
    sys.exit(main())
