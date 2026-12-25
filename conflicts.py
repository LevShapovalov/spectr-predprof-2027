"""Конфликты между двумя размещениями."""

def pair_conflicts(first, second):
    if first["end"] <= second["start"] or second["end"] <= first["start"]:
        return []
    conflicts = []
    if first["room_id"] == second["room_id"]:
        conflicts.append("room_busy")
    if first["kit_id"] is not None and first["kit_id"] == second["kit_id"]:
        conflicts.append("kit_busy")
    return conflicts
