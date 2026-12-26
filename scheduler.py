"""Построение расписания на сетке 15 минут по местному времени Москвы."""

from collections import defaultdict
from datetime import datetime, timedelta
from itertools import chain

from conflicts import pair_conflicts

STEP = timedelta(minutes=15)
MAX_RELOCATION_PROBES = 24
MESSAGES = {
    "capacity": "Недостаточно мест на площадке",
    "lab": "Практикуму нужна оборудованная лаборатория",
    "protocol": "Протокол практикума ещё не утверждён",
    "room_hours": "Площадка закрыта в выбранное время",
    "kit_hours": "Комплект недоступен в выбранное время",
    "day": "Время должно приходиться на день мероприятия и сетку 15 минут",
    "room_busy": "Площадка уже занята",
    "kit_busy": "Комплект уже используется",
}


def stamp(value):
    return datetime.fromisoformat(value)


def iso(value):
    return value.isoformat(timespec="minutes")


def finish(event, start):
    return iso(stamp(start) + timedelta(minutes=event["duration"]))


def room_conflicts(event, room):
    issues = []
    if room["capacity"] < event["seats"]:
        issues.append("capacity")
    if event["kind"] == "lab" and not room["lab"]:
        issues.append("lab")
    return issues


def protocol_pending(event, protocols):
    return event["kind"] == "lab" and not protocols[event["protocol_id"]]["approved"]


def static_conflicts(event, room, start, kits, protocols):
    end = finish(event, start)
    day = event["day"]
    point = stamp(start)
    issues = room_conflicts(event, room)
    if start[:10] != day or end > day + "T18:00" or start < day + "T09:00" or point.minute % 15:
        issues.append("day")
    if protocol_pending(event, protocols):
        issues.append("protocol")
    if not room["opens"] <= start < end <= room["closes"]:
        issues.append("room_hours")
    kit = kits.get(event["kit_id"])
    if kit and not kit["opens"] <= start < end <= kit["closes"]:
        issues.append("kit_hours")
    return issues


def placement(event, room, start):
    return dict(event, room_id=room["id"], start=start, end=finish(event, start),
                waste=room["capacity"] - event["seats"])


def validate(event, room, start, occupied, kits, protocols):
    issues = static_conflicts(event, room, start, kits, protocols)
    proposal = placement(event, room, start)
    for other in occupied:
        if other["id"] != event["id"]:
            issues.extend(pair_conflicts(proposal, other))
    return sorted(set(issues))


def day_intervals(day, duration):
    opens = stamp(day + "T09:00")
    grid = [iso(opens + index * STEP) for index in range(37)]
    length = duration // 15
    return tuple(zip(grid, grid[length:]))


def candidates(event, rooms, kits, protocols, intervals):
    if protocol_pending(event, protocols):
        return [], {"protocol"}
    eligible_rooms = []
    rejected = set()
    for room in rooms:
        issues = room_conflicts(event, room)
        if issues:
            rejected.update(issues)
        else:
            eligible_rooms.append(room)
    if not eligible_rooms:
        return [], rejected

    kit = kits.get(event["kit_id"])
    room_slot_exists = False
    slots = []
    for room in eligible_rooms:
        for start, end in intervals:
            if not room["opens"] <= start < end <= room["closes"]:
                continue
            room_slot_exists = True
            if kit and not kit["opens"] <= start < end <= kit["closes"]:
                continue
            slots.append(dict(event, room_id=room["id"], start=start, end=end,
                              waste=room["capacity"] - event["seats"]))
    if slots:
        return slots, set()
    return [], {"kit_hours" if room_slot_exists else "room_hours"}


class Occupancy:
    """Ищет пары только среди событий того же дня и ресурса."""

    def __init__(self, slots):
        self.rooms = defaultdict(list)
        self.kits = defaultdict(list)
        for slot in slots:
            self.add(slot)

    def resource_lists(self, slot):
        day = slot["start"][:10]
        yield self.rooms[day, slot["room_id"]]
        if slot["kit_id"] is not None:
            yield self.kits[day, slot["kit_id"]]

    def add(self, slot):
        for resource in self.resource_lists(slot):
            resource.append(slot)

    def remove(self, slot):
        for resource in self.resource_lists(slot):
            resource.remove(slot)

    def related(self, slot):
        day = slot["start"][:10]
        return chain(self.rooms.get((day, slot["room_id"]), ()),
                     self.kits.get((day, slot["kit_id"]), ()))

    def conflicts(self, slot):
        for other in self.related(slot):
            yield from pair_conflicts(slot, other)

    def available(self, slot):
        return next(self.conflicts(slot), None) is None

    def blockers(self, slot):
        seen = set()
        for other in self.related(slot):
            identity = other["id"]
            if identity not in seen and pair_conflicts(slot, other):
                yield identity
                seen.add(identity)


def compact_slot_key(slot):
    return slot["waste"], slot["start"], slot["room_id"]


def fit_missing(options, placements, occupied, target_id):
    """Пробует разместить черновик с переносом максимум одного другого черновика."""
    probes = 0
    for slot in options[target_id]:
        blockers = occupied.blockers(slot)
        blocking_id = next(blockers, None)
        if blocking_id is None:
            occupied.add(slot)
            placements[target_id] = slot
            return
        if blocking_id not in placements or next(blockers, None) is not None:
            continue
        if probes == MAX_RELOCATION_PROBES:
            continue
        probes += 1
        original = placements[blocking_id]
        occupied.remove(original)
        occupied.add(slot)
        alternative = next((candidate for candidate in options[blocking_id]
                            if occupied.available(candidate)), None)
        if alternative is not None:
            occupied.add(alternative)
            placements[blocking_id] = alternative
            placements[target_id] = slot
            return
        occupied.remove(slot)
        occupied.add(original)


def refine(result, order, options, pinned):
    """Повышает полноту, затем сокращает резерв при той же полноте."""
    order = tuple(order)
    placements = {slot["id"]: slot for slot in result}
    occupied = Occupancy(chain(pinned, result))
    for identity in order:
        if identity not in placements:
            fit_missing(options, placements, occupied, identity)

    for current in sorted(placements.values(), key=compact_slot_key, reverse=True):
        choices = options[current["id"]]
        if choices[0]["waste"] == current["waste"]:
            continue
        occupied.remove(current)
        best = current
        for candidate in choices:
            if candidate["waste"] >= current["waste"]:
                break
            if occupied.available(candidate):
                best = candidate
                break
        occupied.add(best)
        placements[current["id"]] = best

    # Переносы могли освободить окно для черновика, проверенного раньше.
    for identity in order:
        if identity in placements:
            continue
        slot = next((slot for slot in options[identity] if occupied.available(slot)), None)
        if slot is not None:
            occupied.add(slot)
            placements[identity] = slot
    return list(placements.values())

def build(events, rooms, kits, protocols, pinned=(), optimized=True, *, comparison=None):
    """Сохраняет закреплённые слоты и возвращает новые слоты с отказами."""
    pinned = tuple(pinned)
    intervals_by_shape = {}
    slots_by_id = {}
    rejected_by_id = {}
    for event in events:
        shape = event["day"], event["duration"]
        if shape not in intervals_by_shape:
            intervals_by_shape[shape] = day_intervals(*shape)
        slots, rejected = candidates(event, rooms, kits, protocols, intervals_by_shape[shape])
        slots_by_id[event["id"]] = slots
        rejected_by_id[event["id"]] = rejected

    def run(order, options):
        occupied = Occupancy(pinned)
        new = []
        for event in order:
            for slot in options[event["id"]]:
                if occupied.available(slot):
                    occupied.add(slot)
                    new.append(slot)
                    break
        return new

    first_fit_options = {identity: sorted(slots, key=lambda s: (s["start"], s["room_id"]))
                         for identity, slots in slots_by_id.items()}
    baseline = run(sorted(events, key=lambda e: e["id"]), first_fit_options)
    result = baseline
    if optimized:
        constrained_order = sorted(events, key=lambda e: (
            len(slots_by_id[e["id"]]), -e["duration"], e["id"]))
        compact_options = {identity: sorted(slots, key=compact_slot_key)
                           for identity, slots in slots_by_id.items()}
        proposed = run(constrained_order, compact_options)
        result = min((baseline, proposed), key=lambda items: (
            -len(items), sum(slot["waste"] for slot in items)))
        result = refine(result, (event["id"] for event in constrained_order),
                        compact_options, pinned)

    if comparison is not None:
        for label, slots in (("base", baseline), ("plan", result)):
            comparison[label] = {
                "placed": len(slots),
                "reserve": sum(slot["waste"] for slot in slots),
            }

    placed_ids = {slot["id"] for slot in result}
    occupied = Occupancy(chain(pinned, result))
    unplaced = []
    for event in events:
        event_id = event["id"]
        if event_id in placed_ids:
            continue
        choices = slots_by_id[event_id]
        codes = ({code for slot in choices for code in occupied.conflicts(slot)}
                 if choices else rejected_by_id[event_id])
        unplaced.append({"id": event_id, "title": event["title"],
                         "reasons": [MESSAGES[code] for code in sorted(codes)] or
                                    ["Добавьте площадку с подходящими параметрами"]})
    return result, unplaced


def audit(schedule, rooms, kits, protocols):
    """Возвращает количество нарушений по типам, включая попарные."""
    rooms_by_id = {room["id"]: room for room in rooms}
    counts = dict.fromkeys(MESSAGES, 0)
    for index, event in enumerate(schedule):
        for code in static_conflicts(event, rooms_by_id[event["room_id"]],
                                     event["start"], kits, protocols):
            counts[code] += 1
        for other in schedule[:index]:
            for code in pair_conflicts(event, other):
                counts[code] += 1
    return counts
