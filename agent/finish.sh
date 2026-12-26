#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
exec 9>.agent-cli/lock
flock -n 9 || { echo "Установка уже запущена." >&2; exit 2; }
if [[ ! -f .agent-cli/prepared || "$(cat .agent-cli/prepared)" != "$(git rev-parse HEAD)" ]] ||
   ! git diff --quiet HEAD -- .; then
  echo "Копия изменилась. Для новой установки выберите другой FESTIVAL_INSTALL_DIR." >&2
  exit 2
fi
export PATH="$PWD/.agent-cli/bin:$PATH"
# Изоляция настроек и истории OpenCode от пользовательского профиля.
export XDG_CONFIG_HOME="$PWD/.opencode-runtime/config"
export XDG_DATA_HOME="$PWD/.opencode-runtime/data"
export XDG_STATE_HOME="$PWD/.opencode-runtime/state"
export XDG_CACHE_HOME="$PWD/.opencode-runtime/cache"
opencode --version
timeout 900 bash agent/generate.sh || {
  status=$?
  if [[ "$status" == 124 ]]; then
    echo "OpenCode не завершил генерацию за 15 минут." >&2
  fi
  echo "Повтор из исходной папки: bash install.sh --resume" >&2
  exit "$status"
}
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python app.py --demo
rm -f .agent-cli/prepared
exec 9>&-
exec .venv/bin/python app.py --port "${FESTIVAL_PORT:-8000}"
