"""Adjustment (A) tags. At an A tag the chainage jumps: ABS-1 is where the tag physically stands, ABS-2 the corrected
location it reports. Everything on that line beyond it, in the direction of running, is registered at corrected locations
(Aler: R-862 at 261083 / 261144, so a signal 257965 m by the survey's distances is registered 61 m higher)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Adjustment:
    ref: str
    track_id: int
    direction: str                 # the running direction at the tag: "Reverse" = towards lower chainage
    abs1_m: float
    abs2_m: float

    def beyond(self, m: float) -> bool:
        return m < self.abs1_m if self.direction == "Reverse" else m > self.abs1_m


def adjustments(tags, tracks, dn_direction: str = "Nominal") -> list[Adjustment]:
    """The A tags that carry both locations and stand on a line, in the order a train meets them."""
    from .domain import expected_line_direction
    lines = {t.id: (t.line_type or "") for t in tracks}
    out = []
    for t in tags:
        if t.tag_type != "A" or t.abs2_m is None or t.track_id not in lines:
            continue
        d = t.direction if t.direction in ("Nominal", "Reverse") else expected_line_direction(lines[t.track_id], dn_direction)
        if d in ("Nominal", "Reverse"):
            out.append(Adjustment(t.tag_ref, t.track_id, d, float(t.location_m), float(t.abs2_m)))
    return sorted(out, key=lambda a: -a.abs1_m if a.direction == "Reverse" else a.abs1_m)


def corrected(items: list[Adjustment], track_id, m: float) -> tuple[float, list[str]]:
    """(the location to register for a physical location on a line, the A tags that moved it)."""
    moved = []
    for a in items:
        if a.track_id == track_id and a.beyond(m):
            m += a.abs2_m - a.abs1_m
            moved.append(a.ref)
    return m, moved
