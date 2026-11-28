# tools/pipeline — fixer-vendored claude-pipeline

Self-contained copy of `net-runners-com/claude-pipeline` so an engagement
check-out works without a second clone. Upstream `knowledge/claude-pipeline/`
(gitignored) is the reference tree we track; everything in this directory is
what fixer runs.

Upstream semantics are authoritative for the hook/CLI protocol — read
`knowledge/claude-pipeline/README.md` for the full event/gate/inject table.
What's fixer-specific is listed below.

## Layout

| path | role |
|------|------|
| `bin/pipeline` | CLI dispatcher (verbatim upstream copy) |
| `hooks/register.mjs`, `hooks/hooks.json` | function-hook plugin (not wired by default; needs `pipeline env` + Claude Code function-hook env to activate) |
| `verifiers/*.py` | fixer-owned stage scripts, invoked from `engagements/_scaffold/.claude/pipelines/fixer.json` |

## Fixer stage registry

`engagements/_scaffold/.claude/pipelines/fixer.json` is copied into each
engagement's `.claude/pipelines/` the first time `meta_orchestrator` runs
against it (controlled by `--no-pipeline-hooks`, default on). Each stage
maps to one Pillar — see `docs/pipeline-integration.md` for the table.

Stage scripts read:

- `stdin` — the Claude Code hook payload JSON.
- `.claude/.pipeline-state/current-step.json` — meta writes this before
  each coord spawn (`{step_id, milestone, action, verify_cmd,
  success_criteria, attempts, target_ip, engagement}`).
- Config files under `tools/config/*.json`
  (`forbidden-endpoints.json`, `null-hypothesis.json`, …).

Stage scripts write:

- exit 0 → pass.
- exit non-0 → block; stderr becomes the `on_fail` reason that reaches
  the coord.
- For `inject:true` stages, stdout is appended as additional context on
  the coord's next turn.

## Install into an engagement

Normally this is automatic. To do it by hand:

```bash
cd engagements/<name>
cp ../../engagements/_scaffold/.claude/pipelines/fixer.json .claude/pipelines/
PATH="$(git rev-parse --show-toplevel)/tools/pipeline/bin:$PATH" \
  pipeline use fixer
pipeline install --write
```

An operator who wants a different pipeline for one engagement can author
`<eng>/.claude/pipelines/<custom>.json` first — meta skips auto-install
when the directory already has a non-fixer spec.

## Function-hook layer (engine-level stages)

The fixer scaffold also declares engine-level stages that run inside
Claude Code's function-hook plugin rather than as classic shell hooks.
`register.mjs` observes `tool.call` / `turn.step` / `prompt.submit`
natively; upstream commit `370a452` (see `VERSION`) extends this with
`prompt.compose` / `command.run` / `agent.spawn` / `turn.abort` and
adds `op:deny` / `op:observe`.

### Bootstrap

`meta_orchestrator` does the wiring on startup (disable with
`--no-function-hooks`):

1. `~/.claude/local-plugins/pipeline` is symlinked to `tools/pipeline/`
   so Claude Code picks up `hooks/hooks.json` + `hooks/register.mjs`.
2. `~/.claude/enabledPlugins` gains `pipeline@<commit>` (SHA from
   `tools/pipeline/VERSION`). Every other entry is preserved.
3. Before each coord spawn, `orchestrator.py` runs `pipeline env` in the
   engagement dir and merges its two exported env vars into the Popen
   env. This MUST happen before launch — the function-hook config is
   fixed at engine boot.

Each coord spawn logs one `[fh.env] exported PIPELINE_FUNCHOOKS=<n>
bytes` line.

### Scaffold stages (in `engagements/_scaffold/.claude/pipelines/fixer.json`)

| id | on | op | purpose |
|----|----|----|---------|
| `fh_pillar10_head_inject` | `prompt.compose` | `inject` (position: head) | Pillar 10 — primacy for the HARD CONSTITUTIONAL RULE block, independent of classic prompt stage timing. |
| `fh_forbidden_endpoint_deny` | `tool.call` | `deny` | Pillar 10 — engine-level deny for forbidden endpoints. Stronger than the classic `tool.pre` gate: the model never observes the denial text and cannot pattern-match "retry with a variant". |
| `fh_forbidden_endpoint_command_deny` | `command.run` | `deny` | Pillar 10 — second-tier deny at raw command execution; catches cases where the tool-arg rewrite was bypassed (`xargs`, nested shell, `eval`). |
| `fh_entropy_model_rewrite` | `agent.spawn` | `rewrite` on `model` | Pillar 08 — safety net for entropy_routing. Rewrites stale default models on sub-agent spawn. |
| `fh_turn_abort_observe` | `turn.abort` | `observe` | Pillar 11 — stderr log line the failure classifier can grep (`[pipeline.turn.abort]`). Observe-only; never blocks. |

### Brittleness

- The pipeline CLI's `FUNCHOOK_EVENTS` set (`bin/pipeline`) and
  `register.mjs` must both know about an event for a stage to actually
  run. Stages the CLI does not recognize are silently dropped from
  `pipeline env` output. Keep `VERSION` and both files in sync on each
  upstream refresh.
- The scaffold's `fh_forbidden_endpoint_*` regex is a copy of a subset
  of `tools/config/forbidden-endpoints.json`. Classic stage
  (`forbidden_endpoint`) still reads the full file, but function-hook
  stages cannot (fs is unavailable from inside `register.mjs`). Keep
  the regex in lockstep when the deny-list grows.
- The `~/.claude/local-plugins/pipeline` symlink is user-scoped. If the
  path already exists and resolves to something other than the
  vendored tree, meta logs a warning and leaves it alone — never
  overwrites user state.
