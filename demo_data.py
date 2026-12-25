"""Демонстрационный набор для чистой базы. Все учётные записи вымышлены."""

DEMO_DAY = "2027-06-12"


def seed(db, password_hash, days=DEMO_DAY):
    if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        raise ValueError("Демонстрационные данные загружаются только в пустую базу")
    db.executemany(
        "INSERT INTO users(email, name, password_hash, role) VALUES (?, ?, ?, ?)",
        [
            ("organizer@example.test", "Организатор", password_hash, "organizer"),
            ("visitor@example.test", "Посетитель", password_hash, "visitor"),
        ],
    )
    opens, closes = days + "T09:00", days + "T18:00"
    db.executemany("INSERT INTO rooms VALUES (?, ?, ?, ?, ?, ?)", [
        (1, "Большой зал", 120, 0, opens, closes),
        (2, "Лаборатория света", 24, 1, opens, closes),
        (3, "Малый лекторий", 36, 0, opens, closes),
    ])
    db.executemany("INSERT INTO kits VALUES (?, ?, ?, ?)", [
        (1, "Набор оптики", opens, closes), (2, "Набор микроскопии", opens, closes),
    ])
    db.executemany("INSERT INTO protocols VALUES (?, ?, ?, ?)", [
        (1, "Оптика", "Установить призмы и провести инструктаж перед практикумом.", 1),
        (2, "Микроскопия", "Подготовить готовые микропрепараты и проверить приборы.", 1),
        (3, "Опыт с поляризацией", "Проверить фильтры перед допуском участников.", 0),
    ])
    db.executemany("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        (1, "Куда исчезает свет?", "Лекция о поглощении света и цвете материалов.",
         days, 45, 75, "talk", None, None, "scheduled", 1, days + "T10:00"),
        (2, "Лаборатория цвета", "Разложим белый свет и соберём спектр своими руками.",
         days, 60, 24, "lab", 1, 1, "scheduled", 2, days + "T10:30"),
        (3, "Как слышит город", "Разберёмся, как акустика меняет городские пространства.",
         days, 45, 30, "talk", None, None, "scheduled", 3, days + "T11:00"),
        (4, "Микромир в деталях", "Рассмотрим готовые образцы и сравним увеличения.",
         days, 60, 20, "lab", 2, 2, "draft", None, None),
        (5, "Город глазами спутника", "Космические снимки и их применение в науке.",
         days, 45, 35, "talk", None, None, "draft", None, None),
        (6, "Поляризация света", "Работа с поляризационными фильтрами.",
         days, 45, 12, "lab", 3, 1, "draft", None, None),
    ])
