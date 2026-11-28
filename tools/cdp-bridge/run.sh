#!/usr/bin/env bash
# CDP Bridge を起動する。websockets は uvx で持ってくる(環境を汚さない)。
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd)"
exec uvx --with websockets --from websockets python "$here/bridge.py" "$@"
