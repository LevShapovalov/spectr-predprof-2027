"""Записывает кадры технического ролика из ответов настоящих маршрутов Flask."""

import argparse
import shutil
import json
import re
import sqlite3
import subprocess
import sys
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app
from docs.deficit_demo import create_deficit_demo


def record(db_path):
    app = create_app(db_path, secret="isolated-demo-render")
    app.testing = True
    app.seed_demo()
    visitor, organizer, guest = (app.test_client() for _ in range(3))

    def post(client, route, values, follow=True):
        client.get("/")
        with client.session_transaction() as state:
            csrf = state["csrf"]
        return client.post(route, data={"_csrf": csrf, **values}, follow_redirects=follow)

    def edit(event_id, **values):
        with sqlite3.connect(db_path) as db:
            db.row_factory = sqlite3.Row
            event = dict(db.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone())
        fields = {name: value for name, value in event.items() if value is not None}
        return post(organizer, f"/organizer/events/{event_id}", {**fields, **values})

    def sign_in(client, name):
        reply = post(client, "/login", {"email": name + "@example.test",
                                       "password": "Festival-demo-27"})
        assert "Выйти" in reply.text

    def save(title, caption, response, *phrases, status=200):
        assert response.status_code == status, (title, response.status_code)
        assert all(phrase in response.text for phrase in phrases), title
        return title, caption, response.text

    yield save("Программа научного фестиваля",
               "«Спектр» показывает расписание, продолжительность и доступность мест.",
               guest.get("/"), "Куда исчезает свет?", "Лаборатория цвета")

    filtered = guest.get("/?room=2&day=2027-06-12")
    assert "Куда исчезает свет?" not in filtered.text
    yield save("Фильтр по дате и площадке", "В программе остались события лаборатории.",
               filtered, "Лаборатория цвета")

    signup = post(visitor, "/register", {"name": "Гость", "email": "guest@example.test",
                                         "password": "Example-pass-27"})
    yield save("Регистрация посетителя", "После регистрации можно записаться на любое доступное событие.",
               signup, "Мои записи", "Выйти")
    post(visitor, "/logout", {})
    sign_in(visitor, "visitor")
    yield save("Права доступа", "Сервер запрещает посетителю открывать панель организатора.",
               visitor.get("/organizer"), "403", status=403)

    sign_in(organizer, "organizer")
    created = post(organizer, "/organizer/catalog/rooms",
                   {"name":"Лекторий резерва", "capacity":40,
                    "opens":"2027-06-13T09:00", "closes":"2027-06-13T18:00"})
    assert "Лекторий резерва" in created.text
    yield save("Справочник площадок", "Организатор добавил площадку, затем изменил вместимость.",
               post(organizer, "/organizer/catalog/rooms/4",
                    {"name":"Лекторий резерва", "capacity":45,
                     "opens":"2027-06-13T09:00", "closes":"2027-06-13T18:00"}),
               "Лекторий резерва", "45")

    kit = post(organizer, "/organizer/catalog/kits",
               {"name":"Комплект для демонстраций", "opens":"2027-06-13T09:00",
                "closes":"2027-06-13T18:00"})
    yield save("Ресурсы", "У комплекта есть отдельное окно доступности.",
               kit, "Комплект для демонстраций")
    yield save("Сравнение планов", "Оба плана размещают два события из трёх. Резерв сокращается с 89 до 5 мест.",
               organizer.get("/organizer"), "резерв мест 89", "резерв мест 5")
    yield save("Алгоритм расписания",
               "Два черновика размещены. Практикум ждёт утверждения протокола.",
               post(organizer, "/organizer/plan", {}), "Размещено 2 из 3", "не утверждён")

    yield save("Протокол практикума", "Пока протокол на рассмотрении, практикум нельзя опубликовать.",
               organizer.get("/organizer/catalog/protocols/3"), "На рассмотрении")
    reply = post(organizer, "/organizer/catalog/protocols/3",
                 {"name":"Опыт с поляризацией", "checklist":"Проверить фильтры", "approved":1})
    assert "Опыт с поляризацией" in reply.text
    yield save("Допуск практикума", "Утверждение протокола позволило разместить последнее событие.",
               post(organizer, "/organizer/plan", {}), "Размещено 1 из 1", "Поляризация света")

    assert "Мероприятие сохранено" in edit(1, seats=1).text
    assert "Вы записаны" in post(visitor, "/events/1/booking", {"action":"book"}).text
    yield save("Бронирование последнего места", "Запись появилась в личном расписании посетителя.",
               visitor.get("/mine"), "Куда исчезает свет?", "10:00")

    post(visitor, "/logout", {})
    sign_in(visitor, "visitor")
    yield save("Повторный вход", "Сервер сохранил запись на лекцию после выхода из аккаунта.",
               visitor.get("/mine"), "Куда исчезает свет?", "10:00")
    newcomer = app.test_client()
    assert "Выйти" in post(newcomer, "/register",
                           {"name":"Второй посетитель", "email":"demo2@example.test",
                            "password":"Example-pass-27"}).text
    denied = post(newcomer, "/events/1/booking", {"action":"book"}, follow=False)
    assert denied.status_code == 302
    yield save("Ограничение вместимости", "Второй посетитель получил отказ, занятое место сохранилось.",
               newcomer.get("/?room=1&day=2027-06-12"), "Свободных мест нет", "Куда исчезает свет?")

    cancelled = post(visitor, "/events/1/booking", {"action":"cancel", "source":"mine"})
    assert "Куда исчезает свет?" not in cancelled.text
    yield save("Отмена записи", "Посетитель освободил последнее место.", cancelled, "Запись отменена")
    yield save("Повторная запись", "После отмены посетитель снова занял свободное место.",
               post(visitor, "/events/1/booking", {"action":"book", "room":"1"}), "Вы записаны")
    yield save("Проверка пересечений", "Перенос в занятую лабораторию отклонён.",
               edit(1, room_id=2, start="2027-06-12T10:30"), "Площадка уже занята")

    assert "Мероприятие сохранено" in edit(1, start="2027-06-12T13:00").text
    yield save("Допустимый перенос", "Бронь сохранилась. В кабинете показано новое время.",
               visitor.get("/mine"), "Куда исчезает свет?", "13:00")

    assert "Мероприятие сохранено" in edit(1, status="cancelled").text
    after = visitor.get("/mine")
    assert "Куда исчезает свет?" not in after.text
    yield save("Отмена мероприятия", "Отмена освободила слот и удалила бронь посетителя.",
               after, "У вас пока нет записей")


def record_deficit(db_path):
    app = create_deficit_demo(db_path, secret="isolated-demo-render")
    client = app.test_client()
    # ID 1 принадлежит единственному демонстрационному организатору.
    with client.session_transaction() as session:
        session.update(user_id=1, csrf="deficit-demo")
    result = client.post("/organizer/plan", data={"_csrf":"deficit-demo"}, follow_redirects=True)
    assert result.status_code == 200
    assert "Размещено 1 из 4" in result.text
    assert "Неразмещённые мероприятия" in result.text
    assert "Комплект уже используется" in result.text
    return ("Дефицит площадок и оборудования",
            "Лаборатория и комплект доступны час. Из четырёх 45-минутных практикумов поместился один.",
            result.text)


def install_frame(path):
    text = path.read_text(encoding="utf-8").split("Контрольные суммы SHA-256", 1)[0]
    assert text.count("Ran 12 tests") >= 2
    assert "HTTP-фильтр после реальной генерации: OK" in text
    lines = ["$ bash install.sh"]
    for line in text.splitlines():
        if (line.startswith(("Debian ", "Ran 12 tests", "OpenCode ", "FAILED", "Спектр: http",
                             "HTTP-фильтр после реальной генерации:"))
                or line in {"1.19.6", "OK"}):
            lines.append("OpenCode 1.19.6" if line == "1.19.6" else line)
    terminal = escape("\n".join(lines))
    return ("Проверка автономной установки",
            "Контрольные строки полного прогона на Debian 13.7 с моделью DeepSeek.",
            "<!doctype html><html lang='ru'><head><meta charset='utf-8'></head><body>"
            "<main class='frame metrics'><h1>Журнал установки «Спектра»</h1>"
            f"<pre class='install-log'>{terminal}</pre></main></body></html>")


def report_frames(output):
    sections = [
        (2, 0.34, 0.591, "Запись посетителя", "BPMN", "app.py · booking",
         "Сервер проверяет роль, количество свободных мест и пересечения. Запрос завершается бронью или объяснением отказа."),
        (3, 0.17, 0.676, "Архитектура и данные", "UML и ER", "app.py · schema.sql",
         "Программа обращается к серверу по HTTP. Пара ключей event_id и user_id в bookings исключает повторную запись."),
        (4, 0.05, 0.38, "Построение плана", "Блок-схема", "scheduler.py · build",
         "Сравниваем два варианта и пробуем переставить черновики. Если полного плана нет, возвращаем причины отказа."),
        (5, 0.17, 0.425, "Сравнение алгоритмов", "Измерения", "benchmark.py · audit",
         "Для 32 событий резерв снизился с 1117 до 355 мест. Все события размещены, нарушений ограничений нет."),
    ]
    for page, top, bottom, title, heading, source, caption in sections:
        target = output / f"page-{page}"
        subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-singlefile",
                        "-scale-to", "1900", "-png", str(ROOT / "docs/technical-report.pdf"),
                        str(target)], check=True)
        height = round((bottom - top) * 1500)
        offset = round(top * 1500)
        markup = f"""<!doctype html><html lang="ru"><head><meta charset="utf-8"></head><body>
            <main class="diagram"><div><h1>{heading}</h1><p>{source}</p></div>
            <div style="height:{height}px;overflow:hidden;border-radius:16px">
              <img src="{target.name}.png" style="height:1500px;margin-top:-{offset}px" alt="{title}">
            </div></main></body></html>"""
        yield title, caption, markup


def make_frames(output, install_log=None, diagrams=False):
    css = """
        body {min-height:100vh}
        .footer {display:none}
        main.frame {padding-bottom:120px}
        .demo-caption {
            position:fixed; inset:auto 0 0; padding:18px 4.2vw; background:#0b1c2f;
            border-top:2px solid var(--mint); z-index:10;
        }
        .demo-caption strong {font-size:24px}
        .demo-caption p {font-size:18px; color:#dce8f4}
        .demo-caption span {float:right; color:var(--mint); font-size:21px; font-weight:bold}
        .diagram {display:flex; gap:35px; justify-content:center; align-items:center; height:890px}
        .diagram h1 {font-size:34px}
        .diagram p {font-size:20px; margin-top:18px; color:var(--mint)}
        .metrics {margin-top:38px}
        .view-schedule .hero {min-height:315px}
        .view-edit_event main {padding-top:16px}
        .view-edit_event .stack {gap:10px}
        .view-edit_event .stack textarea {min-height:65px}
        .metrics table {margin:28px 0}
        .metrics p {margin-top:18px; font-size:20px}
        .install-log {padding:24px; border-radius:14px; background:#102236;
            color:#97f9e7; font:19px/1.6 monospace; white-space:pre-wrap}
    """
    with TemporaryDirectory(prefix="spectr-demo-") as temp:
        frames = list(record(Path(temp) / "demo.db"))
        frames.append(record_deficit(Path(temp) / "deficit.db"))
    if install_log:
        frames.insert(0, install_frame(install_log))

    numbers = json.loads((ROOT / "docs/benchmark.json").read_text())["measurements"]
    table = "".join(
        f"<tr><td>{a['events']}</td><td>{b['placed']}/{b['events']}</td>"
        f"<td>{a['seat_waste']} → {b['seat_waste']}</td>"
        f"<td>{b['ms']:.2f} мс</td></tr>"
        for a, b in zip(numbers[::2], numbers[1::2])
    )
    frames.append(("Результаты эксперимента",
                   "Замеры на одинаковых данных. Все жёсткие ограничения соблюдены.",
                   f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
                   </head><body><main class="frame metrics"><h1>Эффективность расписания</h1>
                   <table><thead><tr><th>Мероприятий</th><th>Размещено</th><th>Резерв мест</th>
                   <th>Медиана времени</th></tr></thead><tbody>{table}</tbody></table>
                   <p>Последний набор моделирует дефицит. В распоряжении один зал
                   на 60 минут и четыре события по 45 минут.</p>
                   <p>В отдельной проверке перестановка добавила третье событие, а в другом примере снизила резерв с 60 до 40 мест.</p></main></body></html>"""))

    output.mkdir(parents=True, exist_ok=True)
    if diagrams:
        frames.extend(report_frames(output))
    shutil.copytree(ROOT / "static", output / "static", dirs_exist_ok=True)
    for index, (title, caption, page) in enumerate(frames, 1):
        page = re.sub(r'<input type="hidden" name="_csrf" value="[^"]*">', "", page)
        page = page.replace('/static/', 'static/')
        if "app.css" not in page:
            page = page.replace("</head>", '<link rel="stylesheet" href="static/app.css"></head>')
        page = page.replace("</head>", f"<style>{css}</style></head>")
        footer = (f'<aside class="demo-caption"><span>{index:02d} / {len(frames):02d}</span>'
                  f"<strong>{escape(title)}</strong><p>{escape(caption)}</p></aside>")
        (output / f"{index:02d}.html").write_text(page.replace("</body>", footer + "</body>"))
    print(f"{len(frames)} кадров из изолированной базы в {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--install-log", type=Path)
    parser.add_argument("--diagrams", action="store_true", help="Схемы из PDF через pdftoppm")
    args = parser.parse_args()
    make_frames(args.output, args.install_log, args.diagrams)
