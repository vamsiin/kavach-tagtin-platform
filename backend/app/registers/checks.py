"""Values that can never be right in a register row, refused when the row is entered (verification still applies the
layout rules to what is accepted)."""
from __future__ import annotations

from ..allotment.ranges import TAG_MAX, TIN_MAX

FAR_M = 100_000          # no part of a station layout, its block sections included, is this far from the centre line


def chainage_problems(centre_m: float | None, **values) -> list[str]:
    out = []
    for label, v in values.items():
        if v is None:
            continue
        name = {"location_m": "Chainage", "abs2_m": "ABS-2", "start_m": "TIN start", "end_m": "TIN end",
                "b_end_m": "B-end chainage"}.get(label, label)
        if v < 0:
            out.append(f"{name} {v:g} m cannot be negative")
        elif centre_m and abs(v - centre_m) > FAR_M:           # 0 = centre not set
            out.append(f"{name} {v:g} m is more than {FAR_M // 1000} km from the station centre ({centre_m:g} m): "
                       f"chainages are in metres")
    return out


def is_untouched_proposal(tag) -> bool:
    return not tag.hand_edited and (tag.remarks or "").startswith("Proposed by the tag rules")


def displaced_proposals(station, data: dict, existing_id: int | None = None) -> list:
    """Tags the app only proposed that hold the ID or number a person is now entering: the person's tag replaces them."""
    ref, number = (data.get("tag_ref") or "").strip().upper(), data.get("tag_number")
    return [t for t in station.tags if t.id != existing_id and is_untouched_proposal(t)
            and (t.tag_ref.strip().upper() == ref or (number is not None and t.tag_number == number))]


def tag_problems(station, data: dict, existing_id: int | None = None) -> list[str]:
    out = chainage_problems(station.centre_line_m, location_m=data.get("location_m"), abs2_m=data.get("abs2_m"))
    number, ref = data.get("tag_number"), (data.get("tag_ref") or "").strip()
    # a tag only proposed by the app gives way to what a person enters: Fill Registers renumbers it
    others = [t for t in station.tags if t.id != existing_id and not is_untouched_proposal(t)]
    if not ref:
        out.append("Tag ID is empty")
    elif any(t.tag_ref.strip().upper() == ref.upper() for t in others):
        out.append(f"Tag ID {ref} is already in the register")
    if number is not None:
        if not 1 <= number <= TAG_MAX:
            out.append(f"Tag number {number} outside 1-{TAG_MAX}")
        elif any(t.tag_number == number for t in others):
            out.append(f"Tag number {number} is already used on this station")
    if data.get("tag_type") == "A" and data.get("abs2_m") is None:
        out.append("An adjustment (A) tag needs both locations: ABS-1 (chainage) and ABS-2")
    return out


def tin_problems(station, data: dict) -> list[str]:
    out = chainage_problems(station.centre_line_m, start_m=data.get("start_m"), end_m=data.get("end_m"))
    number = data.get("tin_no")
    if number is not None and not 1 <= number <= TIN_MAX:
        out.append(f"TIN number {number} outside 1-{TIN_MAX}")
    return out
