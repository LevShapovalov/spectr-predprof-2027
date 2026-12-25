"""Записывает кадры технического ролика из ответов настоящих маршрутов Flask."""

import argparse
import base64
import json
import re
import sqlite3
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

    yield save("Алгоритм расписания",
               "Два черновика размещены. Практикум ждёт утверждения протокола.",
               post(organizer, "/organizer/plan", {}), "Размещено 2 из 3", "не утверждён")

    reply = post(organizer, "/organizer/catalog/protocols/3",
                 {"name":"Опыт с поляризацией", "checklist":"Проверить фильтры", "approved":1})
    assert "Опыт с поляризацией" in reply.text
    yield save("Допуск практикума", "Утверждение протокола позволило разместить последнее событие.",
               post(organizer, "/organizer/plan", {}), "Размещено 1 из 1", "Поляризация света")

    assert "Мероприятие сохранено" in edit(1, seats=1).text
    assert "Вы записаны" in post(visitor, "/events/1/booking", {"action":"book"}).text
    yield save("Бронирование последнего места", "Запись появилась в личном расписании посетителя.",
               visitor.get("/mine"), "Куда исчезает свет?", "10:00")

    newcomer = app.test_client()
    assert "Выйти" in post(newcomer, "/register",
                           {"name":"Второй посетитель", "email":"demo2@example.test",
                            "password":"Example-pass-27"}).text
    denied = post(newcomer, "/events/1/booking", {"action":"book"}, follow=False)
    assert denied.status_code == 302
    yield save("Ограничение вместимости", "Второй посетитель получил отказ, занятое место сохранилось.",
               newcomer.get("/?room=1&day=2027-06-12"), "Свободных мест нет", "Куда исчезает свет?")

    assert "Куда исчезает свет?" not in post(visitor, "/events/1/booking",
                                           {"action":"cancel", "source":"mine"}).text
    assert "Вы записаны" in post(visitor, "/events/1/booking", {"action":"book"}).text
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
    text = path.read_text(encoding="utf-8")
    assert text.count("Ran 12 tests") >= 2
    assert "HTTP-фильтр после реальной генерации: OK" in text
    lines = []
    for line in text.splitlines():
        if (line.startswith(("Debian ", "Ran 12 tests", "OpenCode исправит код",
                             "HTTP-фильтр после реальной генерации:"))
                or line in {"1.19.6", "OK"}):
            lines.append(line)
    terminal = escape("\n".join(lines))
    return ("Проверка автономной установки",
            "Контрольные строки полного прогона на Debian 13.7 с моделью DeepSeek.",
            "<!doctype html><html lang='ru'><head><meta charset='utf-8'></head><body>"
            "<main class='frame metrics'><h1>Журнал установки «Спектра»</h1>"
            f"<pre class='install-log'>{terminal}</pre></main></body></html>")


def make_frames(output, install_log=None):
    css = (ROOT / "static/app.css").read_text()
    photo = base64.b64encode((ROOT / "static/prism.jpg").read_bytes()).decode()
    css = css.replace("url(prism.jpg)", f"url(data:image/jpeg;base64,{photo})")
    css += """
        @page {size:1440px 900px;margin:0}
        body {font-family:DejaVu Sans,sans-serif}
        .top-inner {display:flex;min-height:62px;justify-content:space-between;align-items:center}
        .brand {display:inline-block}
        .mark {display:inline-block;text-align:center;margin-right:8px}
        nav {display:block;white-space:nowrap}
        nav a {display:inline-block;margin:0 12px}
        .button {display:inline-block;text-align:center;line-height:20px;min-height:0}
        .frame {width:1200px;margin-left:auto;margin-right:auto}
        main {min-height:0;padding:20px 0}
        .hero {min-height:215px}
        .hero-copy {padding:32px 54px}
        .hero h1 {font-size:51px}
        .hero p {font-size:14px}
        .event-row {grid-template-columns:106px 1fr 190px;padding:12px 0}
        .event-action {display:block;text-align:right}
        .event-action form,.event-action .button {margin-top:4px}
        .toolbar .button {margin-right:7px}
        textarea {min-height:65px}
        input:not([type=checkbox]),select,textarea {min-height:34px}
        .schedule-head {display:flex;align-items:center;margin:20px 0 12px}
        .filters {display:block;white-space:nowrap}
        .filters label {display:inline-block;margin-right:8px;vertical-align:bottom}
        .filters select {width:155px}
        .filters .button {vertical-align:bottom}
        .filters a {margin-left:6px}
        .schedule-head h2 {font-size:26px}
        .event-copy h3 {font-size:19px}
        .event-copy p {font-size:13px}
        .date-rule {margin-top:8px;padding:7px 0}
        .footer {display:none}
        .demo-caption {position:fixed;bottom:0;left:0;width:100%;height:106px;
            background:#10261b;color:white;padding:17px 120px}
        .demo-caption strong {display:block;font-size:24px;line-height:1.1}
        .demo-caption p {padding-top:6px;font-size:15px;color:#dfead9}
        .demo-caption span {position:absolute;top:21px;right:120px;color:#dbf293;
            font-size:16px;font-weight:bold}
        .form-panel {max-width:970px}
        .metrics {margin-top:48px}
        .metrics table {margin:20px 0}
        .install-log {margin-top:24px;padding:28px;border-radius:14px;background:#10261b;
            color:#e4efdc;font:20px/1.65 DejaVu Sans Mono,monospace;white-space:pre-wrap}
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
    for index, (title, caption, page) in enumerate(frames, 1):
        page = re.sub(r'<input type="hidden" name="_csrf" value="[^"]*">', "", page)
        page = re.sub(r'<link rel="stylesheet" href="[^"]*">', "", page)
        def printed_button(match):
            classes = re.search(r'class="([^"]*)"', match[1])
            variant = classes[1] if classes else "secondary"
            return f'<span class="button {variant}">{match[2]}</span>'
        page = re.sub(r"<button([^>]*)>(.*?)</button>", printed_button, page, flags=re.DOTALL)
        page = page.replace("</head>", f"<style>{css}</style></head>")
        footer = (f'<aside class="demo-caption"><span>{index:02d} / {len(frames):02d}</span>'
                  f"<strong>{escape(title)}</strong><p>{escape(caption)}</p></aside>")
        (output / f"{index:02d}.html").write_text(page.replace("</body>", footer + "</body>"))
    print(f"{len(frames)} кадров из изолированной базы в {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--install-log", type=Path)
    args = parser.parse_args()
    make_frames(args.output, args.install_log)
