"""Воспроизводимое сравнение базового и улучшенного расписаний."""

import csv
import json
import platform
import statistics
from itertools import combinations
from pathlib import Path
from time import perf_counter

from scheduler import audit, build

DAY = "2027-06-12"


def dataset(size, scarce=False):
    start = DAY + "T09:00"
    close = DAY + ("T10:00" if scarce else "T18:00")
    specs = [(130, 0), (28, 1), (120, 0), (55, 1), (34, 0), (65, 0)]
    if scarce:
        specs = [(28, 1)]
    rooms = [dict(id=i, capacity=capacity, lab=lab, opens=start, closes=close)
             for i, (capacity, lab) in enumerate(specs, 1)]
    kits = {i: dict(id=i, opens=start, closes=close) for i in range(1, 2 if scarce else 4)}
    protocols = {1: {"approved":1}}
    events = []
    for i in range(size):
        lab = scarce or i % 4 == 0
        seats = (12, 20, 26, 18)[i % 4] if lab else (32, 45, 60, 90, 25)[i % 5]
        events.append(dict(id=i+1, title=f"Событие {i+1}", day=DAY,
                           duration=45 if scarce else (30, 45, 60)[i % 3],
                           seats=seats, kind="lab" if lab else "talk",
                           protocol_id=1 if lab else None,
                           kit_id=(i // 4) % len(kits) + 1 if lab else None))
    return events, rooms, kits, protocols


def independent_check(items, events, rooms, kits, protocols):
    """Независимая проверка ограничений по входным объектам и результату."""
    events_by_id = {item["id"]: item for item in events}
    rooms_by_id = {item["id"]: item for item in rooms}
    assert len({item["id"] for item in items}) == len(items)
    for item in items:
        event = events_by_id[item["id"]]
        room = rooms_by_id[item["room_id"]]
        assert room["capacity"] >= event["seats"]
        assert room["opens"] <= item["start"] < item["end"] <= room["closes"]
        assert event["day"] + "T09:00" <= item["start"] < item["end"] <= event["day"] + "T18:00"
        if event["kind"] == "lab":
            kit = kits[event["kit_id"]]
            assert room["lab"] and protocols[event["protocol_id"]]["approved"]
            assert kit["opens"] <= item["start"] < item["end"] <= kit["closes"]
    for first, second in combinations(items, 2):
        if first["start"] < second["end"] and second["start"] < first["end"]:
            assert first["room_id"] != second["room_id"]
            assert first["kit_id"] is None or first["kit_id"] != second["kit_id"]


def measure(repeats=7):
    raw = []
    summary = []
    for size, scarce in [(12, False), (32, False), (64, False), (4, True)]:
        group = "дефицит" if scarce else "обычный"
        events, rooms, kits, protocols = dataset(size, scarce)
        for mode in ("base", "improved"):
            build(events, rooms, kits, protocols, optimized=(mode == "improved"))
            times = []
            for repetition in range(1, repeats+1):
                start = perf_counter()
                result, missed = build(events, rooms, kits, protocols,
                                       optimized=(mode == "improved"))
                elapsed = (perf_counter() - start) * 1000
                times.append(elapsed)
                independent_check(result, events, rooms, kits, protocols)
                assert len(result) + len(missed) == len(events)
                violations = audit(result, rooms, kits, protocols)
                assert sum(violations.values()) == 0
                raw.append({"dataset":group, "events":size, "rooms":len(rooms), "kits":len(kits),
                            "mode":mode, "repeat":repetition, "ms":round(elapsed, 6),
                            "placed":len(result), "missed":len(missed),
                            "completeness":round(100*len(result)/size, 2),
                            "seat_waste":sum(slot["waste"] for slot in result), **violations})
            summary.append({**raw[-1], "ms":round(statistics.median(times), 6)})
            summary[-1].pop("repeat")
    return raw, summary


def main():
    raw, summary = measure()
    target = Path(__file__).resolve().parent / "docs"
    target.mkdir(exist_ok=True)
    with (target / "benchmark.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(raw[0]))
        writer.writeheader()
        writer.writerows(raw)
    details = {"environment":f"{platform.system()} {platform.release()}, {platform.machine()}, "
                             f"Python {platform.python_version()}",
               "repeats":7, "warmups":1, "measurements":summary}
    (target / "benchmark.json").write_text(json.dumps(details, ensure_ascii=False, indent=2) + "\n")
    for row in summary:
        print(row["dataset"], row["events"], row["mode"], f"{row['ms']:.2f} мс",
              f"{row['placed']}/{row['events']}", f"резерв {row['seat_waste']}")


if __name__ == "__main__":
    main()
