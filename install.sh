#!/usr/bin/env bash
# Запуск из клона или через ./install.sh https://host/team/spectr.git.
set -euo pipefail
prepare_only=false
if [[ "${1:-}" == "--prepare-only" ]]; then
  prepare_only=true
  shift
fi
if (( $# > 1 )); then
  echo "Использование: ./install.sh [--prepare-only] [URL_РЕПОЗИТОРИЯ]" >&2
  exit 2
fi
source_dir="$(cd "$(dirname "$0")" && pwd)"
target="${FESTIVAL_INSTALL_DIR:-$PWD/spectr-install}"
if [[ -e "$target" ]]; then
  echo "Папка уже существует: $target. Выберите новую через FESTIVAL_INSTALL_DIR." >&2
  exit 2
fi
case "$(uname -m)" in
  aarch64|arm64)
    asset=opencode-linux-arm64.tar.gz
    checksum=5b68c1f4c5e75b4134e664cc8f36d634d64208d4fcfe5bcf3b48bab699c2dbac ;;
  x86_64)
    asset=opencode-linux-x64-baseline.tar.gz
    checksum=8443113b3f3dfebf8b0fa91c4377e5519a62b9231732d9344a5df001e4a852b3 ;;
  *) echo "Поддерживаются Linux x86_64 и ARM64." >&2; exit 2 ;;
esac
package_manager=apt
if sudo -n -l /usr/bin/apt-get >/dev/null 2>&1; then
  package_manager=apt-get
fi
sudo "$package_manager" -q update
sudo "$package_manager" -qy install --no-install-recommends ca-certificates curl git python3 python3-venv
repo="${1:-$(git -C "$source_dir" remote get-url origin 2>/dev/null || true)}"
git clone -- "${repo:-https://github.com/LevShapovalov/spectr-predprof-2027.git}" "$target"
cd "$target"
python3 -m venv .venv
.venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
mkdir -p .agent-cli/bin
archive="$(mktemp "$PWD/.agent-cli/opencode.XXXXXXXX")"
trap 'rm -f -- "$archive"' EXIT
curl --fail --silent --show-error --location --retry 2 --max-time 150 \
  "https://github.com/anomalyco/opencode/releases/download/v1.19.6/$asset" \
  --output "$archive"
printf '%s  %s\n' "$checksum" "$archive" | sha256sum --check --status
tar -xOzf "$archive" opencode > .agent-cli/bin/opencode
chmod 0755 .agent-cli/bin/opencode
rm -f -- "$archive"
trap - EXIT
export PATH="$PWD/.agent-cli/bin:$PATH"
# Изоляция настроек и истории OpenCode от пользовательского профиля.
export XDG_CONFIG_HOME="$PWD/.opencode-runtime/config"
export XDG_DATA_HOME="$PWD/.opencode-runtime/data"
export XDG_STATE_HOME="$PWD/.opencode-runtime/state"
export XDG_CACHE_HOME="$PWD/.opencode-runtime/cache"
opencode --version
if [[ "$prepare_only" == true ]]; then
  .venv/bin/python -m unittest discover -s tests -v
  echo "Подготовка проверена. Исходники: $PWD"
  exit 0
fi
timeout 900 bash agent/generate.sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python app.py --demo
exec .venv/bin/python app.py --port "${FESTIVAL_PORT:-8000}"
