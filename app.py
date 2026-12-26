import argparse
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date
from functools import wraps
from pathlib import Path

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from demo_data import seed
from scheduler import MESSAGES, build, finish, placement, stamp, validate

ROOT = Path(__file__).resolve().parent
ENTITIES = {
    "rooms": ("Площадки", "Площадка"),
    "kits": ("Комплекты", "Комплект"),
    "protocols": ("Протоколы", "Протокол"),
}
MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня",
          "июля", "августа", "сентября", "октября", "ноября", "декабря")
WEEKDAYS = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")


def russian_date(value, weekday=False):
    day = date.fromisoformat(value)
    label = f"{day.day} {MONTHS[day.month - 1]}"
    return f"{label}, {WEEKDAYS[day.weekday()]}" if weekday else f"{label} {day.year}"


def filters(values):
    return {key: values[key] for key in ("day", "room", "kind", "free")
            if values.get(key) and len(values[key]) <= 20}


def slot_key(event):
    return f"{event['start']}|{event['room_id']}|{event['duration']}"


def create_app(db_path=None, secret=None):
    app = Flask(__name__)
    app.jinja_env.filters["ru_date"] = russian_date
    app.jinja_env.filters["slot_key"] = slot_key
    path = Path(db_path or os.environ.get("FESTIVAL_DB", ROOT / "instance/festival.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    if secret is None:
        key = path.with_suffix(".key")
        try:
            with key.open("x") as file:
                os.chmod(key, 0o600)
                file.write(secrets.token_hex(32))
        except FileExistsError:
            pass
        secret = key.read_text()
    app.config.update(SECRET_KEY=secret, SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_HTTPONLY=True, MAX_CONTENT_LENGTH=64 * 1024)
    if os.environ.get("FESTIVAL_HTTPS") == "1":
        app.config["SESSION_COOKIE_SECURE"] = True

    def connect():
        db = sqlite3.connect(path, isolation_level=None, timeout=8)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    initial = connect()
    try:
        initial.execute("PRAGMA journal_mode=WAL")
        initial.executescript((ROOT / "schema.sql").read_text())
    finally:
        initial.close()

    def db():
        if "db" not in g:
            g.db = connect()
        return g.db

    @app.teardown_appcontext
    def close_db(_error):
        connection = g.pop("db", None)
        if connection is not None:
            connection.close()

    @contextmanager
    def write():
        connection = db()
        connection.execute("BEGIN IMMEDIATE")
        try:
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise

    @app.before_request
    def load_user():
        g.user = None
        if user_id := session.get("user_id"):
            g.user = db().execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if request.method == "POST":
            expected = session.get("csrf", "")
            actual = request.form.get("_csrf", "")
            if not expected or not secrets.compare_digest(expected.encode(), actual.encode()):
                abort(400, "Откройте страницу заново и повторите действие.")

    @app.context_processor
    def ui_context():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(24)
        return {"csrf": session["csrf"], "catalog": ENTITIES}

    def requires(role):
        def decorator(func):
            @wraps(func)
            def guarded(*args, **kwargs):
                if g.user is None:
                    return redirect(url_for("login", target=request.endpoint))
                if g.user["role"] != role:
                    abort(403, "Эта операция недоступна для вашей роли.")
                return func(*args, **kwargs)
            return guarded
        return decorator

    def all_rows(table):
        return [dict(record) for record in db().execute(f"SELECT * FROM {table} ORDER BY id")]

    def by_id(table):
        return {record["id"]: record for record in all_rows(table)}

    def lookup(table, item_id):
        record = db().execute(f"SELECT * FROM {table} WHERE id=?", (item_id,)).fetchone()
        if not record:
            abort(404, "Запись не найдена.")
        return dict(record)

    def scheduled_slots(events, rooms, skip=None):
        return [placement(event, rooms[event["room_id"]], event["start"])
                for event in events if event["status"] == "scheduled" and event["id"] != skip]

    def occupied(skip=None):
        return scheduled_slots(all_rows("events"), by_id("rooms"), skip)

    def one_event(id_):
        return lookup("events", id_)

    def booking_count(id_):
        return db().execute("SELECT count(*) FROM bookings WHERE event_id=?", (id_,)).fetchone()[0]

    def text(field, limit=120):
        value = request.form.get(field, "").strip()
        if not 1 <= len(value) <= limit:
            raise ValueError(f"Заполните обязательные поля (до {limit} символов).")
        return value

    def integer(field, low, high, optional=False):
        value = request.form.get(field, "")
        if optional and not value:
            return None
        try:
            result = int(value)
        except ValueError:
            raise ValueError("Введите целое число в обязательное поле.") from None
        if not low <= result <= high:
            raise ValueError(f"Введите число от {low} до {high}.")
        return result

    def datetime_input(field, date_only=False):
        value = request.form.get(field, "")
        fmt = r"\d{4}-\d{2}-\d{2}" + ("" if date_only else r"T\d{2}:\d{2}")
        try:
            if not re.fullmatch(fmt, value):
                raise ValueError
            stamp(value)
        except ValueError:
            raise ValueError("Проверьте дату и время.") from None
        return value

    def event_rules(event, room, other_events):
        codes = validate(event, room, event["start"], other_events, by_id("kits"),
                         by_id("protocols"))
        if codes:
            raise ValueError(". ".join(MESSAGES[code] for code in codes) + ".")

    def overlapping_visit(event, start, user_id):
        if not start:
            return False
        end = finish(event, start)
        schedule = db().execute(
            """SELECT e.* FROM bookings b JOIN events e ON b.event_id=e.id
               WHERE b.user_id=? AND e.id<>? AND e.status='scheduled'""",
            (user_id, event["id"]),
        )
        return any(start < finish(row, row["start"]) and row["start"] < end
                   for row in schedule)

    def event_data(old):
        kind = request.form.get("kind")
        status = request.form.get("status")
        if kind not in ("lab", "talk") or status not in ("draft", "scheduled", "cancelled"):
            raise ValueError("Выберите формат и статус.")
        duration = integer("duration", 15, 480)
        if duration % 15:
            raise ValueError("Длительность должна быть кратна 15 минутам.")
        ids = {"protocol_id": integer("protocol_id", 1, 2**31, True),
               "kit_id": integer("kit_id", 1, 2**31, True)}
        if kind == "lab" and not all(ids.values()):
            raise ValueError("Выберите протокол и комплект для практикума.")
        if ids["protocol_id"] is not None and ids["protocol_id"] not in by_id("protocols"):
            raise ValueError("Выберите существующий протокол.")
        if ids["kit_id"] is not None and ids["kit_id"] not in by_id("kits"):
            raise ValueError("Выберите существующий комплект.")
        event = dict(id=old.get("id"), title=text("title"), description=text("description", 2000),
                     day=datetime_input("day", True), duration=duration,
                     seats=integer("seats", 1, 10000), kind=kind, status=status,
                     room_id=None, start=None, **ids)
        if status == "scheduled":
            event.update(room_id=integer("room_id", 1, 2**31), start=datetime_input("start"))
            room = by_id("rooms").get(event["room_id"])
            if not room:
                raise ValueError("Выберите существующую площадку.")
            event_rules(event, room, occupied(event["id"]))
            if old:
                if booking_count(event["id"]) > event["seats"]:
                    raise ValueError("Новый лимит меньше числа действующих записей.")
                records = db().execute("SELECT user_id FROM bookings WHERE event_id=?", (event["id"],))
                if any(overlapping_visit(event, event["start"], row["user_id"]) for row in records):
                    raise ValueError("Перенос пересекается с другой записью посетителя.")
        elif status == "draft" and old and booking_count(event["id"]):
            raise ValueError("Для события с записями используйте перенос или отмену.")
        return event

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    def error_page(error):
        return render_template("error.html", error=error), error.code

    @app.get("/")
    def schedule():
        room_filter = request.args.get("room", "")
        day_filter = request.args.get("day", "")
        kind = request.args.get("kind", "")
        if kind not in ("lab", "talk"):
            kind = ""
        available = request.args.get("free") == "1"
        rows = db().execute(
            """SELECT e.*, r.name AS room,
                      e.seats-(SELECT count(*) FROM bookings b WHERE b.event_id=e.id) AS free,
                      EXISTS(SELECT 1 FROM bookings b WHERE b.event_id=e.id AND b.user_id=?) AS booked
               FROM events e JOIN rooms r ON r.id=e.room_id WHERE e.status='scheduled'
               ORDER BY e.start, r.name, e.id""",
            (g.user["id"] if g.user else None,),
        ).fetchall()
        days = sorted({row["day"] for row in rows})
        room_options = all_rows("rooms")
        if room_filter not in {str(room["id"]) for room in room_options}:
            room_filter = ""
        if day_filter not in days:
            day_filter = ""
        items = [dict(row, end=finish(row, row["start"])) for row in rows
                 if (not day_filter or row["day"] == day_filter) and
                    (not room_filter or str(row["room_id"]) == room_filter) and
                    (not kind or row["kind"] == kind) and (not available or row["free"])]
        return render_template("schedule.html", items=items, rooms=room_options, days=days,
                               kind=kind, available=available, selection=filters(request.args),
                               room_filter=room_filter, day_filter=day_filter)

    @app.route("/login", methods=["GET", "POST"])
    @app.route("/register", endpoint="register", methods=["GET", "POST"])
    def login():
        register = request.path == "/register"
        selected = request.args.get("event", type=int)
        event = db().execute(
            "SELECT * FROM events WHERE id=? AND status='scheduled'",
            (selected,)).fetchone() if selected and 0 < selected < 2**63 else None
        target = request.args.get("target")
        if request.method == "POST":
            try:
                email = request.form.get("email", "").strip().lower()
                password = request.form.get("password", "")
                if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
                    raise ValueError("Укажите действительный адрес электронной почты.")
                if len(password) > 128:
                    raise ValueError("Пароль слишком длинный.")
                if register:
                    if len(password) < 10:
                        raise ValueError("Пароль должен содержать минимум 10 символов.")
                    name = text("name")
                    password_hash = generate_password_hash(password)
                    with write() as conn:
                        cursor = conn.execute(
                            "INSERT INTO users(email,name,password_hash,role) VALUES (?,?,?,'visitor')",
                            (email, name, password_hash))
                        user_id = cursor.lastrowid
                else:
                    user = db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
                    if user is None or not check_password_hash(user["password_hash"], password):
                        raise ValueError("Проверьте адрес и пароль.")
                    user_id = user["id"]
                session.clear()
                session["user_id"] = user_id
                role = "visitor" if register else user["role"]
                if (target, role) in (("mine", "visitor"), ("organizer", "organizer")):
                    return redirect(url_for(target))
                if selected and role == "visitor":
                    if not event:
                        flash("Выбранное событие снято с расписания.", "error")
                        return redirect(url_for("schedule"))
                    selection = filters(request.args)
                    for key, field in (("day", "day"), ("room", "room_id"), ("kind", "kind")):
                        if selection.get(key) != str(event[field]):
                            selection.pop(key, None)
                    if db().execute("SELECT 1 FROM bookings WHERE event_id=? AND user_id=?",
                                    (selected, user_id)).fetchone():
                        return redirect(url_for("mine", _anchor=f"event-{selected}"))
                    if booking_count(selected) >= event["seats"]:
                        flash("На выбранное событие уже нет мест.", "error")
                        selection.pop("free", None)
                    else:
                        flash("Проверьте время и площадку, затем подтвердите запись.", "success")
                    return redirect(url_for("schedule", **selection,
                                            _anchor=f"event-{event['id']}"))
                return redirect(url_for("schedule"))
            except sqlite3.IntegrityError:
                flash("Учётная запись с этим адресом уже существует.", "error")
            except ValueError as exc:
                flash(str(exc), "error")
        return render_template("login.html", register=register, event=event,
                               next_args=dict(filters(request.args), event=selected, target=target))

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("schedule"))

    @app.get("/mine")
    @requires("visitor")
    def mine():
        rows = db().execute(
            """SELECT e.*, r.name AS room FROM events e JOIN bookings b ON b.event_id=e.id
               JOIN rooms r ON r.id=e.room_id WHERE b.user_id=? ORDER BY e.start""",
            (g.user["id"],),
        ).fetchall()
        return render_template("mine.html", items=[dict(row, end=finish(row, row["start"])) for row in rows])

    @app.post("/events/<int:event_id>/booking")
    @requires("visitor")
    def booking(event_id):
        try:
            with write() as conn:
                event = one_event(event_id)
                action = request.form.get("action")
                key = (event_id, g.user["id"])
                if action == "cancel":
                    conn.execute("DELETE FROM bookings WHERE event_id=? AND user_id=?", key)
                    flash("Запись отменена.", "success")
                elif action == "book":
                    if event["status"] != "scheduled":
                        raise ValueError("Запись доступна только на запланированные мероприятия.")
                    if "slot" in request.form and request.form["slot"] != slot_key(event):
                        flash(f"Расписание «{event['title']}» изменилось. Проверьте новые условия и подтвердите запись.", "error")
                        return redirect(url_for("schedule", day=event["day"], room=event["room_id"]))
                    if conn.execute("SELECT 1 FROM bookings WHERE event_id=? AND user_id=?", key).fetchone():
                        raise ValueError("Вы уже записаны.")
                    if booking_count(event_id) >= event["seats"]:
                        raise ValueError("Свободных мест нет.")
                    if overlapping_visit(event, event["start"], g.user["id"]):
                        raise ValueError("У вас уже есть запись на это время.")
                    conn.execute("INSERT INTO bookings VALUES (?,?)", key)
                    flash("Вы записаны.", "success")
                else:
                    abort(400)
        except ValueError as exc:
            flash(str(exc), "error")
        if request.form.get("source") == "mine":
            return redirect(url_for("mine"))
        return redirect(url_for("schedule", **filters(request.form)))

    @app.get("/organizer")
    @requires("organizer")
    def organizer():
        events = [dict(row) for row in db().execute(
            """SELECT e.*, r.name AS room,
                      (SELECT count(*) FROM bookings b WHERE b.event_id=e.id) AS booked
               FROM events e LEFT JOIN rooms r ON r.id=e.room_id ORDER BY e.id"""
        )]
        pending = [event for event in events if event["status"] == "draft"]
        unplaced = []
        comparison = {}
        preview = {}
        if pending:
            rooms = by_id("rooms")
            slots, unplaced = build(pending, list(rooms.values()), by_id("kits"),
                                    by_id("protocols"), scheduled_slots(events, rooms),
                                    comparison=comparison)
            preview = {slot["id"]: dict(slot, room=rooms[slot["room_id"]]["name"]) for slot in slots}
        return render_template("organizer.html", items=events, unplaced=unplaced,
                               preview=preview, comparison=comparison, pending=len(pending))

    @app.post("/organizer/plan")
    @requires("organizer")
    def plan():
        with write() as conn:
            events = all_rows("events")
            pending = [event for event in events if event["status"] == "draft"]
            rooms = by_id("rooms")
            slots, unplaced = build(pending, list(rooms.values()), by_id("kits"),
                                    by_id("protocols"), scheduled_slots(events, rooms))
            conn.executemany(
                "UPDATE events SET status='scheduled',room_id=?,start=? WHERE id=?",
                [(slot["room_id"], slot["start"], slot["id"]) for slot in slots],
            )
        flash(f"Размещено {len(slots)} из {len(pending)} черновиков." +
              (" Остались неразмещённые мероприятия." if unplaced else ""),
              "error" if unplaced else "success")
        return redirect(url_for("organizer"))

    @app.route("/organizer/events/new", defaults={"event_id": None}, methods=["GET", "POST"])
    @app.route("/organizer/events/<int:event_id>", methods=["GET", "POST"])
    @requires("organizer")
    def edit_event(event_id):
        event = one_event(event_id) if event_id else {}
        if request.method == "POST":
            try:
                with write() as conn:
                    old = one_event(event_id) if event_id else {}
                    event = event_data(old)
                    columns = ("title", "description", "day", "duration", "seats", "kind",
                               "protocol_id", "kit_id", "status", "room_id", "start")
                    values = tuple(event[column] for column in columns)
                    if event_id:
                        assignments = ",".join(f"{column}=?" for column in columns)
                        conn.execute(f"UPDATE events SET {assignments} WHERE id=?", values + (event_id,))
                        if event["status"] == "cancelled":
                            conn.execute("DELETE FROM bookings WHERE event_id=?", (event_id,))
                    else:
                        placeholders = ",".join("?" for _ in columns)
                        conn.execute(f"INSERT INTO events({','.join(columns)}) VALUES ({placeholders})",
                                     values)
                flash("Мероприятие сохранено.", "success")
                return redirect(url_for("organizer"))
            except ValueError as exc:
                event.update(request.form)
                flash(str(exc), "error")
        return render_template("event.html", item=event, event_id=event_id,
                               rooms=all_rows("rooms"), kits=all_rows("kits"),
                               protocols=all_rows("protocols"))

    @app.route("/organizer/catalog/<table>", defaults={"item_id": None}, methods=["GET", "POST"])
    @app.route("/organizer/catalog/<table>/<int:item_id>", methods=["GET", "POST"])
    @requires("organizer")
    def edit_catalog(table, item_id):
        if table not in ENTITIES:
            abort(404)
        item = lookup(table, item_id) if item_id else {}
        if request.method == "POST":
            try:
                with write() as conn:
                    values = {"name": text("name")}
                    if table == "protocols":
                        values.update(checklist=text("checklist", 2000),
                                      approved=int(request.form.get("approved") == "1"))
                    else:
                        values.update(opens=datetime_input("opens"), closes=datetime_input("closes"))
                        if values["opens"] >= values["closes"]:
                            raise ValueError("Окончание доступности должно быть позже начала.")
                        if table == "rooms":
                            values.update(capacity=integer("capacity", 1, 10000),
                                          lab=int(request.form.get("lab") == "1"))
                    if item_id:
                        fields = ",".join(f"{name}=?" for name in values)
                        conn.execute(f"UPDATE {table} SET {fields} WHERE id=?",
                                     (*values.values(), item_id))
                        rooms = by_id("rooms")
                        schedule_items = occupied()
                        affected = {"rooms": "room_id", "kits": "kit_id",
                                    "protocols": "protocol_id"}[table]
                        for event in schedule_items:
                            if event[affected] == item_id:
                                event_rules(event, rooms[event["room_id"]], schedule_items)
                    else:
                        placeholders = ",".join("?" for _ in values)
                        conn.execute(f"INSERT INTO {table}({','.join(values)}) VALUES ({placeholders})",
                                     tuple(values.values()))
                flash("Запись сохранена.", "success")
                return redirect(url_for("edit_catalog", table=table))
            except (ValueError, sqlite3.IntegrityError) as exc:
                item = request.form.to_dict()
                flash("Такое название уже используется." if isinstance(exc, sqlite3.IntegrityError)
                      else str(exc), "error")
        return render_template("catalog.html", table=table, item=item, item_id=item_id,
                               items=all_rows(table))

    def demo():
        with app.app_context(), write() as conn:
            seed(conn, generate_password_hash("Festival-demo-27"))

    def add_organizer(email, name, password):
        with app.app_context(), write() as conn:
            conn.execute("INSERT INTO users(email,name,password_hash,role) VALUES (?,?,?,'organizer')",
                         (email.strip().lower(), name, generate_password_hash(password)))

    app.seed_demo = demo
    app.add_organizer = add_organizer
    return app


def main():
    parser = argparse.ArgumentParser(description="Спектр · научный фестиваль")
    parser.add_argument("--demo", action="store_true", help="заполнить пустую базу демоданными")
    parser.add_argument("--organizer", nargs=2, metavar=("EMAIL", "NAME"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    app = create_app()
    if args.demo:
        try:
            app.seed_demo()
        except ValueError as exc:
            parser.error(str(exc))
    elif args.organizer:
        from getpass import getpass
        password = getpass("Пароль (10–128 символов): ")
        if not 10 <= len(password) <= 128:
            parser.error("Пароль должен содержать от 10 до 128 символов.")
        app.add_organizer(*args.organizer, password)
    else:
        from waitress import serve
        print(f"Спектр: http://{args.host}:{args.port}", flush=True)
        serve(app, host=args.host, port=args.port, max_request_body_size=64 * 1024)


if __name__ == "__main__":
    main()
