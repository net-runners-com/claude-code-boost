# Claude Code 2.1.289 イベント全集（関数フック + 内部 tengu_）

engine 実体 `~/.local/share/claude/versions/2.1.289`（219MB Mach-O）から文字列抽出。
**3層**ある。plugin が触れるのは層1・層2のみ。層3(tengu_)は内部テレメトリで購読不可。

| 層 | plugin から | 用途 |
|--|--|--|
| 1. classic hooks (9) | ○ settings.json | 粗い lifecycle ゲート |
| 2. 関数フック `on()` bus | ○ register.mjs/.ts | 細かい傍受（書換/deny/注入） |
| 3. 内部 `tengu_*` (~2782) | ✕ | 挙動ログ/テレメトリ/フラグ |

凡例: [実測]=このセッションで確認 / [確認]=ロード済みモジュールが実使用 / [推測]=名前からの推定・未検証

---

## 層1: classic hooks（settings.json `hooks`。完全な9個）

| event | 発火 | 典型用途 |
|--|--|--|
| `SessionStart` | 起動/resume/clear/compact | 文脈ロード・注入 |
| `UserPromptSubmit` | プロンプト確定時 | 最新情報の強制 fetch→注入 |
| `PreToolUse` | ツール呼出前 | ゲート（allow/deny/ask）・入力書換 |
| `PostToolUse` | ツール呼出後 | lint/テスト強制・結果観測 |
| `Stop` | 応答終了時 | **verify→done ゲート**（block で差し戻し） |
| `SubagentStop` | サブエージェント終了 | サブの検証 |
| `SessionEnd` | セッション終了 | 後始末（transcript strip 等） |
| `PreCompact` | compact 直前 | 圧縮前の保全 |
| `Notification` | 通知発生 | 外部通知連携 |

出力契約: stdout の JSON `hookSpecificOutput.additionalContext`(注入) / `{"decision":"block","reason":}`(Stop/PreToolUse ブロック) / `permissionDecision`(allow|deny|ask)。exit2+stderr でブロックも可。
注意[実測]: 複数フックの permissionDecision は最厳優先、updatedInput は後勝ち。timeout は fail-open。

---

## 層2: 関数フック `on()` bus（register(on) で登録）

`$`=ランタイム(`$.ui.log`/`$.env.get` 等)、`e`=イベントペイロード、`next`=チェーン継続。
classic より手前・細かい点に入れ、streaming の途中で書換できる。

### prompt.* — プロンプト組立パイプライン（段階順）
| event | 用途 |
|--|--|
| `prompt.attachment` | 添付（画像/ファイル）取込時 [確認:prompt-trim] |
| `prompt.read` | 入力読取 [推測] |
| `prompt.context` | 文脈ブロック構築 [推測] |
| `prompt.compose` | 本文組立（間引き/ダンプ） [確認:prompt-trim/section-dump] |
| `prompt.section` | セクション単位 [推測] |
| `prompt.fill` | テンプレ充填 [推測] |
| `prompt.edit` | 編集 [推測] |
| `prompt.suggest` | 補完候補 [推測] |
| `prompt.submit` | 確定（注入の最終点）[確認:inject] |

→ classic `UserPromptSubmit` はこの `prompt.submit` 相当の1点だけ。組立途中に入れるのが層2。

### tool.* — ツール lifecycle
| event | 用途 |
|--|--|
| `tool.register` / `tool.describe` / `tool.list` | ツール登録・記述・列挙API |
| `tool.call` | 呼出（引数書換） [確認:rewrite/whitelist-picker] |
| `tool.check` | 実行可否ゲート [推測] |
| `tool.execution` | 実行 [推測] |
| `tool.output` | 出力（結果書換） [推測] |

### turn.* — ターン lifecycle
`turn.start` → `turn.step`（出力チャンク毎・書換）[確認:rewrite] → `turn.complete` / `turn.abort`

### session.* — セッション層
| event | 用途 |
|--|--|
| `session.start` | セッション開始 [確認:whitelist-picker] |
| `session.append` | transcript 追記点。**observe のみ・rewrite/deny 不可** [実測] |
| `session.attach` / `session.detach` | アタッチ/デタッチ |
| `session.compact` | 圧縮 |
| `session.authorize` | 認可 |
| `session.send` / `session.receive` | 送受信 |
| `session.surface` / `session.surfaces` | サーフェス（UI面） |
| `session.refresh` / `session.updated` | 更新 |
| `session.measure` / `session.mint` / `session.error` | 計測/発行/エラー |
（`session.id/cwd/root/repo/model/version/usage/turns/messages` 等は**フィールド名でイベントではない**）

### command.* — slash コマンド
`command.register` / `command.describe` / `command.list` / `command.run`（実行点ゲート）[確認:whitelist-picker]

### agent.* — サブエージェント
`agent.spawn` `agent.message` `agent.thinking` `agent.offer` `agent.register` `agent.list` `agent.source`

### model.* — モデル呼び出し
`model.classify`（分類器） `model.complete`（生成） `model.fork`（分岐）

### message.*
`message.received` `message.content` `message.type`

### hook.* — フック自身の寿命
`hook.init` → `hook.before` → `hook.after` → `hook.destroy`

### ui.* — ペイン/描画（mod が UI を出す用）
`ui.ask` `ui.toast` `ui.notice` `ui.status` `ui.log` `ui.open`/`ui.close` `ui.render`
`ui.invalidate` `ui.select`/`ui.selection` `ui.input` `ui.press` `ui.scroll` `ui.focus`
`ui.panes` `ui.blit` `ui.copy` `ui.message` `ui.fault` `ui.resolve`

**限界**: どれが実際に `on()` 登録可能かは文字列抽出だけでは**確定不可**。[確認]印が実使用で裏取れたもの。[推測]は名前からの推定。

---

## 層3: 内部 `tengu_*` イベント（~2782・購読不可）

Statsig/テレメトリに emit される fire-and-forget。plugin から拾えない。
大半は**フラグのコード名**（`tengu_amber_*` 等＝convolute_arcades/tender_quilt と同族の GrowthBook gate）と純テレメトリ。
*挿す*対象ではなく、*挙動を見る*（trace で追う）ための地図。

### カテゴリ別件数
| cluster | 件数 | 中身 |
|--|--|--|
| mcp | 144 | MCP サーバ/ツール連携 |
| tool | 138 | ツール実行・選択・結果 |
| agent | 57 | サブエージェント lifecycle |
| hook | 52 | **フック実行の内部ログ**（下記） |
| compact | 51 | 圧縮 |
| prompt | 49 | プロンプト処理 |
| refus(al) | 46 | **refusal/safeguard**（別doc: safeguard-refusal-fallback.md） |
| memory | 43 | メモリ注入/書込 |
| model | 38 | モデル呼出 |
| permission | 24 | 権限判定 |
| stop_hook | 10 | Stop フックの block/cap |

### フック実行の内部イベント（pipeline 設計に直結）
| event | 意味 |
|--|--|
| `tengu_stop_hook_block_count` | **Stop フックが `block` した回数**。payload に `hit_cap`/`hit_max_turns`。[実測: コード確認] |
| `tengu_stop_hook_added` / `_removed` / `_error` | Stop フック登録/解除/エラー |
| `tengu_pre_stop_hooks_cancelled` | Stop 前フックのキャンセル |
| `tengu_agent_stop_hook_blocking` / `_success` / `_error` / `_max_turns` | サブエージェント Stop フック結果 |
| `tengu_pre_tool_hook_error` / `_deferred` / `tengu_pre_tool_hooks_cancelled` | PreToolUse 結果 |
| `tengu_post_tool_hook_error` / `tengu_post_tool_hooks_cancelled` / `tengu_post_tool_failure_hook_error` | PostToolUse 結果 |
| `tengu_hook_prompt_timeout` / `_too_long_retry` / `_transcript_truncated` | **UserPromptSubmit 注入が遅い/大きいと timeout/retry/truncate**。pipeline の fetch-inject を絞る根拠 |
| `tengu_account_memory_hook_rewrite_denied` | メモリ系フックの rewrite 拒否（session.append observe-only と一致）[実測] |
| `tengu_tool_use_granted_by_permission_hook` | 権限フック経由の許可 |
| `tengu_plugin_hooks_modules` / `tengu_hook_plugin_injected` / `tengu_hook_plugin_metrics` | 関数フックモジュールのロード/注入/計測 |
| `tengu_run_hook` / `tengu_hooks_command` | 汎用フック実行 |
| `tengu_sdk_hook_callback_timeout` | SDK フックの callback timeout |
| `tengu_hook_output_persisted` | フック出力の永続化 |

### Stop block の内部ロジック（コード抜粋 [実測]）
```js
He = yield* Aa(...)   // Stop フック群を実行
if (_r > 0 && He.blockingErrors.length === 0)
  emit("tengu_stop_hook_block_count",
       {count:_r, is_subagent, hit_max_turns:false, hit_cap:false, goal_active});
if (He.preventContinuation) return {reason:"stop_hook_prevented"};
```
- `_r` = block 回数。`hit_cap`/`hit_max_turns` フラグ存在 ＝ **block 回数とターンに上限がある**。
- 上限到達で `preventContinuation` → それ以上の差し戻しを無視して停止を許す。
- **pipeline 含意**: verify-gate の差し戻しループは engine の cap で必ず打ち切られる（無限ループ無し）。裏返すと **cap 回以内に verify が通らないと未検証で done する**。
- 未確定: `hit_cap` を立てる上限値 N（別箇所の定数比較）。

---

## 付録: `tengu_*` 全件（prefix 別）
（下に自動生成で全2782件を列挙）

総数: **2782** 件 / クラスタ **626** 種

### tengu_bg_* (110)
`tengu_bg_adopt`, `tengu_bg_adopt_sock_unlinked`, `tengu_bg_adopt_token_lost_respawn`, `tengu_bg_adopt_unverified`, `tengu_bg_adopt_upgrade_respawn`, `tengu_bg_agent_action`, `tengu_bg_agent_dispatch`, `tengu_bg_agent_notification`, `tengu_bg_agent_terminal`, `tengu_bg_attach`, `tengu_bg_attach_first_frame`, `tengu_bg_attach_kick`, `tengu_bg_attach_legacy_autorespawn`, `tengu_bg_attach_outcome`, `tengu_bg_attach_stall_gave_up`, `tengu_bg_attach_stall_ms`, `tengu_bg_attach_stall_respawn`, `tengu_bg_attach_upgrade`, `tengu_bg_attach_wake_after_reap`, `tengu_bg_binary_takeover`, `tengu_bg_bridge_flush_truncated`, `tengu_bg_claim_env_dropped`, `tengu_bg_classifier_config`, `tengu_bg_classify`, `tengu_bg_daemon_bg_disabled_skip`, `tengu_bg_daemon_bg_disabled_skipt`, `tengu_bg_daemon_binary_takeover`, `tengu_bg_daemon_cold_start_ask`, `tengu_bg_daemon_cold_start_ask_answer`, `tengu_bg_daemon_install`, `tengu_bg_daemon_macos_aqua_wrap`, `tengu_bg_daemon_service_poll_fallthrough`, `tengu_bg_daemon_service_stale_exec`, `tengu_bg_daemon_spawn_execpath_fallback`, `tengu_bg_daemon_spawn_failed`, `tengu_bg_daemon_spawn_launcher_fallback`, `tengu_bg_daemon_spawn_reinstall_wait`, `tengu_bg_daemon_spawn_versions_fallback`, `tengu_bg_daemon_wmi_fallback`, `tengu_bg_daemon_zombie_false_positive`, `tengu_bg_daemon_zombie_restart`, `tengu_bg_dispatch`, `tengu_bg_dispatch_fallback`, `tengu_bg_dispatch_low_mem`, `tengu_bg_dispatch_rejected`, `tengu_bg_dispatch_rescued`, `tengu_bg_dispatch_sigkill_escalate`, `tengu_bg_dispatch_stale_drop`, `tengu_bg_dispatch_watcher_failed`, `tengu_bg_exec_no_lastline`, `tengu_bg_handoff_settle`, `tengu_bg_imark_malformed`, `tengu_bg_killjob_ctrl_fallback`, `tengu_bg_launcher_fork_and_exit`, `tengu_bg_launcher_replacement_raw`, `tengu_bg_launcher_worker_refused`, `tengu_bg_leftarrow_inprocess`, `tengu_bg_low_mem_mb`, `tengu_bg_orphan_reap`, `tengu_bg_phase_illegal`, `tengu_bg_prewarm_burst`, `tengu_bg_prewarm_burst_concurrency`, `tengu_bg_prewarm_burst_delay_ms`, `tengu_bg_prewarm_per_sweep`, `tengu_bg_proto_mismatch`, `tengu_bg_pty_auth_mismatch`, `tengu_bg_pty_unavailable`, `tengu_bg_ptyhost_crash`, `tengu_bg_ptyhost_zombie`, `tengu_bg_reply_outcome`, `tengu_bg_respawn`, `tengu_bg_respawn_downgrade_refused`, `tengu_bg_respawn_exhausted`, `tengu_bg_respawn_no_transcript`, `tengu_bg_respawn_probe_rescue`, `tengu_bg_respawn_resume_conflict`, `tengu_bg_respawn_resume_conflictm`, `tengu_bg_respawn_stale`, `tengu_bg_respawn_suppressed`, `tengu_bg_respawn_unconfirmed_bail`, `tengu_bg_result_seen`, `tengu_bg_retire_pinned_low_mem`, `tengu_bg_retired`, `tengu_bg_revival_guard`, `tengu_bg_roster_orphan_adopted`, `tengu_bg_roster_orphan_pruned`, `tengu_bg_roster_parse_failed`, `tengu_bg_rv_auth_mismatch`, `tengu_bg_rv_connect_exhausted`, `tengu_bg_rv_reply_rejected`, `tengu_bg_sendclaim_failed`, `tengu_bg_session_id_taken`, `tengu_bg_settle`, `tengu_bg_skew_nudge`, `tengu_bg_spare_claim`, `tengu_bg_spare_claim_fail`, `tengu_bg_spare_enable`, `tengu_bg_spare_spawn`, `tengu_bg_spawn_binary_gone`, `tengu_bg_spawn_cwd_gone`, `tengu_bg_state_read_recovered`, `tengu_bg_state_read_transient`, `tengu_bg_stdin_unreadable`, `tengu_bg_worker_ctty`, `tengu_bg_worker_cttym`, `tengu_bg_worker_exit`, `tengu_bg_worker_exit2`, `tengu_bg_worker_spawn`, `tengu_bg_worker_stalled`, `tengu_bg_worker_vanished`

### tengu_mcp_* (108)
`tengu_mcp_add`, `tengu_mcp_arg_trailing_invoke_suffix`, `tengu_mcp_auth_config_authenticate`, `tengu_mcp_auth_config_clear`, `tengu_mcp_auto_background`, `tengu_mcp_channel_enable`, `tengu_mcp_channel_flags`, `tengu_mcp_channel_gate`, `tengu_mcp_channel_message`, `tengu_mcp_claudeai_eligibility_gate`, `tengu_mcp_claudeai_proxy_401`, `tengu_mcp_command_inline`, `tengu_mcp_connect_retry_attempt`, `tengu_mcp_connect_timeout_retry`, `tengu_mcp_degraded`, `tengu_mcp_delete`, `tengu_mcp_description_contains_toolcall_xml`, `tengu_mcp_dialog_choice`, `tengu_mcp_directory_bff`, `tengu_mcp_directory_visibility`, `tengu_mcp_discover_projection_prior`, `tengu_mcp_discovery_cache_enable`, `tengu_mcp_discovery_source`, `tengu_mcp_drop_invalid_tool_schemas`, `tengu_mcp_dropped_tools_pool_change`, `tengu_mcp_elicitation_response`, `tengu_mcp_elicitation_result_hook`, `tengu_mcp_elicitation_shown`, `tengu_mcp_first_party_auto_auth`, `tengu_mcp_first_party_scope_expanded`, `tengu_mcp_get`, `tengu_mcp_headers`, `tengu_mcp_ide_server_connection_failed`, `tengu_mcp_ide_server_connection_succeeded`, `tengu_mcp_input_missing_required`, `tengu_mcp_instructions_pool_change`, `tengu_mcp_issuer_strict_echo`, `tengu_mcp_large_result_handled`, `tengu_mcp_legacy_sse_fallback`, `tengu_mcp_legacy_url_elicitation`, `tengu_mcp_legacy_url_elicitation_server_denylist`, `tengu_mcp_legacy_url_elicitation_server_denylist4`, `tengu_mcp_list`, `tengu_mcp_list_changed`, `tengu_mcp_list_paginated`, `tengu_mcp_listen_reopen`, `tengu_mcp_listen_reopen_park`, `tengu_mcp_listen_reopen_park_tuning`, `tengu_mcp_listen_server_denylist`, `tengu_mcp_listing_prior_rejected`, `tengu_mcp_local_oauth_blocked_hosts`, `tengu_mcp_login`, `tengu_mcp_logout`, `tengu_mcp_memory_answer_cap`, `tengu_mcp_memory_cgroup`, `tengu_mcp_multidialog_choice`, `tengu_mcp_negotiation_server_denylist`, `tengu_mcp_normalize_root_combinators`, `tengu_mcp_oauth_browser_open`, `tengu_mcp_oauth_browser_open6`, `tengu_mcp_oauth_flow_error`, `tengu_mcp_oauth_flow_failure`, `tengu_mcp_oauth_flow_start`, `tengu_mcp_oauth_flow_success`, `tengu_mcp_oauth_issuer_echo_mismatch`, `tengu_mcp_oauth_refresh_failure`, `tengu_mcp_oauth_refresh_success`, `tengu_mcp_oauth_token_persist_failed`, `tengu_mcp_pending_call`, `tengu_mcp_pending_tool_wait`, `tengu_mcp_protocol_negotiation_ccr`, `tengu_mcp_protocol_negotiation_claudeai`, `tengu_mcp_protocol_negotiation_http`, `tengu_mcp_protocol_negotiation_stdio`, `tengu_mcp_proxy_needs_approval_retry`, `tengu_mcp_reconcile`, `tengu_mcp_registry_fetch`, `tengu_mcp_reset_mcpjson_choices`, `tengu_mcp_resource_templates_fetched`, `tengu_mcp_sdk_generation`, `tengu_mcp_server_config_invalid`, `tengu_mcp_server_connection_failed`, `tengu_mcp_server_connection_succeeded`, `tengu_mcp_server_needs_auth`, `tengu_mcp_server_policy_bypass_exempt`, `tengu_mcp_servers`, `tengu_mcp_session_expired`, `tengu_mcp_singleton_unwrap`, `tengu_mcp_skills`, `tengu_mcp_skills_funnel`, `tengu_mcp_start`, `tengu_mcp_startup_policy_seed`, `tengu_mcp_stateless_skip_init`, `tengu_mcp_step_up_auth_dialog`, `tengu_mcp_strip_trailing_xml_tags`, `tengu_mcp_structured_content_omitted`, `tengu_mcp_subagent_prompt`, `tengu_mcp_task_backgrounded`, `tengu_mcp_task_worker_wake`, `tengu_mcp_tasks`, `tengu_mcp_tool_auto_backgrounded`, `tengu_mcp_tool_call_auth_error`, `tengu_mcp_tool_result_ended_turn`, `tengu_mcp_tools_commands_loaded`, `tengu_mcp_tools_listed`, `tengu_mcp_tools_refreshed_mid_turn`, `tengu_mcp_tripwire`, `tengu_mcp_url_elicitation`

### tengu_bridge_* (83)
`tengu_bridge_apply_server_session_config`, `tengu_bridge_attestation_enforce`, `tengu_bridge_attestation_enforce_config`, `tengu_bridge_auth_revive`, `tengu_bridge_auto_title_skipped`, `tengu_bridge_child_auto_mode`, `tengu_bridge_child_auto_over_settings`, `tengu_bridge_child_file_upload`, `tengu_bridge_child_machine_settings`, `tengu_bridge_child_tool_diff`, `tengu_bridge_command`, `tengu_bridge_compacted_while_disabled_remint`, `tengu_bridge_env_reregister`, `tengu_bridge_fatal_error`, `tengu_bridge_heartbeat_error`, `tengu_bridge_heartbeat_error0`, `tengu_bridge_heartbeat_mode_entered`, `tengu_bridge_heartbeat_mode_exited`, `tengu_bridge_host_declined_end`, `tengu_bridge_host_profile`, `tengu_bridge_host_profile_collect`, `tengu_bridge_inbox_pointer_boundary`, `tengu_bridge_ingress_demoted`, `tengu_bridge_initialize_commands`, `tengu_bridge_message_received`, `tengu_bridge_min_version`, `tengu_bridge_outcome_branch_dropped`, `tengu_bridge_owner_changed`, `tengu_bridge_owner_pinned_end`, `tengu_bridge_partial_messages`, `tengu_bridge_placeholder_sweep`, `tengu_bridge_placeholder_used_session`, `tengu_bridge_policy_teardown`, `tengu_bridge_poll_give_up`, `tengu_bridge_poll_interval_config`, `tengu_bridge_project_thread_requeue`, `tengu_bridge_projects_mount_wait`, `tengu_bridge_rc_child_artifact`, `tengu_bridge_rc_child_auto_compact`, `tengu_bridge_rc_child_idle_exit_ms`, `tengu_bridge_rc_child_restart_resume`, `tengu_bridge_rc_projects_hint`, `tengu_bridge_read_file_served`, `tengu_bridge_reconnected`, `tengu_bridge_recovery_patience`, `tengu_bridge_registration_failed`, `tengu_bridge_repl_attach_conflict`, `tengu_bridge_repl_auth_revive`, `tengu_bridge_repl_auto_disabled`, `tengu_bridge_repl_connect_timeout`, `tengu_bridge_repl_env_expired_fresh_session`, `tengu_bridge_repl_evaluated`, `tengu_bridge_repl_events_carried_over`, `tengu_bridge_repl_skipped`, `tengu_bridge_repl_started`, `tengu_bridge_repl_teardown`, `tengu_bridge_repl_v2_config`, `tengu_bridge_repl_v2_cse_shim_enabled`, `tengu_bridge_repl_ws_closed`, `tengu_bridge_repl_ws_connected`, `tengu_bridge_requires_action_details`, `tengu_bridge_restored_pointer_takeover`, `tengu_bridge_resume_respects_local_owner`, `tengu_bridge_revision_guess_used`, `tengu_bridge_selfheal_heartbeats`, `tengu_bridge_server_config_applied`, `tengu_bridge_server_config_rejected`, `tengu_bridge_session_done`, `tengu_bridge_session_started`, `tengu_bridge_shutdown`, `tengu_bridge_signed_out_neutral`, `tengu_bridge_spawn_mode_chosen`, `tengu_bridge_spawn_mode_toggled`, `tengu_bridge_started`, `tengu_bridge_subagent_frames`, `tengu_bridge_subagent_text`, `tengu_bridge_token_absence_classified`, `tengu_bridge_token_refreshed`, `tengu_bridge_tool_host_advert`, `tengu_bridge_transcript_deferral`, `tengu_bridge_unarchive_on_resume`, `tengu_bridge_work_mode_unsupported`, `tengu_bridge_work_secret_failed`

### tengu_remote_* (76)
`tengu_remote_active_goal_adopted`, `tengu_remote_agent_permission_fallback`, `tengu_remote_agent_permission_forwarded`, `tengu_remote_attach_record_lookup`, `tengu_remote_attach_session`, `tengu_remote_attach_session_rejected`, `tengu_remote_auto_mode_include_destructive_mcp`, `tengu_remote_autocompact_state_adopted`, `tengu_remote_backend`, `tengu_remote_background_tasks_adopted`, `tengu_remote_background_tasks_dropped`, `tengu_remote_background_tasks_listed_at_reconnect`, `tengu_remote_bootstrap_cycle_hidden`, `tengu_remote_create_permission_mode_push`, `tengu_remote_create_session`, `tengu_remote_create_session_error`, `tengu_remote_create_session_success`, `tengu_remote_create_tool_serving_gate`, `tengu_remote_headless_client_agent_request`, `tengu_remote_headless_client_bootstrap_stalled`, `tengu_remote_headless_client_cancel_found_delivered`, `tengu_remote_headless_client_ended`, `tengu_remote_headless_client_host_dialog`, `tengu_remote_headless_client_host_request`, `tengu_remote_headless_client_interrupt_receipt`, `tengu_remote_headless_client_mode_not_applied`, `tengu_remote_headless_client_open_discarded`, `tengu_remote_headless_client_opening_request`, `tengu_remote_headless_client_queue_dropped`, `tengu_remote_headless_client_queue_overflow`, `tengu_remote_headless_client_seed_cut_short`, `tengu_remote_headless_client_send`, `tengu_remote_headless_client_started`, `tengu_remote_headless_client_stream`, `tengu_remote_headless_client_watchdog_fired`, `tengu_remote_headless_client_worker_initialize`, `tengu_remote_headless_client_worker_ready`, `tengu_remote_headless_client_worker_up`, `tengu_remote_headless_laptop_linked`, `tengu_remote_headless_print_ended`, `tengu_remote_model_gate_hint`, `tengu_remote_model_picker`, `tengu_remote_notification_routed`, `tengu_remote_notification_routed8`, `tengu_remote_passthrough_published`, `tengu_remote_permission_mode_adopted`, `tengu_remote_permission_mode_adopted7`, `tengu_remote_plumbing_call`, `tengu_remote_rate_limits_adopted`, `tengu_remote_rate_limits_dropped`, `tengu_remote_reply_channel_frame`, `tengu_remote_reply_channel_init`, `tengu_remote_send_headless`, `tengu_remote_send_headless_error`, `tengu_remote_send_headless_success`, `tengu_remote_send_refusal_not_reported`, `tengu_remote_settings_401_force_refresh_retry`, `tengu_remote_settings_fetch`, `tengu_remote_setup_result`, `tengu_remote_setup_started`, `tengu_remote_subagent_frame_nested`, `tengu_remote_tool_allow_after_stop`, `tengu_remote_tool_classifier`, `tengu_remote_tool_forward`, `tengu_remote_tool_hold_released_late`, `tengu_remote_tool_restart_adoption`, `tengu_remote_tool_restart_adoption_dropped`, `tengu_remote_tool_restart_adoption_unroutable`, `tengu_remote_tool_result_rendered`, `tengu_remote_tool_serve`, `tengu_remote_tool_serve_hook_held`, `tengu_remote_tool_served_preview`, `tengu_remote_tool_serving`, `tengu_remote_tool_targets`, `tengu_remote_tools_announce`, `tengu_remote_trigger`

### tengu_oauth_* (66)
`tengu_oauth_401_recovered_from_disk`, `tengu_oauth_401_recovered_from_keychain`, `tengu_oauth_401_recovered_from_rotation`, `tengu_oauth_401_sdk_callback_refreshed`, `tengu_oauth_401_sidequery_recovered`, `tengu_oauth_401_zombie_exit`, `tengu_oauth_api_key`, `tengu_oauth_auth_code_received`, `tengu_oauth_automatic_redirect`, `tengu_oauth_automatic_redirect_error`, `tengu_oauth_aws_refresh_launched`, `tengu_oauth_bedrock_wizard_launched`, `tengu_oauth_claudeai_forced`, `tengu_oauth_claudeai_selected`, `tengu_oauth_console_api_key_selected`, `tengu_oauth_console_forced`, `tengu_oauth_console_selected`, `tengu_oauth_console_token_selected`, `tengu_oauth_error`, `tengu_oauth_flow_joined`, `tengu_oauth_flow_start`, `tengu_oauth_gateway_done`, `tengu_oauth_gateway_forced`, `tengu_oauth_manual_entry`, `tengu_oauth_persist_failure_shown`, `tengu_oauth_platform_docs_opened`, `tengu_oauth_platform_selected`, `tengu_oauth_profile_fetch_success`, `tengu_oauth_refresh_compromised_cas_adopted_sibling`, `tengu_oauth_refresh_compromised_cas_saved`, `tengu_oauth_refresh_invalid_scope_fallback`, `tengu_oauth_refresh_legacy_lock_contended`, `tengu_oauth_refresh_save_adopted_newer_write`, `tengu_oauth_refresh_token_account_on_hold`, `tengu_oauth_refresh_token_cleared_on_disk`, `tengu_oauth_refresh_token_marked_dead_invalid_grant`, `tengu_oauth_roles_stored`, `tengu_oauth_storage_warning`, `tengu_oauth_success`, `tengu_oauth_token_exchange_error`, `tengu_oauth_token_exchange_success`, `tengu_oauth_token_refresh_completed`, `tengu_oauth_token_refresh_failure`, `tengu_oauth_token_refresh_lock_acquired`, `tengu_oauth_token_refresh_lock_acquiring`, `tengu_oauth_token_refresh_lock_compromised_in_catch`, `tengu_oauth_token_refresh_lock_compromised_post_post`, `tengu_oauth_token_refresh_lock_compromised_pre_post`, `tengu_oauth_token_refresh_lock_dead_holder_takeover`, `tengu_oauth_token_refresh_lock_error`, `tengu_oauth_token_refresh_lock_release_error`, `tengu_oauth_token_refresh_lock_released`, `tengu_oauth_token_refresh_lock_releasing`, `tengu_oauth_token_refresh_lock_retry`, `tengu_oauth_token_refresh_lock_retry_limit_reached`, `tengu_oauth_token_refresh_locked_read_failed`, `tengu_oauth_token_refresh_race_recovered`, `tengu_oauth_token_refresh_race_resolved`, `tengu_oauth_token_refresh_starting`, `tengu_oauth_token_refresh_success`, `tengu_oauth_tokens_inference_only`, `tengu_oauth_tokens_not_claude_ai`, `tengu_oauth_tokens_save_exception`, `tengu_oauth_tokens_save_failed`, `tengu_oauth_tokens_saved`, `tengu_oauth_vertex_wizard_launched`

### tengu_auto_* (62)
`tengu_auto_compact_circuit_breaker`, `tengu_auto_compact_prefix_overflow`, `tengu_auto_compact_rapid_refill_breaker`, `tengu_auto_compact_routed_reactive`, `tengu_auto_compact_setting_changed`, `tengu_auto_compact_succeeded`, `tengu_auto_connect_ide_changed`, `tengu_auto_default_notice_shown`, `tengu_auto_default_nudge_resolved`, `tengu_auto_default_nudge_shown`, `tengu_auto_dream_completed`, `tengu_auto_dream_failed`, `tengu_auto_dream_fired`, `tengu_auto_dream_skipped`, `tengu_auto_dream_toggled`, `tengu_auto_install_ide_extension_changed`, `tengu_auto_mem_tool_denied`, `tengu_auto_memory_session_toggled`, `tengu_auto_memory_toggled`, `tengu_auto_mode_availability_changed`, `tengu_auto_mode_beta_latch`, `tengu_auto_mode_classifier_overflow_compact`, `tengu_auto_mode_computer_use_rule_allow`, `tengu_auto_mode_config`, `tengu_auto_mode_context_incomplete`, `tengu_auto_mode_context_over_ceiling`, `tengu_auto_mode_context_static_over_budget`, `tengu_auto_mode_context_withheld`, `tengu_auto_mode_decided_as_requested_mode`, `tengu_auto_mode_decision`, `tengu_auto_mode_denial_dialog_auto_denied`, `tengu_auto_mode_denial_limit_exceeded`, `tengu_auto_mode_entry_warning_shown`, `tengu_auto_mode_env_onboarding_accept`, `tengu_auto_mode_env_onboarding_dismiss`, `tengu_auto_mode_env_onboarding_later`, `tengu_auto_mode_env_onboarding_shown`, `tengu_auto_mode_fallback_to_ask`, `tengu_auto_mode_git_state_probe`, `tengu_auto_mode_hook_allow_funneled`, `tengu_auto_mode_malformed_tool_input`, `tengu_auto_mode_outcome`, `tengu_auto_mode_outer_retry`, `tengu_auto_mode_repo_visibility_lookup_failed`, `tengu_auto_mode_server_context_stale`, `tengu_auto_mode_server_context_stale5`, `tengu_auto_mode_server_fallback_notice`, `tengu_auto_mode_server_fallback_notice_closed`, `tengu_auto_mode_setup_wizard_answers`, `tengu_auto_mode_setup_wizard_resolved`, `tengu_auto_mode_setup_wizard_shown`, `tengu_auto_mode_sibling_context_error`, `tengu_auto_mode_state`, `tengu_auto_mode_subsequent_approval`, `tengu_auto_mode_unavailable_stop`, `tengu_auto_mode_worktree_fast_path`, `tengu_auto_updater_fail`, `tengu_auto_updater_forced_downgrade`, `tengu_auto_updater_lock_contention`, `tengu_auto_updater_npm_failure`, `tengu_auto_updater_success`, `tengu_auto_updater_windows_npm_in_wsl`

### tengu_plugin_* (56)
`tengu_plugin_`, `tengu_plugin_autoupdate_pass`, `tengu_plugin_binary_assets`, `tengu_plugin_command_failed`, `tengu_plugin_command_source_refresh`, `tengu_plugin_configure_command`, `tengu_plugin_delisted_enforcement`, `tengu_plugin_details_command`, `tengu_plugin_directory_blocked`, `tengu_plugin_directory_catalog_load`, `tengu_plugin_directory_search`, `tengu_plugin_directory_toggled`, `tengu_plugin_disable_command`, `tengu_plugin_disabled_all_cli`, `tengu_plugin_disabled_cli`, `tengu_plugin_disabled_screen`, `tengu_plugin_discover_shown`, `tengu_plugin_disuse_review_action`, `tengu_plugin_enable_command`, `tengu_plugin_enabled_cli`, `tengu_plugin_enabled_for_session`, `tengu_plugin_enabled_screen`, `tengu_plugin_feedback_survey_config`, `tengu_plugin_feedback_survey_event`, `tengu_plugin_folder_shadowed`, `tengu_plugin_hint_detected`, `tengu_plugin_hint_response`, `tengu_plugin_hint_seen`, `tengu_plugin_hooks_modules`, `tengu_plugin_install_auto_activate`, `tengu_plugin_install_command`, `tengu_plugin_install_failed`, `tengu_plugin_installed`, `tengu_plugin_installed_cli`, `tengu_plugin_list_command`, `tengu_plugin_load_failed`, `tengu_plugin_load_refresh_window_recovered`, `tengu_plugin_marketplace_switched`, `tengu_plugin_menu_auto_reload`, `tengu_plugin_menu_close_reload`, `tengu_plugin_name_collision`, `tengu_plugin_official_mkt_git_fallback`, `tengu_plugin_prune_cli`, `tengu_plugin_prune_command`, `tengu_plugin_ratings_store_config`, `tengu_plugin_refresh_on_miss`, `tengu_plugin_remote_fetch`, `tengu_plugin_renamed`, `tengu_plugin_settings_premature_read`, `tengu_plugin_skills_dir_loaded`, `tengu_plugin_state_file_error`, `tengu_plugin_uninstall_command`, `tengu_plugin_uninstalled_cli`, `tengu_plugin_uninstalled_screen`, `tengu_plugin_update_command`, `tengu_plugin_updated_cli`

### tengu_device_* (43)
`tengu_device_bind_account`, `tengu_device_bind_attach`, `tengu_device_bind_failed`, `tengu_device_bind_prepared`, `tengu_device_bind_skipped`, `tengu_device_bind_title_latched`, `tengu_device_bridge_closed`, `tengu_device_bridge_connect_failed`, `tengu_device_bridge_connect_frame`, `tengu_device_bridge_connected`, `tengu_device_bridge_heartbeat_unsupported`, `tengu_device_bridge_pong_timeout`, `tengu_device_bridge_reannounce`, `tengu_device_bridge_reannounce_contended`, `tengu_device_bridge_reconnect_exhausted`, `tengu_device_bridge_rejected`, `tengu_device_bridge_skipped`, `tengu_device_bridge_start_failed`, `tengu_device_bridge_started`, `tengu_device_bridge_stopped`, `tengu_device_hook_forwarded`, `tengu_device_hook_served`, `tengu_device_hook_template_run`, `tengu_device_hook_template_upload`, `tengu_device_hooks_client_register`, `tengu_device_hooks_consent`, `tengu_device_hooks_consent_notice`, `tengu_device_hooks_headless_off`, `tengu_device_hooks_lapse_line`, `tengu_device_hooks_lease_expired`, `tengu_device_hooks_reach_pinned`, `tengu_device_hooks_register`, `tengu_device_hooks_source_pinned`, `tengu_device_mcp_consent_prompt`, `tengu_device_mcp_consent_prompt_shown`, `tengu_device_mcp_host_consent`, `tengu_device_mcp_reconsent_prompt`, `tengu_device_mcp_reconsent_prompt_shown`, `tengu_device_mcp_serving`, `tengu_device_reenroll`, `tengu_device_reenroll_prompt`, `tengu_device_reenroll_prompt_shown`, `tengu_device_tool_refused`

### tengu_ccr_* (41)
`tengu_ccr_bridge`, `tengu_ccr_bundle_built`, `tengu_ccr_bundle_max_bytes`, `tengu_ccr_bundle_seed_enabled`, `tengu_ccr_bundle_upload`, `tengu_ccr_classifier_keepalive_enabled`, `tengu_ccr_disk_watchdog`, `tengu_ccr_drop_unwatched_stream_events`, `tengu_ccr_event_hold_enabled`, `tengu_ccr_exclude_dynamic_restore_killswitch`, `tengu_ccr_handoff_metadata`, `tengu_ccr_hook_keepalive_enabled`, `tengu_ccr_idle_heartbeat`, `tengu_ccr_init_park_report`, `tengu_ccr_internal_events_dropped`, `tengu_ccr_keepalive_after_stop_enabled`, `tengu_ccr_mcp_set_servers_defer_connect`, `tengu_ccr_mcp_set_servers_defer_connect_relay`, `tengu_ccr_no_subscriber_flush_ms`, `tengu_ccr_no_subscriber_hold_ms`, `tengu_ccr_orphan_restore_wake`, `tengu_ccr_orphan_restore_wake_shells`, `tengu_ccr_plugin_refresh_in_idle_enabled`, `tengu_ccr_preserved_event_ids_clamped`, `tengu_ccr_reactivation_beat`, `tengu_ccr_reconnect_beat`, `tengu_ccr_replay_acks_at_request_dispatch`, `tengu_ccr_sdk_mcp_remote_manifests`, `tengu_ccr_session_link`, `tengu_ccr_skip_redundant_heartbeat`, `tengu_ccr_sse_keepalive_max_interval_s`, `tengu_ccr_stream_event_flush_ms`, `tengu_ccr_stream_first_flush_ms`, `tengu_ccr_stream_flush_on_first_delta`, `tengu_ccr_subagent_skip_on_delta`, `tengu_ccr_unsupported_default_mode_ignored`, `tengu_ccr_upload_hold_marker`, `tengu_ccr_upload_trim`, `tengu_ccr_v2_bridge_create_cli`, `tengu_ccr_v2_send_events_cli`, `tengu_ccr_v2_session_crud_cli`

### tengu_tool_* (39)
`tengu_tool_call_detached`, `tengu_tool_cgroup`, `tengu_tool_cgroup_exclude_classes`, `tengu_tool_cpu_by_phase`, `tengu_tool_detach`, `tengu_tool_empty_result`, `tengu_tool_host_refused`, `tengu_tool_input_coerced`, `tengu_tool_input_json_parse_fail`, `tengu_tool_memory_cgroup`, `tengu_tool_pear`, `tengu_tool_result_clearing_after_idle_planned`, `tengu_tool_result_clearing_after_idle_server_report`, `tengu_tool_result_pairing_repaired`, `tengu_tool_result_persisted`, `tengu_tool_result_persisted_message_budget`, `tengu_tool_schema_sizes`, `tengu_tool_search_mcp_wait`, `tengu_tool_search_mode_decision`, `tengu_tool_search_outcome`, `tengu_tool_search_unsupported_models`, `tengu_tool_use_can_use_tool_allowed`, `tengu_tool_use_can_use_tool_rejected`, `tengu_tool_use_cancelled`, `tengu_tool_use_denied_in_config`, `tengu_tool_use_diff_computed`, `tengu_tool_use_error`, `tengu_tool_use_granted_by_classifier`, `tengu_tool_use_granted_by_permission_hook`, `tengu_tool_use_granted_in_config`, `tengu_tool_use_granted_in_prompt_permanent`, `tengu_tool_use_granted_in_prompt_temporary`, `tengu_tool_use_interrupted`, `tengu_tool_use_isolation_latch_denied`, `tengu_tool_use_progress`, `tengu_tool_use_rejected_in_prompt`, `tengu_tool_use_show_permission_request`, `tengu_tool_use_success`, `tengu_tool_use_tool_result_mismatch_error`

### tengu_cobalt_* (37)
`tengu_cobalt_awning`, `tengu_cobalt_harbor`, `tengu_cobalt_harbor_notice`, `tengu_cobalt_plinth`, `tengu_cobalt_plinth_alder`, `tengu_cobalt_plinth_aspen`, `tengu_cobalt_plinth_bracken`, `tengu_cobalt_plinth_bryony`, `tengu_cobalt_plinth_burnet`, `tengu_cobalt_plinth_campion`, `tengu_cobalt_plinth_comfrey`, `tengu_cobalt_plinth_damson`, `tengu_cobalt_plinth_dataviz`, `tengu_cobalt_plinth_fennel`, `tengu_cobalt_plinth_fern`, `tengu_cobalt_plinth_larch`, `tengu_cobalt_plinth_linden`, `tengu_cobalt_plinth_lovage`, `tengu_cobalt_plinth_madder`, `tengu_cobalt_plinth_mallow`, `tengu_cobalt_plinth_medlar`, `tengu_cobalt_plinth_moss`, `tengu_cobalt_plinth_orpine`, `tengu_cobalt_plinth_samphire`, `tengu_cobalt_plinth_sedge`, `tengu_cobalt_plinth_sill`, `tengu_cobalt_plinth_sloe`, `tengu_cobalt_plinth_sorb`, `tengu_cobalt_plinth_sorrel`, `tengu_cobalt_plinth_tansy`, `tengu_cobalt_plinth_thrift`, `tengu_cobalt_plinth_willow`, `tengu_cobalt_plinth_woad`, `tengu_cobalt_plinth_yew`, `tengu_cobalt_ridge`, `tengu_cobalt_thicket`, `tengu_cobalt_wren`

### tengu_violin_* (37)
`tengu_violin_amati`, `tengu_violin_bassbar`, `tengu_violin_bridgepin`, `tengu_violin_chinrest`, `tengu_violin_corner`, `tengu_violin_eye`, `tengu_violin_ferrule`, `tengu_violin_ferrule4`, `tengu_violin_fhole`, `tengu_violin_finetuner`, `tengu_violin_fingerboard`, `tengu_violin_fret`, `tengu_violin_hair`, `tengu_violin_heel`, `tengu_violin_lining`, `tengu_violin_maple`, `tengu_violin_mute`, `tengu_violin_neck`, `tengu_violin_nut`, `tengu_violin_overstand`, `tengu_violin_peg`, `tengu_violin_plan_classifier`, `tengu_violin_purfling`, `tengu_violin_rib`, `tengu_violin_rosin`, `tengu_violin_saddle`, `tengu_violin_scroll`, `tengu_violin_speculative_classifier`, `tengu_violin_spruce`, `tengu_violin_strad`, `tengu_violin_table`, `tengu_violin_tailgut`, `tengu_violin_tailpiece`, `tengu_violin_varnish`, `tengu_violin_volute`, `tengu_violin_waist`, `tengu_violin_wood`

### tengu_team_* (26)
`tengu_team_artifact_tip_shown`, `tengu_team_mem_accessed`, `tengu_team_mem_basis_unusable`, `tengu_team_mem_conflict_notice_delivered`, `tengu_team_mem_conflict_recovered`, `tengu_team_mem_file_edit`, `tengu_team_mem_file_read`, `tengu_team_mem_file_write`, `tengu_team_mem_foreign_partition_recovered`, `tengu_team_mem_foreign_partition_suppressed`, `tengu_team_mem_held_released`, `tengu_team_mem_multistore_config_invalid`, `tengu_team_mem_multistore_sync`, `tengu_team_mem_prompt_index_near_cap`, `tengu_team_mem_push_delete_deferred`, `tengu_team_mem_push_manifest_gate`, `tengu_team_mem_push_suppressed`, `tengu_team_mem_rejoin`, `tengu_team_mem_store_set_rebuilt`, `tengu_team_mem_sync_started`, `tengu_team_memdir_disabled`, `tengu_team_onboarding_generated`, `tengu_team_onboarding_invoked`, `tengu_team_onboarding_share_created`, `tengu_team_onboarding_share_deleted`, `tengu_team_onboarding_share_updated`

### tengu_teleport_* (26)
`tengu_teleport_bundle_mode`, `tengu_teleport_bundle_read_rules`, `tengu_teleport_bundle_read_rulesg`, `tengu_teleport_bundle_started`, `tengu_teleport_cancelled`, `tengu_teleport_error_branch_checkout_failed`, `tengu_teleport_error_git_not_clean`, `tengu_teleport_error_repo_mismatch_sessions_api`, `tengu_teleport_error_repo_not_in_git_dir_sessions_api`, `tengu_teleport_error_session_not_found_404`, `tengu_teleport_errors_detected`, `tengu_teleport_errors_resolved`, `tengu_teleport_first_message_error`, `tengu_teleport_first_message_success`, `tengu_teleport_github_access_precheck`, `tengu_teleport_interactive_mode`, `tengu_teleport_menu`, `tengu_teleport_on_branch_default_guard`, `tengu_teleport_print`, `tengu_teleport_repo_host_unverified`, `tengu_teleport_resume_error`, `tengu_teleport_resume_session`, `tengu_teleport_send_to_cloud`, `tengu_teleport_source_decision`, `tengu_teleport_started`, `tengu_teleport_to_cloud`

### tengu_refusal_* (25)
`tengu_refusal_api_response`, `tengu_refusal_fallback_bridge_forwarded`, `tengu_refusal_fallback_bridge_timeout`, `tengu_refusal_fallback_dialog_suppressed`, `tengu_refusal_fallback_entry_recorded`, `tengu_refusal_fallback_latch_reset`, `tengu_refusal_fallback_notice_collapsed`, `tengu_refusal_fallback_preference_prompt`, `tengu_refusal_fallback_prompt_choice`, `tengu_refusal_fallback_prompt_shown`, `tengu_refusal_fallback_resume_latch`, `tengu_refusal_fallback_rewind_unwind`, `tengu_refusal_fallback_route_declined`, `tengu_refusal_fallback_setting_changed`, `tengu_refusal_fallback_supersedes`, `tengu_refusal_fallback_suppressed`, `tengu_refusal_fallback_triggered`, `tengu_refusal_retraction_evicted`, `tengu_refusal_retraction_history_dropped`, `tengu_refusal_retraction_late_drop`, `tengu_refusal_retraction_orphan_tool_result`, `tengu_refusal_retraction_truncation_harvest`, `tengu_refusal_retraction_unauthenticated_signal`, `tengu_refusal_same_model_retry`, `tengu_refusal_turn_classified_complete`

### tengu_agent_* (24)
`tengu_agent_color_set`, `tengu_agent_flag`, `tengu_agent_frontmatter_mode_widening_carry_ignored`, `tengu_agent_hooks_origin_untrusted`, `tengu_agent_max_turns_reached`, `tengu_agent_memory_entrypoint_skipped`, `tengu_agent_memory_loaded`, `tengu_agent_name_set`, `tengu_agent_parse_error`, `tengu_agent_proxy_download_queue`, `tengu_agent_proxy_failure_note`, `tengu_agent_proxy_upload_queue`, `tengu_agent_stop_hook_blocking`, `tengu_agent_stop_hook_error`, `tengu_agent_stop_hook_max_turns`, `tengu_agent_stop_hook_success`, `tengu_agent_summary_skipped`, `tengu_agent_tool_completed`, `tengu_agent_tool_remote_launched`, `tengu_agent_tool_selected`, `tengu_agent_tool_terminated`, `tengu_agent_view_leader_command_confirmed`, `tengu_agent_view_leader_command_notice`, `tengu_agent_worktree_cwd_escape_blocked`

### tengu_artifact_* (23)
`tengu_artifact_ask`, `tengu_artifact_ask_granted`, `tengu_artifact_comment_publish_unasked`, `tengu_artifact_comment_write_unasked`, `tengu_artifact_disabled_session`, `tengu_artifact_five_class_asks`, `tengu_artifact_foreign_read_unasked`, `tengu_artifact_inherited_type_grant`, `tengu_artifact_legacy_verb`, `tengu_artifact_patch_turn`, `tengu_artifact_preview`, `tengu_artifact_preview_browser`, `tengu_artifact_preview_refused`, `tengu_artifact_reject_breaker`, `tengu_artifact_routine_publish_unasked`, `tengu_artifact_routine_write_unasked`, `tengu_artifact_text_variant`, `tengu_artifact_tool_recovered`, `tengu_artifact_tool_withheld`, `tengu_artifact_toolset`, `tengu_artifact_unobserved_connector_warning`, `tengu_artifact_verify`, `tengu_artifact_verify_republish`

### tengu_daemon_* (23)
`tengu_daemon_cold_start_prompt`, `tengu_daemon_config_reload`, `tengu_daemon_control`, `tengu_daemon_control2`, `tengu_daemon_exit`, `tengu_daemon_idle_exit`, `tengu_daemon_install`, `tengu_daemon_install_prompt_answer`, `tengu_daemon_lease`, `tengu_daemon_peer_uid_reject`, `tengu_daemon_refuse_stale_upgrade`, `tengu_daemon_self_restart_on_upgrade`, `tengu_daemon_stale_lock_replaced`, `tengu_daemon_start`, `tengu_daemon_startup_crash`, `tengu_daemon_upgrade_defer_busy`, `tengu_daemon_upgrade_deferred_busy`, `tengu_daemon_upgrade_refused_stale_binary`, `tengu_daemon_upgrade_respawn_unreachable`, `tengu_daemon_worker_crash`, `tengu_daemon_worker_permanent_exit`, `tengu_daemon_yield`, `tengu_daemon_yield_takeover`

### tengu_org_* (23)
`tengu_org_memory_connected_mode`, `tengu_org_memory_decision`, `tengu_org_memory_decision_ended`, `tengu_org_memory_decision_parked`, `tengu_org_memory_decision_reopened`, `tengu_org_memory_decision_write_shrunk`, `tengu_org_memory_first_write_into_write_home`, `tengu_org_memory_legacy_pick_nudged`, `tengu_org_memory_mirror_all_uncovered`, `tengu_org_memory_project_selected`, `tengu_org_memory_project_switch`, `tengu_org_memory_read_setting_changed`, `tengu_org_memory_root_mount_derived`, `tengu_org_memory_root_write_outcome`, `tengu_org_memory_token_discarded`, `tengu_org_memory_token_discarded9`, `tengu_org_memory_write_opt_in_requested`, `tengu_org_memory_writes_monorepo_blocked`, `tengu_org_memory_writes_setting_changed`, `tengu_org_penguin_mode_fetch_failed`, `tengu_org_penguin_mode_fetch_refused`, `tengu_org_penguin_mode_fetch_refused2`, `tengu_org_policy_denied`

### tengu_amber_* (22)
`tengu_amber_anchor`, `tengu_amber_creek`, `tengu_amber_ferry`, `tengu_amber_flint`, `tengu_amber_kestrel`, `tengu_amber_larch`, `tengu_amber_lark`, `tengu_amber_lattice`, `tengu_amber_lynx`, `tengu_amber_moleskin`, `tengu_amber_moleskinu`, `tengu_amber_packet`, `tengu_amber_prism`, `tengu_amber_redwood2`, `tengu_amber_redwood3`, `tengu_amber_relay`, `tengu_amber_rokovoko`, `tengu_amber_sentinel`, `tengu_amber_sextant`, `tengu_amber_tally`, `tengu_amber_tollgate`, `tengu_amber_tollgate0`

### tengu_api_* (22)
`tengu_api`, `tengu_api_529_background_dropped`, `tengu_api_after_normalize`, `tengu_api_before_normalize`, `tengu_api_cache_breakpoints`, `tengu_api_custom_529_overloaded_error`, `tengu_api_error`, `tengu_api_fallback_last_resort`, `tengu_api_key_keychain_error`, `tengu_api_key_saved_to_config`, `tengu_api_key_saved_to_keychain`, `tengu_api_model_not_found_fallback_triggered`, `tengu_api_no_response_timeout`, `tengu_api_opus_fallback_triggered`, `tengu_api_persistent_retry_wait`, `tengu_api_query`, `tengu_api_retry`, `tengu_api_retry_after_too_long`, `tengu_api_slow_first_byte`, `tengu_api_subagent_model_not_found`, `tengu_api_success`, `tengu_api_unrecognized_model`

### tengu_file_* (22)
`tengu_file_activity`, `tengu_file_changed`, `tengu_file_history_backup_deleted_file`, `tengu_file_history_backup_file_created`, `tengu_file_history_backup_file_failed`, `tengu_file_history_resume_copy_failed`, `tengu_file_history_rewind_failed`, `tengu_file_history_rewind_restore_file_failed`, `tengu_file_history_rewind_success`, `tengu_file_history_snapshot_failed`, `tengu_file_history_snapshot_success`, `tengu_file_history_snapshots_setting_changed`, `tengu_file_history_track_edit_failed`, `tengu_file_history_track_edit_success`, `tengu_file_operation`, `tengu_file_read_dedup`, `tengu_file_read_limits_override`, `tengu_file_read_reread`, `tengu_file_suggestions_git_ls_files`, `tengu_file_suggestions_query`, `tengu_file_suggestions_ripgrep`, `tengu_file_upload_failed`

### tengu_native_* (21)
`tengu_native_auto_updater_fail`, `tengu_native_auto_updater_lock_contention`, `tengu_native_auto_updater_skipped_unverified_release`, `tengu_native_auto_updater_start`, `tengu_native_auto_updater_success`, `tengu_native_auto_updater_up_to_date`, `tengu_native_cursor`, `tengu_native_install_binary_failure`, `tengu_native_install_binary_success`, `tengu_native_install_package_failure`, `tengu_native_install_package_success`, `tengu_native_staging_cleanup`, `tengu_native_stale_locks_cleanup`, `tengu_native_temp_files_cleanup`, `tengu_native_update_complete`, `tengu_native_update_forced_downgrade`, `tengu_native_update_lock_failed`, `tengu_native_update_skipped_max_version`, `tengu_native_update_skipped_minimum_version`, `tengu_native_update_skipped_unverified_release`, `tengu_native_version_cleanup`

### tengu_session_* (20)
`tengu_session_all_projects_toggled`, `tengu_session_branch_filter_toggled`, `tengu_session_channel_sender_status`, `tengu_session_file_read`, `tengu_session_fork`, `tengu_session_forked_branches_fetched`, `tengu_session_group_expanded`, `tengu_session_linked_to_pr`, `tengu_session_model_cached_deny_reprobe`, `tengu_session_name_uniqueness`, `tengu_session_persistence_failed`, `tengu_session_preview_opened`, `tengu_session_rename_started`, `tengu_session_renamed`, `tengu_session_resumed`, `tengu_session_search_toggled`, `tengu_session_stable_address`, `tengu_session_start`, `tengu_session_title_generated`, `tengu_session_worktree_filter_toggled`

### tengu_feedback_* (18)
`tengu_feedback_card_send`, `tengu_feedback_draft_call_capped`, `tengu_feedback_draft_created`, `tengu_feedback_draft_delete_failed`, `tengu_feedback_draft_discarded`, `tengu_feedback_draft_expired`, `tengu_feedback_draft_invalid_id`, `tengu_feedback_draft_oversized_file`, `tengu_feedback_draft_submitted`, `tengu_feedback_drafts_setting_changed`, `tengu_feedback_notice_dismissed`, `tengu_feedback_notice_opened`, `tengu_feedback_notice_shown`, `tengu_feedback_queue_opened`, `tengu_feedback_survey_config`, `tengu_feedback_survey_event`, `tengu_feedback_turnoff_prompt_declined`, `tengu_feedback_turnoff_prompt_shown`

### tengu_sdk_* (18)
`tengu_sdk_control_cancel_request`, `tengu_sdk_control_request_progress`, `tengu_sdk_hook_callback_timeout`, `tengu_sdk_init_handshake`, `tengu_sdk_malformed_input`, `tengu_sdk_mcp_false_unavailable`, `tengu_sdk_mcp_manifests`, `tengu_sdk_mcp_update_wait_timeout`, `tengu_sdk_memory_summary`, `tengu_sdk_oauth_refresh_unfulfilled`, `tengu_sdk_result`, `tengu_sdk_schema_violation`, `tengu_sdk_session_crash`, `tengu_sdk_side_question_cancelled`, `tengu_sdk_stall`, `tengu_sdk_ttft`, `tengu_sdk_url_host_rejected`, `tengu_sdk_workspace_trust`

### tengu_transcript_* (16)
`tengu_transcript_accessed`, `tengu_transcript_compact`, `tengu_transcript_compact_failed`, `tengu_transcript_exit`, `tengu_transcript_id_scan_fallback`, `tengu_transcript_input_to_teammate`, `tengu_transcript_local_gc`, `tengu_transcript_parent_cycle`, `tengu_transcript_parent_wait`, `tengu_transcript_phantom_parent`, `tengu_transcript_preserved_dispatch`, `tengu_transcript_toggle_show_all`, `tengu_transcript_view_enter`, `tengu_transcript_view_exit`, `tengu_transcript_write_failed`, `tengu_transcript_writer_recovered`

### tengu_bash_* (15)
`tengu_bash_ast_too_complex`, `tengu_bash_command_clamp_denied`, `tengu_bash_command_explicitly_backgrounded`, `tengu_bash_command_timeout_backgrounded`, `tengu_bash_command_turn_abort_backgrounded`, `tengu_bash_dangerous_rm_shape`, `tengu_bash_dangerous_rm_too_complex`, `tengu_bash_task_ack`, `tengu_bash_task_delivered`, `tengu_bash_task_get`, `tengu_bash_tool_command_executed`, `tengu_bash_tool_command_failed`, `tengu_bash_tool_kill_error`, `tengu_bash_tool_reset_to_original_dir`, `tengu_bash_tool_simple_echo`

### tengu_workflow_* (15)
`tengu_workflow_agent_cap_exceeded`, `tengu_workflow_authoring_skill_autoload`, `tengu_workflow_budget_cap_exceeded`, `tengu_workflow_completed`, `tengu_workflow_journal_started_hit_respawn`, `tengu_workflow_keyword`, `tengu_workflow_keyword_dismissed`, `tengu_workflow_keyword_restored`, `tengu_workflow_launch_event`, `tengu_workflow_launched`, `tengu_workflow_phase_completed`, `tengu_workflow_saved`, `tengu_workflow_schema_lint_enforce`, `tengu_workflow_size_warning_shown`, `tengu_workflow_usage_warning_accepted`

### tengu_lantern_* (14)
`tengu_lantern_prism`, `tengu_lantern_sconce`, `tengu_lantern_sconce_copy`, `tengu_lantern_snuffer`, `tengu_lantern_spool`, `tengu_lantern_wick_braid`, `tengu_lantern_wick_braid_release`, `tengu_lantern_wick_braid_text`, `tengu_lantern_wick_mode`, `tengu_lantern_wick_release`, `tengu_lantern_wick_release_by_model`, `tengu_lantern_wick_resume_by_model`, `tengu_lantern_wick_text`, `tengu_lantern_wick_text_by_model`

### tengu_memdir_* (14)
`tengu_memdir_accessed`, `tengu_memdir_disabled`, `tengu_memdir_entrypoint_near_cap`, `tengu_memdir_file_edit`, `tengu_memdir_file_lint`, `tengu_memdir_file_near_cap`, `tengu_memdir_file_read`, `tengu_memdir_file_write`, `tengu_memdir_index_backfilled`, `tengu_memdir_loaded`, `tengu_memdir_pin_write`, `tengu_memdir_prefetch_blocking_wait`, `tengu_memdir_prefetch_collected`, `tengu_memdir_write_lint`

### tengu_rate_* (14)
`tengu_rate_limit_lever_hint`, `tengu_rate_limit_options_menu_admin_ask`, `tengu_rate_limit_options_menu_cancel`, `tengu_rate_limit_options_menu_cancel_auto_resume`, `tengu_rate_limit_options_menu_select_auto_resume`, `tengu_rate_limit_options_menu_select_cedar_ember`, `tengu_rate_limit_options_menu_select_cedar_ember0`, `tengu_rate_limit_options_menu_select_extra_usage`, `tengu_rate_limit_options_menu_select_extra_usagek`, `tengu_rate_limit_options_menu_select_juniper_tide`, `tengu_rate_limit_options_menu_select_limit_wall_promo`, `tengu_rate_limit_options_menu_select_low_priority`, `tengu_rate_limit_options_menu_select_upgrade`, `tengu_rate_limit_promo_notices`

### tengu_resume_* (14)
`tengu_resume_consistency_delta`, `tengu_resume_first_turn_announcement_census`, `tengu_resume_interrupted_turn`, `tengu_resume_model_restore`, `tengu_resume_open_live_bg`, `tengu_resume_parked_permission`, `tengu_resume_print`, `tengu_resume_retracted_dropped`, `tengu_resume_return_action`, `tengu_resume_split_response_regrouped`, `tengu_resume_stale_prompt_cancel`, `tengu_resume_stale_turn_suppressed`, `tengu_resume_unchained_transcript`, `tengu_resume_worktree_fallback`

### tengu_ultraplan_* (14)
`tengu_ultraplan_approved`, `tengu_ultraplan_approveda`, `tengu_ultraplan_awaiting_input`, `tengu_ultraplan_config`, `tengu_ultraplan_create_failed`, `tengu_ultraplan_dialog_choice`, `tengu_ultraplan_failed`, `tengu_ultraplan_first_launch`, `tengu_ultraplan_keyword`, `tengu_ultraplan_launched`, `tengu_ultraplan_plan_ready`, `tengu_ultraplan_prompt_identifier`, `tengu_ultraplan_stopped`, `tengu_ultraplan_timeout_seconds`

### tengu_advisor_* (12)
`tengu_advisor_command`, `tengu_advisor_dialog_shown`, `tengu_advisor_entry_refused_retry`, `tengu_advisor_settings_sync`, `tengu_advisor_strip_replayed`, `tengu_advisor_strip_retry`, `tengu_advisor_tool_call`, `tengu_advisor_tool_error`, `tengu_advisor_tool_interrupted`, `tengu_advisor_tool_result`, `tengu_advisor_tool_token_usage`, `tengu_advisor_unknown_content`

### tengu_cedar_* (12)
`tengu_cedar_ember`, `tengu_cedar_ember_asked`, `tengu_cedar_ember_confirmed`, `tengu_cedar_ember_result`, `tengu_cedar_ember_selected`, `tengu_cedar_ember_shown`, `tengu_cedar_ember_wall`, `tengu_cedar_lantern`, `tengu_cedar_lattice`, `tengu_cedar_marsh`, `tengu_cedar_plume`, `tengu_cedar_transom`

### tengu_chrome_* (12)
`tengu_chrome_auto_enable`, `tengu_chrome_auto_enable_prompt_shown`, `tengu_chrome_bridge_account_mismatch`, `tengu_chrome_bridge_connected`, `tengu_chrome_extension_connected`, `tengu_chrome_install_upsell`, `tengu_chrome_install_upsell_shown`, `tengu_chrome_tab_group_close`, `tengu_chrome_tab_group_close5`, `tengu_chrome_tool_attempted`, `tengu_chrome_tool_call_disconnected`, `tengu_chrome_tools_added`

### tengu_claude_* (12)
`tengu_claude_api_skill_loaded`, `tengu_claude_code_skill_loaded`, `tengu_claude_in_chrome_onboarding_shown`, `tengu_claude_in_chrome_setting_changed`, `tengu_claude_in_chrome_setup`, `tengu_claude_in_chrome_setup_failed`, `tengu_claude_install_command`, `tengu_claude_md_external_includes_dialog_accepted`, `tengu_claude_md_external_includes_dialog_declined`, `tengu_claude_md_includes_dialog_shown`, `tengu_claude_md_permission_error`, `tengu_claude_rules_md_permission_error`

### tengu_claudeai_* (12)
`tengu_claudeai_limits_status_changed`, `tengu_claudeai_mcp_auth_completed`, `tengu_claudeai_mcp_auth_started`, `tengu_claudeai_mcp_clear_auth_completed`, `tengu_claudeai_mcp_clear_auth_started`, `tengu_claudeai_mcp_eligibility`, `tengu_claudeai_mcp_reconnect`, `tengu_claudeai_mcp_toggle`, `tengu_claudeai_plugins_sync_enabled`, `tengu_claudeai_skills_sync_enabled`, `tengu_claudeai_skills_sync_interval_minutes`, `tengu_claudeai_skills_sync_shared_round`

### tengu_config_* (12)
`tengu_config_auth_loss_prevented`, `tengu_config_auto_repaired`, `tengu_config_cache_stats`, `tengu_config_changed`, `tengu_config_fallback_skipped_contention`, `tengu_config_fallback_suppressed_unreadable`, `tengu_config_fallback_write`, `tengu_config_lock_contention`, `tengu_config_model_changed`, `tengu_config_parse_error`, `tengu_config_shorthand`, `tengu_config_stale_write`

### tengu_kairos_* (12)
`tengu_kairos_brief`, `tengu_kairos_brief_config`, `tengu_kairos_brief_stop_hook_text`, `tengu_kairos_cron`, `tengu_kairos_cron_config`, `tengu_kairos_cron_durable`, `tengu_kairos_input_needed_push`, `tengu_kairos_loop_keepalive`, `tengu_kairos_loop_persistent`, `tengu_kairos_loop_persistent_activated`, `tengu_kairos_push_notifications`, `tengu_kairos_ready_nudge`

### tengu_model_* (12)
`tengu_model_capability_from_client_data`, `tengu_model_capability_off_from_client_data`, `tengu_model_catalog_compare`, `tengu_model_command_inline`, `tengu_model_command_inline_help`, `tengu_model_command_menu`, `tengu_model_command_menu_effort`, `tengu_model_fallback_triggered`, `tengu_model_picker_hotkey`, `tengu_model_proposed_goals_changed`, `tengu_model_response_keyword_detected`, `tengu_model_whitespace_response`

### tengu_plugins_* (12)
`tengu_plugins_loaded`, `tengu_plugins_npm_marketplace`, `tengu_plugins_sync_error`, `tengu_plugins_sync_list_failed`, `tengu_plugins_sync_manifest_failed`, `tengu_plugins_sync_mcp_relay_wait`, `tengu_plugins_sync_mcp_server_left_out`, `tengu_plugins_sync_mcp_skipped`, `tengu_plugins_sync_mcp_timeout`, `tengu_plugins_sync_root_refused`, `tengu_plugins_sync_success`, `tengu_plugins_sync_wait_timeout`

### tengu_bedrock_* (11)
`tengu_bedrock_default_check`, `tengu_bedrock_default_fallback`, `tengu_bedrock_probe_result`, `tengu_bedrock_setup_cancelled`, `tengu_bedrock_setup_complete`, `tengu_bedrock_setup_started`, `tengu_bedrock_upgrade_accepted`, `tengu_bedrock_upgrade_check`, `tengu_bedrock_upgrade_declined`, `tengu_bedrock_upgrade_relaunch`, `tengu_bedrock_upgrade_save_failed`

### tengu_cloud_* (11)
`tengu_cloud_create_cancel_forced`, `tengu_cloud_create_cancelled`, `tengu_cloud_create_checklist_shown`, `tengu_cloud_plugins_admission`, `tengu_cloud_plugins_apply_unconfirmed`, `tengu_cloud_plugins_consent`, `tengu_cloud_plugins_forwarded`, `tengu_cloud_plugins_late_install`, `tengu_cloud_plugins_mixed_patch`, `tengu_cloud_plugins_reload`, `tengu_cloud_plugins_skipped`

### tengu_fleetview_* (11)
`tengu_fleetview`, `tengu_fleetview_dead_epoch_offer`, `tengu_fleetview_earlier_loaded`, `tengu_fleetview_earlier_open`, `tengu_fleetview_empty_state_shown`, `tengu_fleetview_fold_expand`, `tengu_fleetview_fold_shown`, `tengu_fleetview_peers`, `tengu_fleetview_pr_batch`, `tengu_fleetview_simple`, `tengu_fleetview_stdin_contention`

### tengu_harbor_* (11)
`tengu_harbor`, `tengu_harbor_kite`, `tengu_harbor_kite_cloud`, `tengu_harbor_kite_limits`, `tengu_harbor_kite_mode_emit`, `tengu_harbor_kite_pacing_off`, `tengu_harbor_kite_win`, `tengu_harbor_ledger`, `tengu_harbor_moth`, `tengu_harbor_permissions`, `tengu_harbor_willow`

### tengu_juniper_* (11)
`tengu_juniper_bassoon`, `tengu_juniper_relay`, `tengu_juniper_relay_config`, `tengu_juniper_shoal_shown`, `tengu_juniper_sundial`, `tengu_juniper_tide_asked`, `tengu_juniper_tide_result`, `tengu_juniper_tide_selected`, `tengu_juniper_tide_shown`, `tengu_juniper_tide_wall`, `tengu_juniper_vale`

### tengu_memory_* (11)
`tengu_memory_bulk_inflate`, `tengu_memory_rating_writeback`, `tengu_memory_store_resync_interval_minutes`, `tengu_memory_stream_list`, `tengu_memory_survey_event`, `tengu_memory_sync_persistence_warning`, `tengu_memory_sync_ro_unsaved`, `tengu_memory_threshold_crossed`, `tengu_memory_toggle_restored`, `tengu_memory_toggled`, `tengu_memory_tools_version_conflict`

### tengu_quiet_* (11)
`tengu_quiet_dolphin`, `tengu_quiet_ember`, `tengu_quiet_fern`, `tengu_quiet_harbor`, `tengu_quiet_heron`, `tengu_quiet_hopcroft`, `tengu_quiet_lantern`, `tengu_quiet_larkspur`, `tengu_quiet_locket`, `tengu_quiet_marten`, `tengu_quiet_slate_wren`

### tengu_subagent_* (11)
`tengu_subagent_at_mention`, `tengu_subagent_cache_evict`, `tengu_subagent_md_report_blocked`, `tengu_subagent_md_report_blockedv`, `tengu_subagent_memory_tools`, `tengu_subagent_output_flagged`, `tengu_subagent_resume_sidecar_read`, `tengu_subagent_steer_applied`, `tengu_subagent_type_miss`, `tengu_subagent_type_normalized`, `tengu_subagent_zero_tools`

### tengu_vertex_* (11)
`tengu_vertex_default_check`, `tengu_vertex_default_fallback`, `tengu_vertex_probe_result`, `tengu_vertex_setup_cancelled`, `tengu_vertex_setup_complete`, `tengu_vertex_setup_started`, `tengu_vertex_upgrade_accepted`, `tengu_vertex_upgrade_check`, `tengu_vertex_upgrade_declined`, `tengu_vertex_upgrade_relaunch`, `tengu_vertex_upgrade_save_failed`

### tengu_dead_* (10)
`tengu_dead_probe_adopt_ticks_token`, `tengu_dead_probe_bg_legacy_op`, `tengu_dead_probe_hook_updated_mcp_tool_output`, `tengu_dead_probe_include_coauthored_by`, `tengu_dead_probe_iterm2_crash_restore`, `tengu_dead_probe_legacy_local_settings`, `tengu_dead_probe_legacy_plugin_tip_counts`, `tengu_dead_probe_legacy_progress_bridge`, `tengu_dead_probe_project_purge_alias`, `tengu_dead_probe_tool_alias_exec`

### tengu_goal_* (10)
`tengu_goal_achieved`, `tengu_goal_checkin_injected`, `tengu_goal_cleared`, `tengu_goal_evaluated`, `tengu_goal_failed`, `tengu_goal_interruption`, `tengu_goal_proposal_available`, `tengu_goal_proposal_decided`, `tengu_goal_proposed`, `tengu_goal_restored_on_resume`

### tengu_precomputed_* (10)
`tengu_precomputed_compact_arm_gated`, `tengu_precomputed_compact_consumed`, `tengu_precomputed_compact_discarded`, `tengu_precomputed_compact_failed`, `tengu_precomputed_compact_persisted`, `tengu_precomputed_compact_ready`, `tengu_precomputed_compact_rearm_capped`, `tengu_precomputed_compact_rehydrate_rejected`, `tengu_precomputed_compact_rehydrated`, `tengu_precomputed_compact_started`

### tengu_review_* (10)
`tengu_review_bughunter_config`, `tengu_review_overage_blocked`, `tengu_review_overage_dialog_shown`, `tengu_review_remote_gate_blocked`, `tengu_review_remote_github_access_probe`, `tengu_review_remote_launched`, `tengu_review_remote_precondition_failed`, `tengu_review_remote_precondition_recovery`, `tengu_review_remote_stopped`, `tengu_review_remote_teleport_failed`

### tengu_rotunda_* (10)
`tengu_rotunda_pennant_applied`, `tengu_rotunda_pennant_chain_exhausted`, `tengu_rotunda_pennant_credit_echoed`, `tengu_rotunda_pennant_esc`, `tengu_rotunda_pennant_malformed`, `tengu_rotunda_pennant_materialized`, `tengu_rotunda_pennant_replay`, `tengu_rotunda_pennant_strip`, `tengu_rotunda_pennant_sync_dropped`, `tengu_rotunda_pennant_tools`

### tengu_streaming_* (10)
`tengu_streaming_529_retry`, `tengu_streaming_close_after_complete`, `tengu_streaming_error`, `tengu_streaming_fallback_to_non_streaming`, `tengu_streaming_idle_timeout`, `tengu_streaming_partial_finalized`, `tengu_streaming_stale_connection_retry`, `tengu_streaming_stall`, `tengu_streaming_stall_summary`, `tengu_streaming_watchdog_retry`

### tengu_at_* (9)
`tengu_at_mention_agent_not_found`, `tengu_at_mention_agent_success`, `tengu_at_mention_extracting_directory_error`, `tengu_at_mention_extracting_directory_success`, `tengu_at_mention_extracting_filename_error`, `tengu_at_mention_extracting_filename_success`, `tengu_at_mention_mcp_resource_error`, `tengu_at_mention_mcp_resource_success`, `tengu_at_mention_peer_`

### tengu_compact_* (9)
`tengu_compact`, `tengu_compact_cache_prefix`, `tengu_compact_cache_sharing_fallback`, `tengu_compact_cache_sharing_success`, `tengu_compact_credits_clamp_rescue`, `tengu_compact_failed`, `tengu_compact_preserved_unanchored`, `tengu_compact_ptl_retry`, `tengu_compact_replaced_by_hook`

### tengu_dir_* (9)
`tengu_dir_search`, `tengu_dir_sync_barrier`, `tengu_dir_sync_device_sync_files`, `tengu_dir_sync_frame_disagree`, `tengu_dir_sync_git_not_on_start_path`, `tengu_dir_sync_git_version`, `tengu_dir_sync_host_config`, `tengu_dir_sync_mid_turn`, `tengu_dir_sync_upload_rules`

### tengu_extra_* (9)
`tengu_extra_usage_inline_dialog_adjust_limit`, `tengu_extra_usage_inline_dialog_auto_reload`, `tengu_extra_usage_inline_dialog_buy_confirm`, `tengu_extra_usage_inline_dialog_buy_result`, `tengu_extra_usage_inline_dialog_cancel`, `tengu_extra_usage_inline_dialog_enable_confirm`, `tengu_extra_usage_inline_dialog_enable_result`, `tengu_extra_usage_inline_dialog_fallback_browser`, `tengu_extra_usage_inline_dialog_shown`

### tengu_home_* (9)
`tengu_home_seed_apply`, `tengu_home_seed_first_send_wait`, `tengu_home_seed_hold`, `tengu_home_seed_prompt_resequenced`, `tengu_home_seed_recovery`, `tengu_home_settings_mode_prompt`, `tengu_home_settings_mode_prompt_shown`, `tengu_home_settings_mode_prompt_skipped`, `tengu_home_settings_mode_set`

### tengu_post_* (9)
`tengu_post_autocompact_turn`, `tengu_post_compact_file_restore_error`, `tengu_post_compact_file_restore_success`, `tengu_post_compact_survey`, `tengu_post_compact_survey_event`, `tengu_post_tool_failure_hook_error`, `tengu_post_tool_failure_hooks_cancelled`, `tengu_post_tool_hook_error`, `tengu_post_tool_hooks_cancelled`

### tengu_structured_* (9)
`tengu_structured_output_enabled`, `tengu_structured_output_failure`, `tengu_structured_output_late_retraction_drop`, `tengu_structured_output_retracted`, `tengu_structured_output_retraction_exhausted`, `tengu_structured_output_schema_lint`, `tengu_structured_output_strict`, `tengu_structured_output_strict_schema`, `tengu_structured_outputs_unsupported_retry`

### tengu_thinking_* (9)
`tengu_thinking_binding_rejected_retry`, `tengu_thinking_block_resumption`, `tengu_thinking_disabled_sanitized`, `tengu_thinking_display_highlights_rejected_retry`, `tengu_thinking_drop`, `tengu_thinking_signature_strip_retry`, `tengu_thinking_toggled`, `tengu_thinking_toggled_hotkey`, `tengu_thinking_token_count_rejected_retry`

### tengu_turn_* (9)
`tengu_turn_end`, `tengu_turn_end_classifier_hold`, `tengu_turn_first_text`, `tengu_turn_handoff_carried_writes`, `tengu_turn_handoff_files_by_name`, `tengu_turn_handoff_flag_wait`, `tengu_turn_handoff_run`, `tengu_turn_handoff_staged_files_wait`, `tengu_turn_tail_analysis_degraded`

### tengu_binary_* (8)
`tengu_binary_balloon`, `tengu_binary_content_persisted`, `tengu_binary_download_attempt`, `tengu_binary_download_failure`, `tengu_binary_download_success`, `tengu_binary_manifest_fetch_failure`, `tengu_binary_manifest_signature_failed`, `tengu_binary_platform_not_found`

### tengu_context_* (8)
`tengu_context_announcement`, `tengu_context_hint_busy_fallback`, `tengu_context_hint_reject`, `tengu_context_rendering_recorded`, `tengu_context_routing_failed`, `tengu_context_size`, `tengu_context_usage_bulk_counts`, `tengu_context_window_exceeded`

### tengu_grove_* (8)
`tengu_grove_policy_dismissed`, `tengu_grove_policy_escaped`, `tengu_grove_policy_exited`, `tengu_grove_policy_submitted`, `tengu_grove_policy_toggled`, `tengu_grove_policy_viewed`, `tengu_grove_print_viewed`, `tengu_grove_privacy_settings_viewed`

### tengu_message_* (8)
`tengu_message_delta_usage_missing`, `tengu_message_display_hooks`, `tengu_message_level_tool_result_budget_enforced`, `tengu_message_rated`, `tengu_message_selector_cancelled`, `tengu_message_selector_opened`, `tengu_message_selector_restore_option_selected`, `tengu_message_selector_selected`

### tengu_quota_* (8)
`tengu_quota_auto_resume_armed`, `tengu_quota_auto_resume_cancelled`, `tengu_quota_auto_resume_fired`, `tengu_quota_auto_resume_offer_armed`, `tengu_quota_auto_resume_setting_changed`, `tengu_quota_auto_resume_stale`, `tengu_quota_auto_resume_stale_resumed`, `tengu_quota_mismatch`

### tengu_rc_* (8)
`tengu_rc_autostart_resolved`, `tengu_rc_long_turn_nudge`, `tengu_rc_long_turn_nudge_shown`, `tengu_rc_permission_nudge`, `tengu_rc_permission_nudge_shown`, `tengu_rc_pill_clicked`, `tengu_rc_thread_reply_gate`, `tengu_rc_upsell_notification_shown`

### tengu_shell_* (8)
`tengu_shell_abort_before_spawn`, `tengu_shell_allow_rule_added`, `tengu_shell_allow_rules_at_init`, `tengu_shell_completion_failed`, `tengu_shell_set_cwd`, `tengu_shell_snapshot_error`, `tengu_shell_snapshot_failed`, `tengu_shell_unknown_error`

### tengu_skill_* (8)
`tengu_skill_authored`, `tengu_skill_file_changed`, `tengu_skill_loaded`, `tengu_skill_scoped_variant_note`, `tengu_skill_tool_fork_recursion_blocked`, `tengu_skill_tool_invocation`, `tengu_skill_tool_slash_prefix`, `tengu_skill_tool_suffix_match`

### tengu_slate_* (8)
`tengu_slate_bittern`, `tengu_slate_finch`, `tengu_slate_harbor_experiment`, `tengu_slate_lantern`, `tengu_slate_lantern_ember`, `tengu_slate_lantern_hush`, `tengu_slate_ribbon`, `tengu_slate_thimble`

### tengu_sorrel_* (8)
`tengu_sorrel_avocet`, `tengu_sorrel_trellis`, `tengu_sorrel_trellis_finial`, `tengu_sorrel_trellis_gusset`, `tengu_sorrel_trellis_mullion`, `tengu_sorrel_trellis_newel`, `tengu_sorrel_trellis_tenon`, `tengu_sorrel_trellis_weir`

### tengu_vscode_* (8)
`tengu_vscode_`, `tengu_vscode_cc_auth`, `tengu_vscode_feedback_survey`, `tengu_vscode_inline_pastes`, `tengu_vscode_onboarding`, `tengu_vscode_resume_precheck`, `tengu_vscode_review_upsell`, `tengu_vscode_sdk_stream_ended_no_result`

### tengu_worktree_* (8)
`tengu_worktree_cleanup`, `tengu_worktree_created`, `tengu_worktree_detection`, `tengu_worktree_entered_existing`, `tengu_worktree_kept`, `tengu_worktree_removed`, `tengu_worktree_resume_root_rejected`, `tengu_worktree_stale_lock_released`

### tengu_ask_* (7)
`tengu_ask_user_question_accepted`, `tengu_ask_user_question_afk_auto_advance`, `tengu_ask_user_question_completed`, `tengu_ask_user_question_rejected`, `tengu_ask_user_question_respond_to_claude`, `tengu_ask_user_question_skipped`, `tengu_ask_user_question_timeout_changed`

### tengu_ext_* (7)
`tengu_ext_at_mentioned`, `tengu_ext_diff_accepted`, `tengu_ext_diff_rejected`, `tengu_ext_ide_command`, `tengu_ext_install_error`, `tengu_ext_installed`, `tengu_ext_will_show_diff`

### tengu_fullscreen_* (7)
`tengu_fullscreen_crash_auto_off`, `tengu_fullscreen_downsell_persisted`, `tengu_fullscreen_downsell_shown`, `tengu_fullscreen_upsell_dialog_accepted`, `tengu_fullscreen_upsell_dialog_dismissed`, `tengu_fullscreen_upsell_dialog_shown`, `tengu_fullscreen_upsell_trial_persisted`

### tengu_headless_* (7)
`tengu_headless_fatal_error`, `tengu_headless_latency`, `tengu_headless_mcp_first_turn_join`, `tengu_headless_mcp_launch_named_wait`, `tengu_headless_mcp_prewait`, `tengu_headless_plugin_install`, `tengu_headless_team_teardown_park_timeout`

### tengu_hook_* (7)
`tengu_hook_output_persisted`, `tengu_hook_plugin_injected`, `tengu_hook_plugin_metrics`, `tengu_hook_prompt_timeout`, `tengu_hook_prompt_too_long_retry`, `tengu_hook_prompt_too_long_retry0`, `tengu_hook_prompt_transcript_truncated`

### tengu_lowpri_* (7)
`tengu_lowpri_accepted`, `tengu_lowpri_ended`, `tengu_lowpri_offer_capable`, `tengu_lowpri_offer_shown`, `tengu_lowpri_offer_withheld`, `tengu_lowpri_request`, `tengu_lowpri_wait`

### tengu_managed_* (7)
`tengu_managed_config_ready`, `tengu_managed_settings_loaded`, `tengu_managed_settings_os_read`, `tengu_managed_settings_security_dialog_accepted`, `tengu_managed_settings_security_dialog_rejected`, `tengu_managed_settings_security_dialog_shown`, `tengu_managed_settings_validation_errors`

### tengu_max_* (7)
`tengu_max_tokens_context_overflow_adjustment`, `tengu_max_tokens_reached`, `tengu_max_turns_reached_exit_committed`, `tengu_max_turns_turn_classified_complete`, `tengu_max_version_config`, `tengu_max_version_config1`, `tengu_max_version_config_invalid`

### tengu_migrate_* (7)
`tengu_migrate_autoupdates_error`, `tengu_migrate_autoupdates_to_settings`, `tengu_migrate_bypass_permissions_accepted`, `tengu_migrate_mcp_approval_fields_error`, `tengu_migrate_mcp_approval_fields_success`, `tengu_migrate_reset_auto_opt_in_for_default_offer`, `tengu_migrate_user_intent_to_settings`

### tengu_powershell_* (7)
`tengu_powershell_command_explicitly_backgrounded`, `tengu_powershell_command_explicitly_backgrounded0`, `tengu_powershell_command_interrupt_backgrounded`, `tengu_powershell_command_timeout_backgrounded`, `tengu_powershell_command_turn_abort_backgrounded`, `tengu_powershell_tool_command_executed`, `tengu_powershell_tool_command_failed`

### tengu_prompt_* (7)
`tengu_prompt_cache_1h_config`, `tengu_prompt_cache_break`, `tengu_prompt_cache_diagnosis_received`, `tengu_prompt_invisible_strip`, `tengu_prompt_shell_permission`, `tengu_prompt_suggestion`, `tengu_prompt_suggestion_init`

### tengu_reactive_* (7)
`tengu_reactive_compact_attempt`, `tengu_reactive_compact_failed`, `tengu_reactive_compact_remote`, `tengu_reactive_compact_succeeded`, `tengu_reactive_compact_triggered`, `tengu_reactive_quilt`, `tengu_reactive_zephyr`

### tengu_settings_* (7)
`tengu_settings_auto_mode_rules_untrusted_source_ignored`, `tengu_settings_auto_mode_untrusted_source_ignored`, `tengu_settings_bypass_mode_untrusted_source_ignored`, `tengu_settings_bypass_unconsented_noninteractive_ignored`, `tengu_settings_change_reviewed`, `tengu_settings_change_staged`, `tengu_settings_mode_widening_carry_ignored`

### tengu_skills_* (7)
`tengu_skills_dashboard_enabled`, `tengu_skills_sync_error`, `tengu_skills_sync_list_failed`, `tengu_skills_sync_manifest_failed`, `tengu_skills_sync_resync_skipped`, `tengu_skills_sync_success`, `tengu_skills_sync_wait_timeout`

### tengu_startup_* (7)
`tengu_startup_announcement_shown`, `tengu_startup_announcements`, `tengu_startup_flag_fetch_wait`, `tengu_startup_manual_model_config`, `tengu_startup_notice`, `tengu_startup_perf`, `tengu_startup_telemetry`

### tengu_update_* (7)
`tengu_update_bg_respawn`, `tengu_update_check`, `tengu_update_refused`, `tengu_update_refused_not_owner`, `tengu_update_refused_not_typed`, `tengu_update_relaunch`, `tengu_update_relaunch_fresh`

### tengu_velvet_* (7)
`tengu_velvet_cairn`, `tengu_velvet_harbor_owl`, `tengu_velvet_heron`, `tengu_velvet_ibis`, `tengu_velvet_moth`, `tengu_velvet_panda`, `tengu_velvet_tide`

### tengu_voice_* (7)
`tengu_voice_circuit_breaker_tripped`, `tengu_voice_init_gate`, `tengu_voice_recording_completed`, `tengu_voice_recording_started`, `tengu_voice_silent_drop_replay`, `tengu_voice_stream_early_retry`, `tengu_voice_toggled`

### tengu_wif_* (7)
`tengu_wif_implicit_profile_skipped_stored_login`, `tengu_wif_user_oauth_lock_acquired`, `tengu_wif_user_oauth_lock_released`, `tengu_wif_user_oauth_lock_retry`, `tengu_wif_user_oauth_lock_retry_limit`, `tengu_wif_user_oauth_refresh_race_resolved`, `tengu_wif_user_oauth_refresh_token_cleared`

### tengu_background_* (6)
`tengu_background`, `tengu_background_already_bg`, `tengu_background_declined`, `tengu_background_fork`, `tengu_background_shell_settled`, `tengu_background_spawn_failed`

### tengu_chain_* (6)
`tengu_chain_first_turn_announcements_off_chain`, `tengu_chain_parallel_tr_recovered`, `tengu_chain_parent_cycle`, `tengu_chain_self_reference_write`, `tengu_chain_timestamp_fallback`, `tengu_chain_tool_result_recovered_by_call_id`

### tengu_concurrent_* (6)
`tengu_concurrent_candle`, `tengu_concurrent_moonbeam`, `tengu_concurrent_onquery_detected`, `tengu_concurrent_onquery_enqueued`, `tengu_concurrent_sessions`, `tengu_concurrent_shore`

### tengu_fallback_* (6)
`tengu_fallback_credit_forfeited`, `tengu_fallback_credit_minted`, `tengu_fallback_credit_outcome`, `tengu_fallback_credit_skipped`, `tengu_fallback_credit_strip_as_mint_model`, `tengu_fallback_sweep_tools`

### tengu_gentle_* (6)
`tengu_gentle_brooks`, `tengu_gentle_frost`, `tengu_gentle_hammock`, `tengu_gentle_hummingbird`, `tengu_gentle_parasol`, `tengu_gentle_parasol_applied`

### tengu_image_* (6)
`tengu_image_api_validation_failed`, `tengu_image_compress_failed`, `tengu_image_resize`, `tengu_image_resize_degraded`, `tengu_image_resize_failed`, `tengu_image_resize_fallback`

### tengu_loop_* (6)
`tengu_loop_command`, `tengu_loop_dynamic_wakeup_aged_out`, `tengu_loop_dynamic_wakeup_ends_turn`, `tengu_loop_dynamic_wakeup_scheduled`, `tengu_loop_ended`, `tengu_loop_keepalive_fired`

### tengu_lucky_* (6)
`tengu_lucky_brooks`, `tengu_lucky_cerf`, `tengu_lucky_cerf_text`, `tengu_lucky_garden`, `tengu_lucky_quill`, `tengu_lucky_whisper`

### tengu_marketplace_* (6)
`tengu_marketplace_add_failed`, `tengu_marketplace_added`, `tengu_marketplace_background_install`, `tengu_marketplace_removed`, `tengu_marketplace_updated`, `tengu_marketplace_updated_all`

### tengu_policy_* (6)
`tengu_policy_limits_cache_state_at_first_prompt`, `tengu_policy_limits_cache_write_failed`, `tengu_policy_limits_fetch`, `tengu_policy_limits_late_composition`, `tengu_policy_limits_principal_changed`, `tengu_policy_limits_verdict_recovered`

### tengu_projects_* (6)
`tengu_projects_other_thread_rows_killswitch`, `tengu_projects_thread_recap`, `tengu_projects_thread_recap_prompt`, `tengu_projects_thread_reply_lead_killswitch`, `tengu_projects_thread_state`, `tengu_projects_thread_state_stamp`

### tengu_promo_* (6)
`tengu_promo_banner_clicked`, `tengu_promo_banner_dismissed`, `tengu_promo_banner_shown`, `tengu_promo_command_not_offered`, `tengu_promo_exposure`, `tengu_promo_open_result`

### tengu_saffron_* (6)
`tengu_saffron_credits_only_tiers`, `tengu_saffron_kite`, `tengu_saffron_ladder`, `tengu_saffron_lattice`, `tengu_saffron_picker_dim`, `tengu_saffron_wren`

### tengu_version_* (6)
`tengu_version_check_failure`, `tengu_version_check_success`, `tengu_version_config`, `tengu_version_config1`, `tengu_version_lock_acquired`, `tengu_version_lock_failed`

### tengu_adopt_* (5)
`tengu_adopt_claim`, `tengu_adopt_exit_handoff`, `tengu_adopt_exit_reap`, `tengu_adopt_link`, `tengu_adopt_relink`

### tengu_copper_* (5)
`tengu_copper_hinge_wren`, `tengu_copper_kestrel`, `tengu_copper_kite`, `tengu_copper_lantern`, `tengu_copper_thistle`

### tengu_effort_* (5)
`tengu_effort_clamped_thinking_disabled`, `tengu_effort_command`, `tengu_effort_medium_nudge_resolved`, `tengu_effort_medium_nudge_shown`, `tengu_effort_unsupported_retry`

### tengu_extract_* (5)
`tengu_extract_memories_coalesced`, `tengu_extract_memories_error`, `tengu_extract_memories_extraction`, `tengu_extract_memories_skipped_direct_write`, `tengu_extract_memories_skipped_no_prose`

### tengu_humble_* (5)
`tengu_humble_emerson`, `tengu_humble_hammock`, `tengu_humble_petal`, `tengu_humble_wand`, `tengu_humble_zephyr`

### tengu_import_* (5)
`tengu_import`, `tengu_import_apply`, `tengu_import_attachment_error`, `tengu_import_attachment_success`, `tengu_import_scan`

### tengu_input_* (5)
`tengu_input_bash`, `tengu_input_command`, `tengu_input_prompt`, `tengu_input_slash_invalid`, `tengu_input_slash_missing`

### tengu_install_* (5)
`tengu_install_github_app_completed`, `tengu_install_github_app_error`, `tengu_install_github_app_started`, `tengu_install_github_app_step_completed`, `tengu_install_slack_app_clicked`

### tengu_lapis_* (5)
`tengu_lapis_anchor`, `tengu_lapis_anchor_budget`, `tengu_lapis_anchor_from_client_data`, `tengu_lapis_anchor_threshold`, `tengu_lapis_anchor_user_turn`

### tengu_loggia_* (5)
`tengu_loggia_carousel`, `tengu_loggia_carousel_config`, `tengu_loggia_denkbild`, `tengu_loggia_passage`, `tengu_loggia_roster`

### tengu_long_* (5)
`tengu_long_context_survey_event`, `tengu_long_context_survey_probability`, `tengu_long_context_survey_question_variant`, `tengu_long_context_survey_threshold`, `tengu_long_context_survey_trigger_mode`

### tengu_ochre_* (5)
`tengu_ochre_bittern`, `tengu_ochre_finch`, `tengu_ochre_gantry`, `tengu_ochre_plover`, `tengu_ochre_wren`

### tengu_orphaned_* (5)
`tengu_orphaned_messages_tombstoned`, `tengu_orphaned_permission_applied`, `tengu_orphaned_permission_unapplied_turn_end`, `tengu_orphaned_permission_unapplied_turn_end0`, `tengu_orphaned_permission_unapplied_turn_resumed`

### tengu_pewter_* (5)
`tengu_pewter_avocet`, `tengu_pewter_brook`, `tengu_pewter_canteen`, `tengu_pewter_owl_model`, `tengu_pewter_summit`

### tengu_polished_* (5)
`tengu_polished_dewdrop`, `tengu_polished_lagoon`, `tengu_polished_quill_killswitch`, `tengu_polished_salamander`, `tengu_polished_tulip`

### tengu_pro_* (5)
`tengu_pro_trial_expired_choice`, `tengu_pro_trial_start_error`, `tengu_pro_trial_start_ok`, `tengu_pro_trial_start_pressed`, `tengu_pro_trial_start_screen_shown`

### tengu_request_* (5)
`tengu_request_user_dialog_implicit_cancel`, `tengu_request_user_dialog_late_answer`, `tengu_request_user_dialog_requires_action`, `tengu_request_user_dialog_response_ignored`, `tengu_request_user_dialog_timeout`

### tengu_rl_* (5)
`tengu_rl_checkpoint_a1_shown`, `tengu_rl_checkpoint_auto_continue_cancelled_by_slash`, `tengu_rl_checkpoint_auto_continue_cancelled_by_upsell`, `tengu_rl_checkpoint_auto_continue_queued`, `tengu_rl_checkpoint_copy_shown`

### tengu_web_* (5)
`tengu_web_fetch_dedup_shadow`, `tengu_web_fetch_http_error`, `tengu_web_fetch_provenance_prompt`, `tengu_web_fetch_transport`, `tengu_web_setup_push_offer`

### tengu_async_* (4)
`tengu_async_agent_stall_timeout`, `tengu_async_agent_stranded_tools_cleared`, `tengu_async_goblet`, `tengu_async_snowglobe`

### tengu_attachment_* (4)
`tengu_attachment_compute_duration`, `tengu_attachment_file_too_large`, `tengu_attachment_role_unknown_or_differs`, `tengu_attachment_unc_read_blocked`

### tengu_breezy_* (4)
`tengu_breezy_crescent`, `tengu_breezy_diffie`, `tengu_breezy_fairy`, `tengu_breezy_horizon`

### tengu_bug_* (4)
`tengu_bug_report_`, `tengu_bug_report_description`, `tengu_bug_report_failed`, `tengu_bug_report_submitted`

### tengu_cinder_* (4)
`tengu_cinder_plover`, `tengu_cinder_relay`, `tengu_cinder_swift`, `tengu_cinder_wren`

### tengu_classifier_* (4)
`tengu_classifier_cache_break`, `tengu_classifier_disabled_surfaces`, `tengu_classifier_summary_kill`, `tengu_classifier_summary_llm_emit`

### tengu_deep_* (4)
`tengu_deep_feather`, `tengu_deep_link_opened`, `tengu_deep_shore`, `tengu_deep_starlight`

### tengu_edit_* (4)
`tengu_edit_minimalanchor_jrn`, `tengu_edit_string_lengths`, `tengu_edit_tool_not_read_hypothetical`, `tengu_edit_tool_stale_read`

### tengu_elegant_* (4)
`tengu_elegant_meadow`, `tengu_elegant_ocean`, `tengu_elegant_pancake`, `tengu_elegant_possum`

### tengu_exit_* (4)
`tengu_exit`, `tengu_exit_background_work_prompt`, `tengu_exit_plan_mode_called_outside_plan`, `tengu_exit_plan_mode_called_outside_plan7`

### tengu_fancy_* (4)
`tengu_fancy_crab`, `tengu_fancy_wand`, `tengu_fancy_wand6`, `tengu_fancy_wand_copy`

### tengu_fast_* (4)
`tengu_fast_mode_fallback_triggered`, `tengu_fast_mode_overage_rejected`, `tengu_fast_mode_picker_shown`, `tengu_fast_mode_toggled`

### tengu_feature_* (4)
`tengu_feature_`, `tengu_feature_bad`, `tengu_feature_ok`, `tengu_feature_sad`

### tengu_gorse_* (4)
`tengu_gorse_fathom`, `tengu_gorse_plover`, `tengu_gorse_pylon`, `tengu_gorse_sill`

### tengu_gzip_* (4)
`tengu_gzip_request_bodies`, `tengu_gzip_request_body_fallback`, `tengu_gzip_request_body_latch_cleared`, `tengu_gzip_request_body_skipped`

### tengu_hazel_* (4)
`tengu_hazel_lantern`, `tengu_hazel_osprey`, `tengu_hazel_osprey_floor`, `tengu_hazel_trellis`

### tengu_idle_* (4)
`tengu_idle_amber_finch`, `tengu_idle_compact_fired`, `tengu_idle_compact_settled`, `tengu_idle_return_action`

### tengu_iridescent_* (4)
`tengu_iridescent_boot`, `tengu_iridescent_crystal`, `tengu_iridescent_gem`, `tengu_iridescent_pascal`

### tengu_madrone_* (4)
`tengu_madrone_spindle`, `tengu_madrone_spindle_corbel`, `tengu_madrone_spindle_newel`, `tengu_madrone_spindle_purlin`

### tengu_partial_* (4)
`tengu_partial_compact`, `tengu_partial_compact_failed`, `tengu_partial_stream_retraction_closed`, `tengu_partial_stream_retraction_display_only`

### tengu_plan_* (4)
`tengu_plan_enter`, `tengu_plan_exit`, `tengu_plan_exit_dialog_shown`, `tengu_plan_external_editor_used`

### tengu_playful_* (4)
`tengu_playful_hare`, `tengu_playful_lobster`, `tengu_playful_lobster_fired`, `tengu_playful_panda`

### tengu_pr_* (4)
`tengu_pr_footer_surface_suffix`, `tengu_pr_prep_suggestion_rendered`, `tengu_pr_status_footer_setting_changed`, `tengu_pr_writing_guidance_rendered`

### tengu_pre_* (4)
`tengu_pre_stop_hooks_cancelled`, `tengu_pre_tool_hook_deferred`, `tengu_pre_tool_hook_error`, `tengu_pre_tool_hooks_cancelled`

### tengu_precompute_* (4)
`tengu_precompute_arm_table_malformed`, `tengu_precompute_arm_table_malformed8`, `tengu_precompute_borrow_boundary_miss`, `tengu_precompute_compaction_setting_changed`

### tengu_push_* (4)
`tengu_push_notif_pref_changed`, `tengu_push_notif_upsell_notification_shown`, `tengu_push_notification_send`, `tengu_push_reachability`

### tengu_rustling_* (4)
`tengu_rustling_orbit`, `tengu_rustling_pixel`, `tengu_rustling_pixel7`, `tengu_rustling_sunset`

### tengu_setup_* (4)
`tengu_setup_github_actions_completed`, `tengu_setup_github_actions_failed`, `tengu_setup_github_actions_started`, `tengu_setup_token_command`

### tengu_sleepy_* (4)
`tengu_sleepy_rabbit`, `tengu_sleepy_shore`, `tengu_sleepy_snowflake`, `tengu_sleepy_snowflake_applied`

### tengu_spend_* (4)
`tengu_spend_limit_nudge_cancel`, `tengu_spend_limit_nudge_save`, `tengu_spend_limit_nudge_upgrade`, `tengu_spend_limit_nudge_wait`

### tengu_steady_* (4)
`tengu_steady_marshmallow`, `tengu_steady_panda`, `tengu_steady_plum`, `tengu_steady_sunbeam`

### tengu_stop_* (4)
`tengu_stop_hook_added`, `tengu_stop_hook_block_count`, `tengu_stop_hook_error`, `tengu_stop_hook_removed`

### tengu_sysprompt_* (4)
`tengu_sysprompt_block`, `tengu_sysprompt_boundary_found`, `tengu_sysprompt_missing_boundary_marker`, `tengu_sysprompt_using_tool_based_cache`

### tengu_terminal_* (4)
`tengu_terminal_probe`, `tengu_terminal_progress_bar_setting_changed`, `tengu_terminal_sidebar`, `tengu_terminal_tab_status_setting_changed`

### tengu_tether_* (4)
`tengu_tether_decision`, `tengu_tether_echo_audit`, `tengu_tether_live_outcome`, `tengu_tether_unrecognised_400`

### tengu_tidy_* (4)
`tengu_tidy_fern`, `tengu_tidy_lemon`, `tengu_tidy_origami`, `tengu_tidy_widget`

### tengu_tranquil_* (4)
`tengu_tranquil_cloud`, `tengu_tranquil_crescent`, `tengu_tranquil_fern`, `tengu_tranquil_summit`

### tengu_twinkling_* (4)
`tengu_twinkling_boole`, `tengu_twinkling_globe`, `tengu_twinkling_hoare`, `tengu_twinkling_swan`

### tengu_ultrareview_* (4)
`tengu_ultrareview_awareness`, `tengu_ultrareview_awareness_shown`, `tengu_ultrareview_post`, `tengu_ultrareview_post_enabled`

### tengu_umber_* (4)
`tengu_umber_kestrel`, `tengu_umber_petrel`, `tengu_umber_sluice`, `tengu_umber_stile`

### tengu_wire_* (4)
`tengu_wire_shape_recorded`, `tengu_wire_shape_seeded`, `tengu_wire_tool_input_echo_recorded`, `tengu_wire_tool_input_echo_replayed`

### tengu_accept_* (3)
`tengu_accept_feedback_mode_collapsed`, `tengu_accept_feedback_mode_entered`, `tengu_accept_submitted`

### tengu_basalt_* (3)
`tengu_basalt_meadow`, `tengu_basalt_scarp`, `tengu_basalt_spur`

### tengu_brass_* (3)
`tengu_brass_lantern`, `tengu_brass_plover`, `tengu_brass_sled`

### tengu_brief_* (3)
`tengu_brief_mode_enabled`, `tengu_brief_mode_toggled`, `tengu_brief_send`

### tengu_calm_* (3)
`tengu_calm_bear`, `tengu_calm_noodle`, `tengu_calm_osprey`

### tengu_chomp_* (3)
`tengu_chomp_inflection`, `tengu_chomp_sable`, `tengu_chomp_thaw`

### tengu_client_* (3)
`tengu_client_data_cache_key`, `tengu_client_data_stale_refetch`, `tengu_client_event_signed`

### tengu_code_* (3)
`tengu_code_indexing_tool_used`, `tengu_code_prompt_ignored`, `tengu_code_review_routed`

### tengu_convolute_* (3)
`tengu_convolute_arcades_retry`, `tengu_convolute_arcades_retry_outcome`, `tengu_convolute_arcades_tools`

### tengu_curious_* (3)
`tengu_curious_lake`, `tengu_curious_tower`, `tengu_curious_tower_stateless_models`

### tengu_dapper_* (3)
`tengu_dapper_brooks`, `tengu_dapper_dawn`, `tengu_dapper_platypus`

### tengu_declared_* (3)
`tengu_declared_tool_set_from_record`, `tengu_declared_tool_set_held`, `tengu_declared_tools_dropped_at_compaction`

### tengu_defer_* (3)
`tengu_defer_cap_ms`, `tengu_defer_cap_refused_queued`, `tengu_defer_cap_refused_restartable`

### tengu_deferred_* (3)
`tengu_deferred_stub_tool`, `tengu_deferred_tool_schema_not_sent`, `tengu_deferred_tools_pool_change`

### tengu_design_* (3)
`tengu_design_oauth_login_error`, `tengu_design_oauth_login_success`, `tengu_design_oauth_manual_entry`

### tengu_external_* (3)
`tengu_external_editor_context_changed`, `tengu_external_editor_hint_shown`, `tengu_external_editor_used`

### tengu_filtered_* (3)
`tengu_filtered_orphaned_thinking_message`, `tengu_filtered_trailing_thinking_block`, `tengu_filtered_whitespace_only_assistant`

### tengu_fizzy_* (3)
`tengu_fizzy_bonbon`, `tengu_fizzy_grove`, `tengu_fizzy_petal`

### tengu_fork_* (3)
`tengu_fork_agent_query`, `tengu_fork_early_compact`, `tengu_fork_subagent_enabled`

### tengu_frontmatter_* (3)
`tengu_frontmatter_grant_withheld`, `tengu_frontmatter_shadow_mismatch`, `tengu_frontmatter_shadow_unknown_key`

### tengu_git_* (3)
`tengu_git_created_prs`, `tengu_git_index_lock_error`, `tengu_git_operation`

### tengu_gleaming_* (3)
`tengu_gleaming_cupcake`, `tengu_gleaming_fair`, `tengu_gleaming_fair_reuse`

### tengu_guest_* (3)
`tengu_guest_passes_link_copied`, `tengu_guest_passes_upsell_shown`, `tengu_guest_passes_visited`

### tengu_hushed_* (3)
`tengu_hushed_kestrel`, `tengu_hushed_lark`, `tengu_hushed_lark_text`

### tengu_jaunty_* (3)
`tengu_jaunty_alpaca`, `tengu_jaunty_charm`, `tengu_jaunty_ember`

### tengu_joyful_* (3)
`tengu_joyful_anchor`, `tengu_joyful_globe`, `tengu_joyful_parasol`

### tengu_keybinding_* (3)
`tengu_keybinding_customization_release`, `tengu_keybinding_fallback_used`, `tengu_keybinding_fired`

### tengu_left_* (3)
`tengu_left_arrow_blocked`, `tengu_left_arrow_confirm`, `tengu_left_arrow_editing_guard`

### tengu_mantle_* (3)
`tengu_mantle_default_check`, `tengu_mantle_default_fallback`, `tengu_mantle_probe_result`

### tengu_maple_* (3)
`tengu_maple_pier`, `tengu_maple_rung`, `tengu_maple_sundial`

### tengu_media_* (3)
`tengu_media_block_strip_retry`, `tengu_media_byte_cap`, `tengu_media_byte_cap_stripped`

### tengu_nonstreaming_* (3)
`tengu_nonstreaming_fallback_error`, `tengu_nonstreaming_fallback_started`, `tengu_nonstreaming_fallback_success`

### tengu_pkg_* (3)
`tengu_pkg_manager_auto_updater_fail`, `tengu_pkg_manager_auto_updater_start`, `tengu_pkg_manager_auto_updater_success`

### tengu_powerup_* (3)
`tengu_powerup_discovery_shown`, `tengu_powerup_lesson_completed`, `tengu_powerup_lesson_opened`

### tengu_propose_* (3)
`tengu_propose_goal`, `tengu_propose_skills`, `tengu_propose_skills_read_check`

### tengu_query_* (3)
`tengu_query_after_attachments`, `tengu_query_before_attachments`, `tengu_query_error`

### tengu_radiant_* (3)
`tengu_radiant_heron`, `tengu_radiant_island`, `tengu_radiant_teapot`

### tengu_reject_* (3)
`tengu_reject_feedback_mode_collapsed`, `tengu_reject_feedback_mode_entered`, `tengu_reject_submitted`

### tengu_repl_* (3)
`tengu_repl_bridge_dialog_kinds_declared`, `tengu_repl_diff_panel_shown`, `tengu_repl_hook_finished`

### tengu_sandbox_* (3)
`tengu_sandbox_late_symlink_grant_dropped`, `tengu_sandbox_scrub_removed_non_symlink`, `tengu_sandbox_scrub_spared_unreachable`

### tengu_scheduled_* (3)
`tengu_scheduled_task_expired`, `tengu_scheduled_task_fire`, `tengu_scheduled_task_missed`

### tengu_scroll_* (3)
`tengu_scroll_arrows_detected`, `tengu_scroll_speed_set`, `tengu_scroll_summary`

### tengu_send_* (3)
`tengu_send_file`, `tengu_send_file_received`, `tengu_send_user_file`

### tengu_served_* (3)
`tengu_served_settings_edit_refused`, `tengu_served_shell_settings_hold`, `tengu_served_unattended_consent`

### tengu_sessions_* (3)
`tengu_sessions_elevated_auth_disable_proactive_enrollment`, `tengu_sessions_elevated_auth_enforcement`, `tengu_sessions_elevated_auth_enforcement9`

### tengu_sharded_* (3)
`tengu_sharded_beacon`, `tengu_sharded_moonbeam`, `tengu_sharded_snowflake`

### tengu_slash_* (3)
`tengu_slash_command_forked`, `tengu_slash_command_unavailable`, `tengu_slash_link_clicked`

### tengu_smooth_* (3)
`tengu_smooth_chipmunk`, `tengu_smooth_forest`, `tengu_smooth_harbor`

### tengu_stream_* (3)
`tengu_stream_loop_exited_after_watchdog`, `tengu_stream_no_events`, `tengu_stream_watchdog_default_on`

### tengu_teal_* (3)
`tengu_teal_corbel`, `tengu_teal_corbel_finial`, `tengu_teal_corbel_newel`

### tengu_toasty_* (3)
`tengu_toasty_breeze`, `tengu_toasty_thimble`, `tengu_toasty_thimble_applied`

### tengu_tui_* (3)
`tengu_tui_command`, `tengu_tui_optout_reason`, `tengu_tui_refused`

### tengu_usage_* (3)
`tengu_usage_credits_admin_request_confirm_result`, `tengu_usage_credits_admin_request_confirm_shown`, `tengu_usage_overage_included_models`

### tengu_wise_* (3)
`tengu_wise_bear_copy`, `tengu_wise_comet`, `tengu_wise_kite`

### tengu_account_* (2)
`tengu_account_memory_hook_rewrite_denied`, `tengu_account_memory_spawned_write_refused`

### tengu_ant_* (2)
`tengu_ant_overly_broad_bash_detected`, `tengu_ant_yolo_equiv_strip_config`

### tengu_append_* (2)
`tengu_append_head_designator`, `tengu_append_head_render`

### tengu_assistant_* (2)
`tengu_assistant_output_harness_content`, `tengu_assistant_string_content_promoted`

### tengu_atomic_* (2)
`tengu_atomic_magpie`, `tengu_atomic_ocean`

### tengu_attach_* (2)
`tengu_attach_serve_link`, `tengu_attach_serve_resume`

### tengu_attempt_* (2)
`tengu_attempt_decision_mismatch`, `tengu_attempt_decision_shadow`

### tengu_autocompact_* (2)
`tengu_autocompact_command`, `tengu_autocompact_dialog_opened`

### tengu_autofix_* (2)
`tengu_autofix_pr_result`, `tengu_autofix_pr_started`

### tengu_autoupdate_* (2)
`tengu_autoupdate_channel_changed`, `tengu_autoupdate_enabled`

### tengu_ax_* (2)
`tengu_ax_screen_reader`, `tengu_ax_sr_arrow_nav`

### tengu_birch_* (2)
`tengu_birch_kettle`, `tengu_birch_lantern`

### tengu_bramble_* (2)
`tengu_bramble_lintel`, `tengu_bramble_lintel7`

### tengu_brook_* (2)
`tengu_brook_heron`, `tengu_brook_heron_applied`

### tengu_bubbly_* (2)
`tengu_bubbly_harbor`, `tengu_bubbly_meteor`

### tengu_buzzing_* (2)
`tengu_buzzing_lightning`, `tengu_buzzing_pike`

### tengu_bypass_* (2)
`tengu_bypass_permissions_mode_dialog_accept`, `tengu_bypass_permissions_mode_dialog_shown`

### tengu_byte_* (2)
`tengu_byte_stream_idle_timeout_ms`, `tengu_byte_watchdog_fired_late`

### tengu_c4e_* (2)
`tengu_c4e_slash_upsell`, `tengu_c4e_slash_upsell_shown`

### tengu_cache_* (2)
`tengu_cache_eviction_hint`, `tengu_cache_heartbeat_shadow`

### tengu_cc_* (2)
`tengu_cc_ce_migrate_notice_shown`, `tengu_cc_memory_tag_stripped`

### tengu_continue_* (2)
`tengu_continue`, `tengu_continue_print`

### tengu_conversation_* (2)
`tengu_conversation_forked`, `tengu_conversation_rewind`

### tengu_coordinator_* (2)
`tengu_coordinator_mode_switched`, `tengu_coordinator_panel`

### tengu_cosmic_* (2)
`tengu_cosmic_lake`, `tengu_cosmic_shore`

### tengu_cost_* (2)
`tengu_cost_threshold_acknowledged`, `tengu_cost_threshold_reached`

### tengu_cowork_* (2)
`tengu_cowork_auto_mode_include_allowed_write_mcp`, `tengu_cowork_chrome_automode_default`

### tengu_cozy_* (2)
`tengu_cozy_dusk`, `tengu_cozy_teapot`

### tengu_dialog_* (2)
`tengu_dialog_expiry_changed`, `tengu_dialog_waiting_in_transcript`

### tengu_disable_* (2)
`tengu_disable_live_host_context`, `tengu_disable_streaming_to_non_streaming_fallback`

### tengu_disk_* (2)
`tengu_disk_drain`, `tengu_disk_low`

### tengu_dreamy_* (2)
`tengu_dreamy_frost`, `tengu_dreamy_sundae`

### tengu_drifting_* (2)
`tengu_drifting_heron`, `tengu_drifting_reef`

### tengu_event_* (2)
`tengu_event_loop_stall`, `tengu_event_sampling_config`

### tengu_expressive_* (2)
`tengu_expressive_whistle`, `tengu_expressive_whistle_config`

### tengu_federated_* (2)
`tengu_federated_flask`, `tengu_federated_robin`

### tengu_fleet_* (2)
`tengu_fleet_nudge_state`, `tengu_fleet_past_sessions`

### tengu_flint_* (2)
`tengu_flint_harbor_prompt`, `tengu_flint_harbor_share`

### tengu_gb_* (2)
`tengu_gb_eval_authed_enable`, `tengu_gb_refresh_interval_minutes`

### tengu_hearth_* (2)
`tengu_hearth_member_relay_rows_enabled`, `tengu_hearth_resolved_rows`

### tengu_heron_* (2)
`tengu_heron_brook`, `tengu_heron_brook_applied`

### tengu_hidden_* (2)
`tengu_hidden_frog`, `tengu_hidden_volcano`

### tengu_history_* (2)
`tengu_history_picker_scope`, `tengu_history_picker_select`

### tengu_ide_* (2)
`tengu_ide_`, `tengu_ide_rc_auto_enable`

### tengu_inline_* (2)
`tengu_inline_tools_announced`, `tengu_inline_tools_refused_retry`

### tengu_jade_* (2)
`tengu_jade_anvil_4`, `tengu_jade_compass`

### tengu_jazzy_* (2)
`tengu_jazzy_goblet`, `tengu_jazzy_ripple`

### tengu_jolly_* (2)
`tengu_jolly_aurora`, `tengu_jolly_dewdrop`

### tengu_kestrel_* (2)
`tengu_kestrel_arch`, `tengu_kestrel_moor`

### tengu_lexical_* (2)
`tengu_lexical_crystal`, `tengu_lexical_glade`

### tengu_linen_* (2)
`tengu_linen_acorn`, `tengu_linen_orbit`

### tengu_lively_* (2)
`tengu_lively_beaver`, `tengu_lively_waffle`

### tengu_lsp_* (2)
`tengu_lsp_diagnostics_disabled`, `tengu_lsp_diagnostics_injected`

### tengu_malformed_* (2)
`tengu_malformed_tool_use_response`, `tengu_malformed_tool_use_retry_outcome`

### tengu_mellow_* (2)
`tengu_mellow_beacon`, `tengu_mellow_hollerith`

### tengu_misty_* (2)
`tengu_misty_anchor`, `tengu_misty_twilight`

### tengu_moonlit_* (2)
`tengu_moonlit_lagoon`, `tengu_moonlit_panda`

### tengu_nifty_* (2)
`tengu_nifty_finch`, `tengu_nifty_lemur`

### tengu_noble_* (2)
`tengu_noble_mountain`, `tengu_noble_snowflake`

### tengu_observer_* (2)
`tengu_observer_agents_enabled`, `tengu_observer_subagent_fanout`

### tengu_official_* (2)
`tengu_official_marketplace_auto_install`, `tengu_official_plugin_prompt_overrides`

### tengu_omelette_* (2)
`tengu_omelette_fouet`, `tengu_omelette_grant_watch`

### tengu_onyx_* (2)
`tengu_onyx_plover`, `tengu_onyx_sluice`

### tengu_paste_* (2)
`tengu_paste_image`, `tengu_paste_text`

### tengu_pdf_* (2)
`tengu_pdf_page_extraction`, `tengu_pdf_reference_attachment`

### tengu_permission_* (2)
`tengu_permission_request_escape`, `tengu_permission_request_option_selected`

### tengu_phantom_* (2)
`tengu_phantom_parent_hint`, `tengu_phantom_parent_write`

### tengu_prefix_* (2)
`tengu_prefix_break_hashes`, `tengu_prefix_ledger_notice`

### tengu_print_* (2)
`tengu_print_ceiling_stop_agents`, `tengu_print_model_override_adopted`

### tengu_purring_* (2)
`tengu_purring_pine`, `tengu_purring_yeti`

### tengu_quartz_* (2)
`tengu_quartz_pipit`, `tengu_quartz_thimble`

### tengu_quirky_* (2)
`tengu_quirky_shore`, `tengu_quirky_teacup`

### tengu_ranch_* (2)
`tengu_ranch_rc_link_shown`, `tengu_ranch_rc_shown`

### tengu_reflective_* (2)
`tengu_reflective_bee`, `tengu_reflective_wolf`

### tengu_reminder_* (2)
`tengu_reminder_fold_recorded`, `tengu_reminder_fold_replayed`

### tengu_ripgrep_* (2)
`tengu_ripgrep_availability`, `tengu_ripgrep_eagain_retry`

### tengu_rosy_* (2)
`tengu_rosy_donut`, `tengu_rosy_flute`

### tengu_safety_* (2)
`tengu_safety_check_dialog_auto_denied`, `tengu_safety_check_dialog_capped`

### tengu_saved_* (2)
`tengu_saved_model_successor_key`, `tengu_saved_model_successor_shown`

### tengu_sepia_* (2)
`tengu_sepia_cormorant`, `tengu_sepia_moth`

### tengu_sequential_* (2)
`tengu_sequential_cloud`, `tengu_sequential_puffin`

### tengu_serene_* (2)
`tengu_serene_teacup`, `tengu_serene_teapot`

### tengu_server_* (2)
`tengu_server_classifier_beta_rejected_retry`, `tengu_server_classifier_no_result_latched`

### tengu_set_* (2)
`tengu_set_model_launch_model_dropped`, `tengu_set_model_unrecognized`

### tengu_shimmying_* (2)
`tengu_shimmying_mochi`, `tengu_shimmying_stardust`

### tengu_show_* (2)
`tengu_show_message_timestamps_setting_changed`, `tengu_show_turn_duration_setting_changed`

### tengu_shutdown_* (2)
`tengu_shutdown_pending_state`, `tengu_shutdown_signal`

### tengu_signed_* (2)
`tengu_signed_cache_identity`, `tengu_signed_cache_shadow`

### tengu_sorted_* (2)
`tengu_sorted_otter`, `tengu_sorted_truffle`

### tengu_spinner_* (2)
`tengu_spinner_stall_cleared`, `tengu_spinner_stalled_ui`

### tengu_splendid_* (2)
`tengu_splendid_horizon`, `tengu_splendid_sutton`

### tengu_squishy_* (2)
`tengu_squishy_newt`, `tengu_squishy_spring`

### tengu_status_* (2)
`tengu_status_line_mount`, `tengu_status_line_result`

### tengu_swift_* (2)
`tengu_swift_lynx`, `tengu_swift_whistle`

### tengu_swirling_* (2)
`tengu_swirling_meteor`, `tengu_swirling_squid`

### tengu_teammate_* (2)
`tengu_teammate_mode_changed`, `tengu_teammate_transient_turn_failure`

### tengu_time_* (2)
`tengu_time_based_microcompact`, `tengu_time_format_setting_changed`

### tengu_timer_* (2)
`tengu_timer`, `tengu_timer_delay_clamped`

### tengu_tips_* (2)
`tengu_tips_mod`, `tengu_tips_setting_changed`

### tengu_toggle_* (2)
`tengu_toggle_todos`, `tengu_toggle_transcript`

### tengu_trust_* (2)
`tengu_trust_dialog_accept`, `tengu_trust_dialog_shown`

### tengu_uncaught_* (2)
`tengu_uncaught_exception`, `tengu_uncaught_exception_loop`

### tengu_unknown_* (2)
`tengu_unknown_command_suggestion`, `tengu_unknown_model_cost`

### tengu_vellum_* (2)
`tengu_vellum_anchor`, `tengu_vellum_siding`

### tengu_velvety_* (2)
`tengu_velvety_ripple`, `tengu_velvety_sprout`

### tengu_virtual_* (2)
`tengu_virtual_knuth`, `tengu_virtual_pancake`

### tengu_warm_* (2)
`tengu_warm_mochi`, `tengu_warm_sunrise`

### tengu_willow_* (2)
`tengu_willow_tern`, `tengu_willow_tern_applied`

### tengu_wobbly_* (2)
`tengu_wobbly_fern`, `tengu_wobbly_pinwheel`

### tengu_worker_* (2)
`tengu_worker_owner_rows_killswitch`, `tengu_worker_permission_mode_restore`

### tengu_write_* (2)
`tengu_write_claudemd`, `tengu_write_tool_not_read_hypothetical`

### tengu_zany_* (2)
`tengu_zany_flask`, `tengu_zany_pike`

### tengu_zippy_* (2)
`tengu_zippy_gosling`, `tengu_zippy_spindle`

### tengu_1m_* (1)
`tengu_1m_credits_clamp_activated`

### tengu_1p_* (1)
`tengu_1p_event_batch_config`

### tengu_agents_* (1)
`tengu_agents_md_mod`

### tengu_agentview_* (1)
`tengu_agentview_inherit_mode_demote`

### tengu_alder_* (1)
`tengu_alder_compass`

### tengu_alias_* (1)
`tengu_alias_migration`

### tengu_attachments_* (1)
`tengu_attachments`

### tengu_attention_* (1)
`tengu_attention_budget_cycle`

### tengu_auq_* (1)
`tengu_auq_park_interrupted_at_stream_close`

### tengu_aws_* (1)
`tengu_aws`

### tengu_bad_* (1)
`tengu_bad_survey_transcript_ask_config`

### tengu_began_* (1)
`tengu_began_setup`

### tengu_beta_* (1)
`tengu_beta_400_healed`

### tengu_bracken_* (1)
`tengu_bracken_sluice`

### tengu_brick_* (1)
`tengu_brick_follow`

### tengu_bright_* (1)
`tengu_bright_lake`

### tengu_brindle_* (1)
`tengu_brindle_causeway`

### tengu_brisk_* (1)
`tengu_brisk_meadow`

### tengu_builtin_* (1)
`tengu_builtin_mcp_toggle`

### tengu_canary_* (1)
`tengu_canary`

### tengu_canary3_* (1)
`tengu_canary3`

### tengu_cancel_* (1)
`tengu_cancel`

### tengu_cd_* (1)
`tengu_cd_command`

### tengu_chair_* (1)
`tengu_chair_sermon`

### tengu_cheerful_* (1)
`tengu_cheerful_horizon`

### tengu_cicada_* (1)
`tengu_cicada_nap_ms`

### tengu_claudemd_* (1)
`tengu_claudemd__initial_load`

### tengu_cleanup_* (1)
`tengu_cleanup_throttle_marker`

### tengu_clever_* (1)
`tengu_clever_orbit`

### tengu_cli_* (1)
`tengu_cli_flags`

### tengu_closed_* (1)
`tengu_closed_issue_notice_shown`

### tengu_cold_* (1)
`tengu_cold_resume_quota_action`

### tengu_compiled_* (1)
`tengu_compiled_acorn`

### tengu_composed_* (1)
`tengu_composed_quail`

### tengu_compressed_* (1)
`tengu_compressed_river`

### tengu_content_* (1)
`tengu_content_block_healed`

### tengu_copy_* (1)
`tengu_copy`

### tengu_coral_* (1)
`tengu_coral_anchor`

### tengu_crimson_* (1)
`tengu_crimson_vector`

### tengu_cross_* (1)
`tengu_cross_session_inbound_changed`

### tengu_cuddly_* (1)
`tengu_cuddly_willow`

### tengu_custom_* (1)
`tengu_custom_keybindings_loaded`

### tengu_dash_* (1)
`tengu_dash_flame`

### tengu_dazzling_* (1)
`tengu_dazzling_garden`

### tengu_default_* (1)
`tengu_default_view_setting_changed`

### tengu_delegated_* (1)
`tengu_delegated_quail`

### tengu_delightful_* (1)
`tengu_delightful_goblet`

### tengu_desktop_* (1)
`tengu_desktop_upsell`

### tengu_destructive_* (1)
`tengu_destructive_command_warning`

### tengu_dialoghost_* (1)
`tengu_dialoghost_suppressed`

### tengu_diff_* (1)
`tengu_diff_tool_changed`

### tengu_dispatch_* (1)
`tengu_dispatch_header_fallback`

### tengu_doctor_* (1)
`tengu_doctor_command`

### tengu_doorbell_* (1)
`tengu_doorbell_agave`

### tengu_drift_* (1)
`tengu_drift_lantern`

### tengu_dunwich_* (1)
`tengu_dunwich_bell`

### tengu_duplicate_* (1)
`tengu_duplicate_tool_use_id`

### tengu_dynamic_* (1)
`tengu_dynamic_skills_changed`

### tengu_eager_* (1)
`tengu_eager_pillow`

### tengu_editor_* (1)
`tengu_editor_mode_changed`

### tengu_ember_* (1)
`tengu_ember_latch`

### tengu_encapsulated_* (1)
`tengu_encapsulated_pebble`

### tengu_end_* (1)
`tengu_end_conversation_tool_call`

### tengu_environment_* (1)
`tengu_environment_directory_change`

### tengu_ethereal_* (1)
`tengu_ethereal_mist`

### tengu_eventual_* (1)
`tengu_eventual_haven`

### tengu_fable5_* (1)
`tengu_fable5_to_fable_alias_migration`

### tengu_fabricated_* (1)
`tengu_fabricated_turn_candidate`

### tengu_fallow_* (1)
`tengu_fallow_plover`

### tengu_fennel_* (1)
`tengu_fennel_godwit`

### tengu_fern_* (1)
`tengu_fern_plover`

### tengu_fgts_* (1)
`tengu_fgts`

### tengu_fine_* (1)
`tengu_fine_survey_transcript_ask_config`

### tengu_fixed_* (1)
`tengu_fixed_empty_assistant_content`

### tengu_flicker_* (1)
`tengu_flicker`

### tengu_flickering_* (1)
`tengu_flickering_rain`

### tengu_foamy_* (1)
`tengu_foamy_spring`

### tengu_forked_* (1)
`tengu_forked_agent_default_turns_exceeded`

### tengu_fotw_* (1)
`tengu_fotw_nudge_shown`

### tengu_fresh_* (1)
`tengu_fresh_heron`

### tengu_frond_* (1)
`tengu_frond_boric`

### tengu_functional_* (1)
`tengu_functional_llama`

### tengu_gable_* (1)
`tengu_gable_onyx_sluice`

### tengu_gcp_* (1)
`tengu_gcp`

### tengu_gh_* (1)
`tengu_gh_pr_status_auth_state`

### tengu_giggly_* (1)
`tengu_giggly_dragonfly`

### tengu_glimmering_* (1)
`tengu_glimmering_glade`

### tengu_glowing_* (1)
`tengu_glowing_orbit`

### tengu_golden_* (1)
`tengu_golden_popcorn`

### tengu_good_* (1)
`tengu_good_survey_transcript_ask_config`

### tengu_goofy_* (1)
`tengu_goofy_jellyfish`

### tengu_gravel_* (1)
`tengu_gravel_chorus`

### tengu_greedy_* (1)
`tengu_greedy_crane`

### tengu_groovy_* (1)
`tengu_groovy_eclipse`

### tengu_gypsum_* (1)
`tengu_gypsum_kite`

### tengu_harmonic_* (1)
`tengu_harmonic_cook`

### tengu_hashed_* (1)
`tengu_hashed_lark`

### tengu_hawthorn_* (1)
`tengu_hawthorn_steeple`

### tengu_haze_* (1)
`tengu_haze_glass`

### tengu_hazy_* (1)
`tengu_hazy_nova`

### tengu_heap_* (1)
`tengu_heap_dump`

### tengu_help_* (1)
`tengu_help_toggled`

### tengu_hipaa_* (1)
`tengu_hipaa_history_retention_prune`

### tengu_hooks_* (1)
`tengu_hooks_command`

### tengu_hover_* (1)
`tengu_hover_rest`

### tengu_human_* (1)
`tengu_human_origin_presumed`

### tengu_immediate_* (1)
`tengu_immediate_command_executed`

### tengu_immutable_* (1)
`tengu_immutable_tide`

### tengu_importi_* (1)
`tengu_importi`

### tengu_indexed_* (1)
`tengu_indexed_corbato`

### tengu_init_* (1)
`tengu_init`

### tengu_inject_* (1)
`tengu_inject_control_response_unknown_id`

### tengu_insights_* (1)
`tengu_insights_auto_mode_recommendation`

### tengu_instruction_* (1)
`tengu_instruction_files_from_plugins`

### tengu_iterative_* (1)
`tengu_iterative_falcon`

### tengu_jediterm_* (1)
`tengu_jediterm_scroll_bug_detected`

### tengu_jiggly_* (1)
`tengu_jiggly_mochi`

### tengu_keen_* (1)
`tengu_keen_lantern`

### tengu_kept_* (1)
`tengu_kept_reminder_seeded`

### tengu_known_* (1)
`tengu_known_marketplaces_fallback_write`

### tengu_language_* (1)
`tengu_language_changed`

### tengu_laptop_* (1)
`tengu_laptop_memory_context_wait`

### tengu_legacy_* (1)
`tengu_legacy_opus_migration`

### tengu_level_* (1)
`tengu_level_wren`

### tengu_lilac_* (1)
`tengu_lilac_loom`

### tengu_linear_* (1)
`tengu_linear_brook`

### tengu_linked_* (1)
`tengu_linked_clover`

### tengu_live_* (1)
`tengu_live_model_switch`

### tengu_log_* (1)
`tengu_log_datadog_events`

### tengu_login_* (1)
`tengu_login_from_refresh_token`

### tengu_lone_* (1)
`tengu_lone_surrogate_sanitized`

### tengu_loops_* (1)
`tengu_loops_command`

### tengu_lovely_* (1)
`tengu_lovely_umbrella`

### tengu_lucid_* (1)
`tengu_lucid_anchor`

### tengu_luminous_* (1)
`tengu_luminous_seal`

### tengu_magical_* (1)
`tengu_magical_pixel`

### tengu_malort_* (1)
`tengu_malort_pedway`

### tengu_marble_* (1)
`tengu_marble_heron`

### tengu_marbled_* (1)
`tengu_marbled_teal`

### tengu_marlin_* (1)
`tengu_marlin_porch`

### tengu_melodic_* (1)
`tengu_melodic_wolf`

### tengu_mem_* (1)
`tengu_mem_push_delete_mode`

### tengu_mermaid_* (1)
`tengu_mermaid_mod`

### tengu_merry_* (1)
`tengu_merry_popcorn`

### tengu_mid_* (1)
`tengu_mid_conv_system_fallback_retry`

### tengu_mill_* (1)
`tengu_mill_orange`

### tengu_mint_* (1)
`tengu_mint_lanes`

### tengu_mode_* (1)
`tengu_mode_cycle`

### tengu_modular_* (1)
`tengu_modular_mochi`

### tengu_moss_* (1)
`tengu_moss_anchor`

### tengu_moth_* (1)
`tengu_moth_copse`

### tengu_nankeen_* (1)
`tengu_nankeen_kestrel`

### tengu_neapolitan_* (1)
`tengu_neapolitan`

### tengu_newer_* (1)
`tengu_newer_model_suggestion`

### tengu_node_* (1)
`tengu_node_warning`

### tengu_non_* (1)
`tengu_non_deferrable_builtins`

### tengu_nonblocking_* (1)
`tengu_nonblocking_stdout`

### tengu_normalizer_* (1)
`tengu_normalizer_retained_output_check_failed`

### tengu_notification_* (1)
`tengu_notification_method_used`

### tengu_off_* (1)
`tengu_off_switch_query`

### tengu_on_* (1)
`tengu_on_branch_default_guard_observe`

### tengu_onboarding_* (1)
`tengu_onboarding_step`

### tengu_opal_* (1)
`tengu_opal_circuit`

### tengu_open_* (1)
`tengu_open_agents_via_left`

### tengu_opus_* (1)
`tengu_opus_to_opus1m_migration`

### tengu_orford_* (1)
`tengu_orford_ness`

### tengu_osier_* (1)
`tengu_osier_pylon_trace`

### tengu_otel_* (1)
`tengu_otel_headers_helper_failed`

### tengu_output_* (1)
`tengu_output_style_changed`

### tengu_paper_* (1)
`tengu_paper_halyard`

### tengu_parallel_* (1)
`tengu_parallel_trinket`

### tengu_parsed_* (1)
`tengu_parsed_willow`

### tengu_passport_* (1)
`tengu_passport_quail`

### tengu_pasted_* (1)
`tengu_pasted_image_resize_attempt`

### tengu_peaceful_* (1)
`tengu_peaceful_leaf`

### tengu_pencil_* (1)
`tengu_pencil_farmer`

### tengu_pending_* (1)
`tengu_pending_action_republished`

### tengu_penguins_* (1)
`tengu_penguins_off`

### tengu_per_* (1)
`tengu_per_turn_effort`

### tengu_persistence_* (1)
`tengu_persistence_suppressed`

### tengu_personal_* (1)
`tengu_personal_mem_sync_started`

### tengu_plaid_* (1)
`tengu_plaid_harbor`

### tengu_plum_* (1)
`tengu_plum_vx3`

### tengu_poll_* (1)
`tengu_poll_call_end`

### tengu_prefill_* (1)
`tengu_prefill_boundary_mismatch`

### tengu_preflight_* (1)
`tengu_preflight_check_failed`

### tengu_proud_* (1)
`tengu_proud_clover`

### tengu_ptc_* (1)
`tengu_ptc_enabled`

### tengu_ptl_* (1)
`tengu_ptl_surfaced_to_user`

### tengu_quick_* (1)
`tengu_quick_heron`

### tengu_quizzical_* (1)
`tengu_quizzical_thimble`

### tengu_read_* (1)
`tengu_read_dedup_killswitch`

### tengu_record_* (1)
`tengu_record_created_pr_to_ccr`

### tengu_recorded_* (1)
`tengu_recorded_tool_option_unavailable`

### tengu_reduce_* (1)
`tengu_reduce_motion_setting_changed`

### tengu_reinit_* (1)
`tengu_reinit_pending_redelivery`

### tengu_relink_* (1)
`tengu_relink_walk_broken`

### tengu_reload_* (1)
`tengu_reload_plugins_cache_impact`

### tengu_rename_* (1)
`tengu_rename_full_session_fork`

### tengu_render_* (1)
`tengu_render_glyph_cardinality`

### tengu_reorder_* (1)
`tengu_reorder_tool_uses_skipped_for_thinking`

### tengu_repair_* (1)
`tengu_repair_double_escaped_unicode`

### tengu_reset_* (1)
`tengu_reset_pro_to_opus_default`

### tengu_respect_* (1)
`tengu_respect_gitignore_setting_changed`

### tengu_retention_* (1)
`tengu_retention_sweep`

### tengu_return_* (1)
`tengu_return_to_session`

### tengu_run_* (1)
`tengu_run_hook`

### tengu_russet_* (1)
`tengu_russet_pergola`

### tengu_saddle_* (1)
`tengu_saddle_lantern`

### tengu_sage_* (1)
`tengu_sage_compass2`

### tengu_salt_* (1)
`tengu_salt_marsh`

### tengu_satchel_* (1)
`tengu_satchel_banjo`

### tengu_scratch_* (1)
`tengu_scratch`

### tengu_sedge_* (1)
`tengu_sedge_lantern_config`

### tengu_select_* (1)
`tengu_select_stray_click_dropped`

### tengu_shimmering_* (1)
`tengu_shimmering_cherny`

### tengu_shining_* (1)
`tengu_shining_fractals`

### tengu_shiny_* (1)
`tengu_shiny_stardust`

### tengu_silent_* (1)
`tengu_silent_harbor`

### tengu_silk_* (1)
`tengu_silk_hinge`

### tengu_silly_* (1)
`tengu_silly_waterfall`

### tengu_single_* (1)
`tengu_single_word_prompt`

### tengu_sl_* (1)
`tengu_sl_gate_config`

### tengu_soft_* (1)
`tengu_soft_slate_nudge`

### tengu_sonnet45_* (1)
`tengu_sonnet45_to_46_migration`

### tengu_spare_* (1)
`tengu_spare_claimed`

### tengu_spatial_* (1)
`tengu_spatial_focus_nav`

### tengu_spicy_* (1)
`tengu_spicy_blossom`

### tengu_sprightly_* (1)
`tengu_sprightly_lagoon`

### tengu_stacked_* (1)
`tengu_stacked_slash_commands`

### tengu_stage_* (1)
`tengu_stage_file_completed`

### tengu_starry_* (1)
`tengu_starry_locket`

### tengu_started_* (1)
`tengu_started`

### tengu_static_* (1)
`tengu_static_title_under_mux`

### tengu_stdin_* (1)
`tengu_stdin_interactive`

### tengu_stdout_* (1)
`tengu_stdout_backpressure`

### tengu_stellar_* (1)
`tengu_stellar_drift`

### tengu_streamed_* (1)
`tengu_streamed_thimble`

### tengu_strict_* (1)
`tengu_strict_prefix_lock_400_surfaced`

### tengu_sunny_* (1)
`tengu_sunny_locket`

### tengu_supported_* (1)
`tengu_supported_dialog_kinds_restored`

### tengu_surface_* (1)
`tengu_surface_failed_mcp_servers`

### tengu_switch_* (1)
`tengu_switch_to_subscription_notice_shown`

### tengu_sync_* (1)
`tengu_sync_plugin_install_timeout`

### tengu_synchronous_* (1)
`tengu_synchronous_bunny`

### tengu_synthetic_* (1)
`tengu_synthetic_fog`

### tengu_tab_* (1)
`tengu_tab_read_sep`

### tengu_thistle_* (1)
`tengu_thistle_grebe`

### tengu_thrifty_* (1)
`tengu_thrifty_sonic`

### tengu_ticklish_* (1)
`tengu_ticklish_whisper`

### tengu_tip_* (1)
`tengu_tip_shown`

### tengu_tombstone_* (1)
`tengu_tombstone_persisted_removal`

### tengu_tools_* (1)
`tengu_tools_exclusion_killswitch`

### tengu_trace_* (1)
`tengu_trace_lantern`

### tengu_tree_* (1)
`tengu_tree_sitter_parse_abort`

### tengu_truncated_* (1)
`tengu_truncated_response_recovery`

### tengu_tty_* (1)
`tengu_tty_stream_error`

### tengu_turtle_* (1)
`tengu_turtle_carbon`

### tengu_tussock_* (1)
`tengu_tussock_oriole`

### tengu_twinkly_* (1)
`tengu_twinkly_prism`

### tengu_typed_* (1)
`tengu_typed_koala`

### tengu_uds_* (1)
`tengu_uds_startup_bind`

### tengu_ultra_* (1)
`tengu_ultra_effort`

### tengu_ultrathink_* (1)
`tengu_ultrathink`

### tengu_unary_* (1)
`tengu_unary_event`

### tengu_unclean_* (1)
`tengu_unclean_exit`

### tengu_uncompilable_* (1)
`tengu_uncompilable_ignore_pattern`

### tengu_unexpected_* (1)
`tengu_unexpected_tool_result`

### tengu_unhandled_* (1)
`tengu_unhandled_rejection`

### tengu_unified_* (1)
`tengu_unified_waterfall`

### tengu_valiant_* (1)
`tengu_valiant_rain`

### tengu_validated_* (1)
`tengu_validated_clover`

### tengu_vast_* (1)
`tengu_vast_tulip`

### tengu_verified_* (1)
`tengu_verified_vs_assumed`

### tengu_watchdog_* (1)
`tengu_watchdog_skip_nonstreaming_fallback`

### tengu_watched_* (1)
`tengu_watched_file_compression_failed`

### tengu_webfetch_* (1)
`tengu_webfetch_deadline_ms`

### tengu_whimsical_* (1)
`tengu_whimsical_elephant`

### tengu_wild_* (1)
`tengu_wild_tome`

### tengu_windows_* (1)
`tengu_windows_credman`

### tengu_witty_* (1)
`tengu_witty_wand`

### tengu_wondrous_* (1)
`tengu_wondrous_acorn`

### tengu_woolly_* (1)
`tengu_woolly_owl`

### tengu_workflows_* (1)
`tengu_workflows_enabled`

### tengu_woven_* (1)
`tengu_woven_harbor`

### tengu_xterm_* (1)
`tengu_xterm_atlas_reset`

### tengu_zinc_* (1)
`tengu_zinc_harbor`
