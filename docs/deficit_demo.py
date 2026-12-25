"""Создаёт демонстрационную базу для проверки дефицита ресурсов."""

import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app
from benchmark import dataset


def create_deficit_demo(path, secret=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(exist_ok=False)
    app = create_app(path, secret)
    app.add_organizer("organizer@example.test", "Организатор", "Festival-demo-27")
    events, rooms, kits, _ = dataset(4, scarce=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executemany(
            "INSERT INTO rooms(id,name,capacity,lab,opens,closes) VALUES(?, ?, ?, ?, ?, ?)",
            [(room["id"], "Лаборатория", room["capacity"], room["lab"],
              room["opens"], room["closes"]) for room in rooms],
        )
        db.executemany(
            "INSERT INTO kits(id,name,opens,closes) VALUES(?, ?, ?, ?)",
            [(kit["id"], "Комплект для опытов", kit["opens"], kit["closes"])
             for kit in kits.values()],
        )
        db.execute("INSERT INTO protocols VALUES(1, 'Оптика', 'Проверить фильтры', 1)")
        db.executemany(
            """INSERT INTO events(id,title,description,day,duration,seats,kind,protocol_id,kit_id,status)
               VALUES(?, ?, 'Практикум по оптике', ?, ?, ?, ?, ?, ?, 'draft')""",
            [(event["id"], f"Опыт с оптикой {event['id']}", event["day"], event["duration"],
              event["seats"], event["kind"], event["protocol_id"], event["kit_id"])
             for event in events],
        )
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Подготовить чистую базу с дефицитом ресурсов")
    parser.add_argument("database", type=Path, help="путь к новой SQLite-базе")
    args = parser.parse_args()
    try:
        create_deficit_demo(args.database)
    except FileExistsError:
        parser.error("Файл базы уже существует. Укажите новый путь.")
    print(f"База готова: {args.database}")
