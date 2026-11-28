"""設定の探索と読み込み。インストール後どこから呼んでも同じに効くよう、
モジュール相対の config.json には依存しない。

設定ファイルの探索順(最初に見つかった1つを読む):
  1. $WEBSEARCH_CONFIG
  2. $XDG_CONFIG_HOME/websearch/config.json(既定 ~/.config/websearch/config.json)
  3. ./websearch.config.json(カレントディレクトリ、プロジェクト固有)
値の優先順:
  環境変数 > 設定ファイル > ~/.aggressor/searxng.conf(URL のみ・レガシ) > 組み込み既定
"""
import json
import os
import sys
from pathlib import Path

DEFAULTS = {
    "searxng_url": "http://127.0.0.1:8484",
    "mode": "json",                 # json(~1s) | browser(cloak headless)
    "timeout": 15,
    "max_results": 5,
    "safesearch": 0,                # 0 off / 1 moderate / 2 strict
    "default_engines": [],          # [] = SearXNG 既定エンジン全部
    "default_categories": [],
    "meta_engines": ["google", "bing", "duckduckgo", "brave",
                     "startpage", "qwant", "wikipedia"],
    "user_agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120 Safari/537.36"),
    "cloakbrowser_trace": "~/.claude/skills/webtrace/scripts/trace.mjs",
    # リーダー抽出器(Readability+Turndown, browser 不要)。無ければ pure-Python にフォールバック
    "reader_mjs": "~/.config/websearch/extract/extract.mjs",
    # ローカル LLM rerank(Ollama 埋め込み)。--rerank で有効化
    "ollama_url": "http://127.0.0.1:11434",
    "rerank_model": "embeddinggemma",
    "rerank": False,
}

# 環境変数で個別上書きできるキー(その場の最優先)
_ENV_OVERRIDES = (
    ("searxng_url", "SEARXNG_URL"),
    ("mode", "WEBSEARCH_SEARXNG_MODE"),
    ("timeout", "WEBSEARCH_TIMEOUT"),
    ("user_agent", "WEBSEARCH_UA"),
    ("ollama_url", "OLLAMA_URL"),
    ("rerank_model", "WEBSEARCH_RERANK_MODEL"),
)


def config_home() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "websearch"


def config_file() -> Path:
    """読み込む設定ファイルのパス(存在しなくても候補を返す)。"""
    env = os.environ.get("WEBSEARCH_CONFIG")
    if env:
        return Path(env).expanduser()
    xdg = config_home() / "config.json"
    if xdg.is_file():
        return xdg
    local = Path.cwd() / "websearch.config.json"
    if local.is_file():
        return local
    return xdg  # 既定の置き場所(未作成でもここを指す)


def load() -> dict:
    cfg = dict(DEFAULTS)
    path = config_file()
    if path.is_file():
        try:
            data = json.loads(path.read_text())
            cfg.update({k: v for k, v in data.items() if k in DEFAULTS})
        except Exception as e:
            sys.stderr.write(f"[websearch] config {path} ignored: {e}\n")
    # レガシ: ~/.aggressor/searxng.conf は URL だけ(pentest と共有)
    legacy = Path.home() / ".aggressor" / "searxng.conf"
    if cfg["searxng_url"] == DEFAULTS["searxng_url"] and legacy.is_file():
        v = legacy.read_text().strip()
        if v:
            cfg["searxng_url"] = v
    # 環境変数が最優先
    for key, env in _ENV_OVERRIDES:
        v = os.environ.get(env)
        if v:
            cfg[key] = v
    if not os.environ.get("SEARXNG_URL") and os.environ.get("AGGRESSOR_SEARXNG_URL"):
        cfg["searxng_url"] = os.environ["AGGRESSOR_SEARXNG_URL"]
    # 正規化
    cfg["searxng_url"] = str(cfg["searxng_url"]).rstrip("/")
    cfg["mode"] = str(cfg["mode"]).lower()
    cfg["timeout"] = float(cfg["timeout"])
    cfg["max_results"] = int(cfg["max_results"])
    cfg["safesearch"] = int(cfg["safesearch"])
    cfg["cloakbrowser_trace"] = str(Path(cfg["cloakbrowser_trace"]).expanduser())
    cfg["reader_mjs"] = str(Path(cfg["reader_mjs"]).expanduser())
    cfg["ollama_url"] = str(cfg["ollama_url"]).rstrip("/")
    cfg["rerank"] = str(cfg["rerank"]).lower() in ("1", "true", "yes", "on") \
        if not isinstance(cfg["rerank"], bool) else cfg["rerank"]
    return cfg


CONFIG = load()
