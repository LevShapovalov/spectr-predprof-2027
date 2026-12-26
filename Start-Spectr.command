#!/bin/bash
# Локальная репетиция в отдельной базе. Работает из Finder и из терминала.
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -x .venv/bin/python ]]; then
  if ! python3 -c 'import sys; sys.exit(sys.version_info < (3,10))'; then
    echo "Для запуска нужен Python 3.10 или новее. Загрузка: https://www.python.org/downloads/"
    exit 1
  fi
  python3 -m venv .venv
fi
if ! .venv/bin/python -c 'from flask import Flask; from waitress import create_server' 2>/dev/null; then
  echo "Устанавливаю зависимости для первого запуска…"
  .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
fi

exec .venv/bin/python -u - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
import webbrowser

from waitress import create_server
from app import create_app

with TemporaryDirectory(prefix="spectr-demo-") as directory:
    app = create_app(Path(directory) / "festival.db")
    app.seed_demo()
    server = create_server(app, host="127.0.0.1", port=0, max_request_body_size=65536)
    address = f"http://127.0.0.1:{server.effective_port}/"
    print(f"Спектр · {address}")
    print("Организатор   organizer@example.test")
    print("Посетитель    visitor@example.test")
    print("Общий пароль  Festival-demo-27")
    print("Демобаза временная. Оставьте окно открытым. Для остановки нажмите Ctrl+C.")
    try:
        webbrowser.open(address)
        server.run()
    finally:
        server.close()
PY
