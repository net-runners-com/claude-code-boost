#!/usr/bin/env bash
# tools/pipeline/tests/check_function_hooks.sh
#
# Smoke test for the pipeline function-hook layer. Runs three checks and
# exits non-zero on the first failure. Intended to be run manually or
# from the commit that wires this layer — not a per-run gate.
#
# 1. `pipeline env` emits both expected env vars.
# 2. `node --check` parses both hook files.
# 3. The scaffold spec parses as JSON and contains the expected
#    function-hook stages.

set -eu

here="$(cd "$(dirname "$0")" && pwd)"
# tools/pipeline/tests -> fixer root is 3 levels up
root="$(cd "$here/../../.." && pwd)"
pipeline="$root/tools/pipeline/bin/pipeline"
hooks_dir="$root/tools/pipeline/hooks"
scaffold="$root/engagements/_scaffold/.claude/pipelines/fixer.json"

pass() { printf '[ok]  %s\n' "$1"; }
fail() { printf '[FAIL] %s\n' "$1" >&2; exit 1; }

# --- 1. pipeline env ------------------------------------------------------
# Needs an engagement dir context. Use a tmp dir with the scaffold copied
# in + pipeline.active=fixer so the CLI resolves a spec.
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/.claude/pipelines"
cp "$scaffold" "$tmp/.claude/pipelines/fixer.json"
printf 'fixer\n' > "$tmp/.claude/pipeline.active"

env_out="$(cd "$tmp" && "$pipeline" env 2>/dev/null || true)"
case "$env_out" in
  *"PIPELINE_FUNCHOOKS"*"CLAUDE_CODE_ENABLE_FUNCTION_HOOKS"*)
    pass "pipeline env exports both env vars"
    ;;
  *)
    printf 'output was:\n%s\n' "$env_out" >&2
    fail "pipeline env missing one of PIPELINE_FUNCHOOKS / CLAUDE_CODE_ENABLE_FUNCTION_HOOKS"
    ;;
esac

# --- 2. node --check on hook files ----------------------------------------
if ! command -v node >/dev/null 2>&1; then
  printf '[skip] node not on PATH; skipping syntax check\n'
else
  for f in "$hooks_dir/register.mjs"; do
    if node --check "$f"; then
      pass "node --check $(basename "$f")"
    else
      fail "node --check failed: $f"
    fi
  done
  # hooks.json is JSON, not JS — parse it with python instead.
  python3 -c "import json,sys; json.load(open('$hooks_dir/hooks.json'))" \
    && pass "hooks.json parses as JSON" \
    || fail "hooks.json does not parse"
fi

# --- 3. scaffold spec: valid JSON + expected fh stages --------------------
python3 - "$scaffold" <<'PY'
import json, sys
spec = json.load(open(sys.argv[1]))
want = {
    "fh_pillar10_head_inject":            "prompt.compose",
    "fh_forbidden_endpoint_deny":         "tool.call",
    "fh_forbidden_endpoint_command_deny": "command.run",
    "fh_entropy_model_rewrite":           "agent.spawn",
    "fh_turn_abort_observe":              "turn.abort",
}
by_id = {s["id"]: s for s in spec.get("stages", [])}
missing = [i for i in want if i not in by_id]
if missing:
    print(f"[FAIL] scaffold missing fh stages: {missing}", file=sys.stderr)
    sys.exit(1)
mismatched = [(i, by_id[i]["on"]) for i, on in want.items()
              if by_id[i].get("on") != on]
if mismatched:
    print(f"[FAIL] scaffold stage 'on' mismatches: {mismatched}", file=sys.stderr)
    sys.exit(1)
print(f"[ok]  scaffold declares all 5 function-hook stages ({len(spec['stages'])} total)")
PY

printf '[ok]  all checks passed\n'
