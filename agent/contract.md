# Контракт модулей для установки

The project is a Russian science festival. The Flask handlers and base.html already exist, so match the interfaces below. The SQL schema follows the contract.

## conflicts.py

Export pair_conflicts(first, second). Each mapping has ISO minute strings start and end, numeric room_id and nullable kit_id. Compare half-open time intervals. Return a list in this order: "room_busy" if intervals overlap and rooms match; "kit_busy" if intervals overlap and the same non-None kit is used. Distinct rooms can still conflict on a kit. Slots sharing only a boundary do not conflict.

## demo_data.py

Export DEMO_DAY = "2027-06-12" and seed(db, password_hash, days=DEMO_DAY). Use the caller transaction. Raise ValueError if there are users already. Insert users organizer@example.test (Организатор, organizer) and visitor@example.test (Посетитель, visitor), both with supplied password_hash. All dates use days, hours 09:00–18:00. IDs in the following fixtures are required for tests and the defense script.

Rooms: 1 Большой зал, 120, regular; 2 Лаборатория света, 24, lab; 3 Малый лекторий, 36, regular.
Kits: 1 Набор оптики; 2 Набор микроскопии.
Protocols: 1 Оптика (approved); 2 Микроскопия (approved); 3 Опыт с поляризацией (not approved). Provide relevant preparation checklists.
Events:
1 Куда исчезает свет? / talk / 45 min / 75 seats / scheduled in room 1 at 10:00.
2 Лаборатория цвета / lab / 60 min / 24 seats / protocol 1 kit 1 / scheduled in room 2 at 10:30.
3 Как слышит город / talk / 45 min / 30 seats / scheduled in room 3 at 11:00.
4 Микромир в деталях / lab / 60 min / 20 seats / protocol 2 kit 2 / draft.
5 Город глазами спутника / talk / 45 min / 35 seats / draft.
6 Поляризация света / lab / 45 min / 12 seats / protocol 3 kit 1 / draft.
Use brief Russian descriptions. Drafts have null room and start; talks need no kit or protocol. Do not create any bookings.

## templates/schedule.html

Extend base.html. Use title and content blocks. Use a hero section with h1 containing Фестиваль науки «Спектр», intro paragraph and hero-copy wrapper. Add a section Программа, GET filters named day and room using days, rooms, day_filter and room_filter supplied by the schedule view. Keep selected values. List filtered items grouped by date with event-row, event-time, event-copy, event-meta and event-action. Show start/end HH:MM, location from room, event kind, title, description and free seats. Show a useful empty state. There is a global g.user with a role field and a global csrf token. The program endpoint is schedule and sign-in is login. For a visitor with a booking show Вы записаны and a POST cancel button. For a visitor with free seats show POST book button. Send hidden _csrf and use url_for('booking', event_id=item.id) with name="action", value="book"/"cancel". Anonymous users can follow a login link while seats are available. Do not expose booking actions to organizers.

## templates/unplaced.html

The organizer page includes this fragment with an `unplaced` list. Render nothing for an empty
list. Otherwise render the section heading Неразмещённые мероприятия and a list with one item per
entry. Each entry provides id, title and reasons (ordered Russian messages). Link each title to
url_for('edit_event', event_id=item.id) and show all reasons in order. Use the existing notice error
classes, one link per entry, with the title as its direct text and double-quoted href. Preserve Jinja escaping. The fragment must not extend base.html or emit a form.
