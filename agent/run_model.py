"""Останавливает повторы CLI при явном отказе из-за лимита бесплатной модели."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def run():
    # В каждом запросе читаем только его журнал, без истории предыдущих запусков.
    with TemporaryDirectory(prefix="spectr-data-") as data:
        log = Path(data) / "opencode/log/opencode.log"
        env = dict(os.environ, XDG_DATA_HOME=data)
        command = ["opencode", "run", "--pure", "--agent", "spectr-writer",
                   "--model", sys.argv[1], sys.argv[2]]
        with subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL) as process:
            while True:
                try:
                    status = process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    status = None
                try:
                    quota = b"Free usage limit reached" in log.read_bytes()
                except FileNotFoundError:
                    quota = False
                if quota:
                    if status is None:
                        process.terminate()
                        try:
                            process.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            process.kill()
                    print("OpenCode сообщил об исчерпании бесплатного лимита. "
                          "Дождитесь его восстановления.", file=sys.stderr)
                    return 2
                if status is not None:
                    return status


if __name__ == "__main__":
    sys.exit(run())
