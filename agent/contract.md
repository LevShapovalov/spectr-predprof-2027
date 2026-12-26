# Контракт модулей для установки

The project is a Russian science festival. The Flask handlers and base.html already exist, so match the interfaces below. The SQL schema follows the contract.

## conflicts.py

Export pair_conflicts(first, second). Each mapping has ISO minute strings start and end, numeric room_id and nullable kit_id. Compare half-open time intervals. Return a list in this order: "room_busy" if intervals overlap and rooms match; "kit_busy" if intervals overlap and the same non-None kit is used. Distinct rooms can still conflict on a kit. Slots sharing only a boundary do not conflict.

## demo_data.py

Implement a compact Python SQLite demo loader. Export DEMO_DAY = "2027-06-12" and seed(db, password_hash, days=DEMO_DAY). Use caller transaction; raise ValueError if SELECT 1 FROM users LIMIT 1 finds an existing user.
Read the prepared UTF-8 JSON dataset from Path(__file__).resolve().parent / "agent" / "fixtures.json" at runtime. It is a dict keyed by table names. Each value is a list of nonempty row arrays matching ALL SQL columns in order, including primary keys. Insert tables in this fixed order: users (5 columns), rooms (6), kits (4), protocols (4), events (12).
For each string cell substitute literal {day} with days and {password_hash} with password_hash. Keep integers and None intact. Use db.executemany with bound question mark placeholders matching row width. No inline data or schema, no commits. Keep under 25 lines.

## templates/schedule.html

Implement the actual schedule page using existing UI macros from program.html. Extend base.html and import "program.html" as ui WITH CONTEXT (required for csrf, selection and g.user). Title block Программа. In block content:
- Render ui.festival(days), then section containing GET form class="filters" action="{{ url_for('schedule') }}". Call ui.heading(items|length, available) inside it, followed by div class="filter-bar" containing ui.formats(kind) and the two filter dropdowns, then noscript submit button Показать.
- Implement the date and venue filters yourself. Use Jinja call blocks ui.dropdown('day','Дата','calendar') and ui.dropdown('room','Площадка','hall'). Each macro renders the select itself. Supply only its option tags in the call body, with empty value options Все даты and Все площадки. Use days (ISO strings, ru_date filter for display) and rooms (room.id, room.name). Preserve selected states comparing day to day_filter and room.id|string to room_filter.
- After closing the form, inside div id="results" group items by 'day', call ui.date_rule(day) per date and ui.event_row(item) for each item of that date. The latter implements role-specific controls and CSRF. If there are no items render ui.empty(). No inline script or CSS.

## templates/unplaced.html

The organizer page includes this fragment with an `unplaced` list. Render nothing for an empty
list. Otherwise render the section heading Неразмещённые мероприятия and a list with one item per
entry. Each entry provides id, title and reasons (ordered Russian messages). Link each title to
url_for('edit_event', event_id=item.id) and show all reasons in order. Use the existing notice error
classes, one link per entry, with the title as its direct text and double-quoted href. Preserve Jinja escaping. The fragment must not extend base.html or emit a form.
