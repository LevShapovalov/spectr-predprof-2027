"""Извлекает четыре исходника из текстового ответа OpenCode."""

import re
import sys
from pathlib import Path

FILES = {
    "conflicts.py", "demo_data.py", "templates/schedule.html", "templates/unplaced.html",
}
BLOCK = re.compile(
    r"^<<<FILE ([^>\n]+)>>>[ \t]*\n(.*?)^<<<END FILE>>>[ \t]*$",
    re.MULTILINE | re.DOTALL,
)


def collect(response_path, expected):
    response = response_path.read_text(encoding="utf-8")
    response = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", response)
    blocks = BLOCK.findall(response)
    files = dict(blocks)
    if not expected or not expected <= FILES:
        raise ValueError("Неизвестный набор запрошенных файлов.")
    if len(blocks) != len(expected) or files.keys() != expected:
        found = ", ".join(sorted(files.keys() & FILES)) or "ни одного"
        raise ValueError(f"Найдены файлы: {found}. Размер ответа: {len(response)} символов.")

    for path, contents in files.items():
        if contents.lstrip().startswith("```"):
            lines = contents.strip().splitlines()
            if lines[-1] == "```":
                contents = "\n".join(lines[1:-1])
        contents = contents.strip() + "\n"
        if not contents.strip():
            raise ValueError(f"Пустой файл: {path}")
        if path.endswith(".py"):
            compile(contents, path, "exec")
        files[path] = contents
    for path, contents in files.items():
        Path(path).write_text(contents, encoding="utf-8")
    print("OpenCode подготовил " + ", ".join(sorted(expected)) + ".")


if __name__ == "__main__":
    try:
        collect(Path(sys.argv[1]), set(sys.argv[2:]))
    except (ValueError, SyntaxError) as error:
        raise SystemExit(f"Ответ OpenCode не прошёл проверку: {error}")
