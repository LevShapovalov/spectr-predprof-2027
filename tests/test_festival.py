import sqlite3
from html.parser import HTMLParser
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from app import create_app
from conflicts import pair_conflicts
from scheduler import audit, build, placement


class FilterOptions(HTMLParser):
    def __init__(self):
        super().__init__()
        self.options = {}
        self.field = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "select":
            self.field = attributes.get("name")
        elif tag == "option" and self.field:
            self.options[self.field, attributes.get("value")] = "selected" in attributes

    def handle_endtag(self, tag):
        if tag == "select":
            self.field = None


class FestivalTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "festival.db"
        self.app = create_app(self.path, secret="test-secret")
        self.app.testing = True
        self.app.seed_demo()
        self.client = self.app.test_client()
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)

    def post(self, path, data, client=None, follow=True):
        browser = client or self.client
        with browser.session_transaction() as session:
            token = session.get("csrf")
        if token is None:
            browser.get("/")
            with browser.session_transaction() as session:
                token = session["csrf"]
        return browser.post(path, data={"_csrf": token, **data}, follow_redirects=follow)

    def login(self, name, client=None):
        browser = client or self.client
        browser.get("/login")
        return self.post("/login", {"email": name + "@example.test",
                                    "password": "Festival-demo-27"}, browser)

    def edit(self, event_id, **changes):
        self.db.row_factory = sqlite3.Row
        row = dict(self.db.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone())
        data = {field: value for field, value in row.items() if value is not None}
        return self.post(f"/organizer/events/{event_id}", {**data, **changes})

    def test_schedule_filter_and_roles(self):
        for table in ("rooms", "kits"):
            windows = self.db.execute(f"SELECT DISTINCT opens,closes FROM {table}").fetchall()
            self.assertEqual(windows, [("2027-06-12T09:00", "2027-06-12T18:00")])
        full = self.client.get("/").text
        self.assertIn("Куда исчезает свет?", full)
        for control in ('name="day"', 'name="room"', 'name="kind"', 'name="free"',
                        'id="results"', 'id="event-2"', 'class="filters"'):
            self.assertIn(control, full)
        self.assertNotIn("Лаборатория цвета", self.client.get("/?kind=talk").text)
        self.assertIn("Сбросить фильтры", self.client.get("/?room=1&kind=lab").text)
        filtered = self.client.get("/?room=2&day=2027-06-12").text
        self.assertIn("Лаборатория цвета", filtered)
        self.assertNotIn("Куда исчезает свет?", filtered)
        options = FilterOptions()
        options.feed(filtered)
        self.assertTrue(options.options["room", "2"])
        self.assertTrue(options.options["day", "2027-06-12"])
        self.assertFalse(options.options["room", "1"])
        self.db.execute("UPDATE rooms SET closes='2027-06-13T18:00' WHERE id=1")
        self.db.execute("UPDATE events SET day='2027-06-13', start='2027-06-13T10:00' WHERE id=1")
        self.db.commit()
        second_day = self.client.get("/?day=2027-06-13").text
        self.assertIn("Куда исчезает свет?", second_day)
        self.assertNotIn("Лаборатория цвета", second_day)
        self.assertEqual(self.client.get("/organizer").status_code, 302)
        self.login("visitor")
        self.assertEqual(self.client.get("/organizer").status_code, 403)
        self.assertEqual(self.post("/organizer/plan", {}).status_code, 403)
        self.assertEqual(self.client.post("/events/1/booking", data={"action":"book"}).status_code, 400)

    def test_booking_duplicate_overlap_and_cancellation(self):
        self.login("visitor")
        self.assertIn("Вы записаны", self.post("/events/1/booking", {"action":"book"}).text)
        self.assertIn("уже записаны", self.post("/events/1/booking", {"action":"book"}).text)
        self.assertIn("запись на это время", self.post("/events/2/booking", {"action":"book"}).text)
        self.post("/logout", {})
        self.login("visitor")
        self.assertIn("Куда исчезает свет?", self.client.get("/mine").text)
        self.post("/events/1/booking", {"action":"cancel"})
        self.assertNotIn("Куда исчезает свет?", self.client.get("/mine").text)
        self.assertIn("Вы записаны", self.post("/events/1/booking", {"action":"book"}).text)

    def test_registration_limit_and_password_storage(self):
        organizer = self.app.test_client()
        self.login("organizer", organizer)
        self.db.execute("UPDATE events SET seats=1 WHERE id=1")
        self.db.commit()
        self.login("visitor")
        self.post("/events/1/booking", {"action":"book"})
        self.assertNotIn("Куда исчезает свет?", self.client.get("/?free=1").text)
        newcomer = self.app.test_client()
        signup = {"email":"new@example.test", "password":"sample-2027", "name":"Пример",
                  "role":"organizer"}
        self.assertEqual(self.post("/register", signup, newcomer).status_code, 200)
        stored_hash, role = self.db.execute(
            "SELECT password_hash,role FROM users WHERE email=?", (signup["email"],)).fetchone()
        self.assertNotEqual(stored_hash, signup["password"])
        self.assertEqual(role, "visitor")
        self.assertIn("Свободных мест нет", self.post("/events/1/booking",
                                                      {"action":"book"}, newcomer).text)
        self.assertEqual(self.post("/events/1/booking", {"action":"book"}, organizer).status_code, 403)

    def test_concurrent_registration_for_last_seat(self):
        self.db.execute("UPDATE events SET seats=1 WHERE id=1")
        self.db.commit()
        ready = Barrier(2)

        def register_and_book(name):
            browser = self.app.test_client()
            self.post("/register", {"email":f"{name}@example.test",
                                    "password":"sample-2027", "name":name}, browser)
            ready.wait(timeout=5)
            return self.post("/events/1/booking", {"action":"book"}, browser).text

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(register_and_book, ("first", "second")))
        self.assertEqual(sum("Вы записаны" in page for page in results), 1)
        self.assertEqual(sum("Свободных мест нет" in page for page in results), 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM bookings").fetchone()[0], 1)

    def test_organizer_creates_and_schedules_events(self):
        self.login("organizer")
        response = self.post("/organizer/events/new", {
            "title":"Тестовая лекция", "description":"Проверка редактора", "day":"2027-06-12",
            "duration":"30", "seats":"13", "kind":"talk", "status":"draft"})
        self.assertIn("Тестовая лекция", response.text)
        response = self.post("/organizer/plan", {})
        self.assertIn("Размещено 3 из 4", response.text)
        self.assertIn("Протокол практикума ещё не утверждён", response.text)
        self.assertIn("Неразмещённые мероприятия", response.text)
        self.assertRegex(response.text, r'href="/organizer/events/6"[^>]*>\s*Поляризация света')
        self.post("/organizer/catalog/protocols/3", {
            "name":"Опыт с поляризацией", "checklist":"Проверить светофильтры", "approved":"1"})
        response = self.post("/organizer/plan", {})
        self.assertIn("Размещено 1 из 1", response.text)
        self.assertNotIn("Неразмещённые мероприятия", response.text)

    def test_catalog_create_edit_and_rollback(self):
        self.login("organizer")
        response = self.post("/organizer/catalog/rooms", {
            "name":"Зал испытаний", "capacity":"40", "opens":"2027-06-12T09:00",
            "closes":"2027-06-12T18:00"})
        self.assertIn("Зал испытаний", response.text)
        response = self.post("/organizer/catalog/rooms/1", {
            "name":"Большой зал", "capacity":"2", "opens":"2027-06-12T09:00",
            "closes":"2027-06-12T18:00"})
        self.assertIn("Недостаточно мест", response.text)
        self.assertEqual(self.db.execute("SELECT capacity FROM rooms WHERE id=1").fetchone()[0], 120)
        response = self.post("/organizer/catalog/kits/1", {
            "name":"Набор оптики", "opens":"2027-06-12T12:00", "closes":"2027-06-12T18:00"})
        self.assertIn("Комплект недоступен", response.text)

    def test_move_keeps_booking_and_cancel_releases_resources(self):
        self.login("visitor")
        self.assertIn('name="slot" value="2027-06-12T10:00|1|45"', self.client.get("/").text)
        self.post("/events/1/booking", {"action":"book"})
        self.post("/logout", {})
        self.login("organizer")
        response = self.edit(1, room_id=2, start="2027-06-12T10:30", seats=20)
        self.assertIn("Площадка уже занята", response.text)
        self.assertIn("Мероприятие сохранено", self.edit(1, start="2027-06-12T13:00").text)
        visitor = self.app.test_client()
        self.login("visitor", visitor)
        self.assertIn("13:00", visitor.get("/mine").text)
        late = self.app.test_client()
        self.post("/register", {"email": "late@example.test", "name": "Гость",
                                "password": "sample-2027"}, late)
        response = self.post("/events/1/booking", {"action": "book", "slot": "2027-06-12T10:00|1|45"}, late)
        self.assertIn("изменилось", response.text)
        self.assertNotIn("Куда исчезает свет?", late.get("/mine").text)
        self.assertIn("Вы записаны", self.post("/events/1/booking",
                      {"action": "book", "slot": "2027-06-12T13:00|1|45"}, late).text)
        self.edit(1, status="cancelled")
        self.assertNotIn("Куда исчезает свет?", visitor.get("/mine").text)
        self.assertEqual(self.db.execute("SELECT count(*) FROM bookings").fetchone()[0], 0)
        self.assertEqual(tuple(self.db.execute("SELECT room_id,start FROM events WHERE id=1").fetchone()),
                         (None, None))

    def test_visitor_conflict_rejects_move(self):
        self.login("visitor")
        for id_ in (1, 3):
            self.post(f"/events/{id_}/booking", {"action":"book"})
        self.post("/logout", {})
        self.login("organizer")
        self.assertIn("другой записью посетителя", self.edit(1, start="2027-06-12T11:00").text)

    def test_solver_deficit_and_hard_rules(self):
        room = {"id":1, "opens":"2027-06-12T09:00", "closes":"2027-06-12T10:00",
                "capacity":20, "lab":1}
        kit = {"id":1, "opens":room["opens"], "closes":room["closes"]}
        event = {"title":"Проба", "day":"2027-06-12", "seats":10, "kind":"talk",
                 "duration":45, "kit_id":1, "protocol_id":None}
        events = [dict(event, id=i) for i in range(1, 3)]
        result, unplaced = build(events, [room], {1:kit}, {})
        self.assertEqual((len(result), len(unplaced)), (1, 1))
        self.assertIn("Комплект уже используется", unplaced[0]["reasons"])
        self.assertTrue(all(count == 0 for count in audit(result, [room], {1:kit}, {}).values()))

    def test_scheduler_respects_pinned_kits_and_separates_days(self):
        rooms = [
            {"id":i, "opens":"2027-06-12T09:00", "closes":"2027-06-13T18:00",
             "capacity":20, "lab":1} for i in (1, 2)
        ]
        kits = {1: {"id":1, "opens":rooms[0]["opens"], "closes":rooms[0]["closes"]}}
        event = {"title":"Проба", "day":"2027-06-12", "seats":10, "kind":"talk",
                 "duration":60, "kit_id":1, "protocol_id":None}
        pinned = placement(dict(event, id=1), rooms[0], "2027-06-12T09:00")
        events = [dict(event, id=2), dict(event, id=3, day="2027-06-13")]
        slots, missed = build(events, rooms, kits, {}, [pinned])
        self.assertEqual(missed, [])
        self.assertEqual({slot["id"]:slot["start"] for slot in slots},
                         {2:"2027-06-12T10:00", 3:"2027-06-13T09:00"})
        self.assertTrue(all(count == 0 for count in audit([pinned, *slots], rooms, kits, {}).values()))

    def test_refinement_adds_event_and_reduces_room_waste(self):
        day = "2027-06-12"
        scenarios = [
            ([(60, "09:00", "10:30"), (60, "09:15", "10:45"), (60, "09:15", "10:15")],
             [(60, 20, 1), (60, 15, None), (45, 40, 1)], 105),
            ([(40, "09:15", "10:30"), (60, "09:00", "11:00"), (60, "09:00", "11:30")],
             [(75, 40, None), (45, 20, None), (30, 40, None)], 40),
        ]
        for room_specs, event_specs, waste in scenarios:
            with self.subTest(room_specs=room_specs):
                rooms = [dict(id=i, capacity=cap, lab=0, opens=f"{day}T{start}", closes=f"{day}T{end}")
                         for i, (cap, start, end) in enumerate(room_specs, 1)]
                kits = {1: {"opens": day + "T09:00", "closes": day + "T11:30"}}
                events = [dict(id=i, title=f"Событие {i}", day=day, kind="talk",
                               duration=duration, seats=seats, kit_id=kit, protocol_id=None)
                          for i, (duration, seats, kit) in enumerate(event_specs, 1)]
                comparison = {}
                slots, missed = build(events, rooms, kits, {}, comparison=comparison)
                base, _ = build(events, rooms, kits, {}, optimized=False)
                self.assertEqual(comparison["base"], {"placed": len(base),
                                                      "reserve": sum(s["waste"] for s in base)})
                self.assertEqual(comparison["plan"], {"placed": len(events), "reserve": waste})
                self.assertEqual(missed, [])
                self.assertEqual(len(slots), len(events))
                self.assertEqual(sum(slot["waste"] for slot in slots), waste)
                self.assertFalse(any(audit(slots, rooms, kits, {}).values()))

    def test_half_open_intervals_and_independent_kit(self):
        first = {"start":"2027-06-12T09:00","end":"2027-06-12T10:00","room_id":1,"kit_id":2}
        self.assertEqual(pair_conflicts(first, dict(first, start=first["end"],
                                                   end="2027-06-12T11:00")), [])
        self.assertEqual(pair_conflicts(first, dict(first, room_id=2)), ["kit_busy"])
        self.assertEqual(pair_conflicts(first, dict(first, kit_id=None)), ["room_busy"])
        self.assertEqual(pair_conflicts(first, first), ["room_busy", "kit_busy"])
