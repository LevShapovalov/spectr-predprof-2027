"""Загрузка демонстрационного набора в пустую базу фестиваля."""

import json
from pathlib import Path

DEMO_DAY = "2027-06-12"
FIXTURES = Path(__file__).resolve().parent / "agent" / "fixtures.json"


def seed(db, password_hash, days=DEMO_DAY):
    if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        raise ValueError("Демонстрационные данные загружаются только в пустую базу")
    data = json.loads(FIXTURES.read_text(encoding="utf-8"))
    for table in ("users", "rooms", "kits", "protocols", "events"):
        rows = data[table]
        placeholders = ", ".join("?" for _ in rows[0])
        values = [
            [value.format(day=days, password_hash=password_hash) if isinstance(value, str)
             else value for value in row]
            for row in rows
        ]
        db.executemany(f"INSERT INTO {table} VALUES ({placeholders})", values)
