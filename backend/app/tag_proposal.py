"""Tag proposal: the RFID tags the design rules call for, worked out from the Elements (with their lines) and numbered from
the station's allotment chart.

What it proposes (each rule is the one the platform already checks):
  S  a signal foot tag at every signal, shunt signal, stop board and BSLB (a calling-on signal or a shunt signal that
     stands on a main signal's post shares that signal's tag)                                           H2.6
  N  an approach tag 200 m before each signal's foot tag, unless a tag already lies 150-250 m before it   H2.7
  T  a turnout tag at the centre of each set of points (midpoint of the A-end and B-end, 0.5 m rounds up)  DATA-TURNOUT
  G  a gate tag 600 m before an LC gate, on each main line that passes it                                  H2.9 (550-850 m)
  N  after an adjustment (A) tag in the register, the next two tags, 75 m apart from its ABS-2 (New-TAN rule)    TAN-3
  N  further tags so that no two consecutive tags on a line and direction are more than 1000 m apart       H2.5

  X  two exit tags into a loop line's siding, 50 and 80 m beyond the shunt signal that guards it
  N  an approach tag before a shunt signal that has no tag within 250 m, and a tag where the pointwork ends on the arrival
     side of a main line without a BSLB

What it does not propose, because the Elements do not say enough: exit tags elsewhere, dead stop (D), adjacent line (L) and adjustment
(A) tags, border tags, and duplicate tag pairs. A tag that already exists (the same type within a few metres on the line,
or the foot tag already linked to the signal) is never proposed again.

Numbers: DN lines take odd and UP lines even numbers (a COMMON LOOP: odd for S, N and G tags; a T tag follows the line its
points lead to). On each line they ascend in the direction of running, from the lowest number the allotment chart still
leaves free.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

APPROACH_M = 200
APPROACH_MIN_M = 150
APPROACH_MAX_M = 250
GATE_M = 600
MAX_GAP_M = 1000
COLOCATED_M = 3
SIDING_GUARD_M = 60              # the shunt signal guarding a siding stands this close to its points
EXIT_OFFSETS_M = (50, 80)        # the two exit tags, beyond that shunt signal (Aler R-839, R-841)
SIDING_N_M = 40                  # ... and the tag on the station side of it (Aler R-835)


@dataclass
class Proposed:
    tag_type: str
    location_m: int
    direction: str
    track_id: int | None
    linked_element_id: int | None = None
    why: str = ""
    number: int | None = None
    ref: str = ""
    parity_track: int | None = None          # the line whose parity the number follows (a T tag: the line its points lead to)
    exit_set: str | None = None              # an exit (X) tag: 1st / 2nd

    @property
    def legend(self) -> str:
        """As on the register and the layout: a turnout (T) tag is drawn as a rectangle, every other single tag as a triangle."""
        return "Rectangle" if self.tag_type == "T" else "Triangle"


@dataclass
class Proposal:
    tags: list[Proposed] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _half_up(x: float) -> int:
    return int(math.floor(x + 0.5))


POOL = 128                 # the size of a station's tag allotment that the sub-ranges below apply to
ADJ_LINE_M = 100           # the adjacent line (L) tag: this far beyond the advanced starter


def _pools(own: list[int]) -> dict:
    """How the team splits a station's 128 numbers (Aler 775-902: station main lines 775-825, loops and turnouts 826-859,
    the up block section 860-879, the down block section 880-902). Other sizes are used whole."""
    if len(own) != POOL:
        return {}
    lo = own[0]
    return {"main": (lo, lo + 50), "loop": (lo + 51, lo + 84), "UP block": (lo + 85, lo + 104), "DN block": (lo + 105, lo + 127)}


def propose_tags(station, elements: list, tags: list, free_numbers: list[int] | None,
                 neighbours: dict[str, list[int]] | None = None) -> Proposal:
    """station: domain.Station (tracks, dn_direction); elements / tags: the domain objects already in the registers."""
    from .adjustment import adjustments
    from .domain import expected_line_direction, is_signal_type, points_zone_end
    out = Proposal()
    tracks = {t.id: t for t in station.tracks}
    dn = getattr(station, "dn_direction", "Nominal") or "Nominal"
    up = "Reverse" if dn == "Nominal" else "Nominal"

    def line_type(tid):
        t = tracks.get(tid)
        return (t.line_type if t is not None else None) or ""

    def run_dir(e) -> str:
        d = (e.direction or "").strip().capitalize()
        if d == "Down":
            return dn
        if d == "Up":
            return up
        if d in ("Nominal", "Reverse"):
            return d
        x = expected_line_direction(line_type(e.track_id), dn)
        return x if x in ("Nominal", "Reverse") else "Nominal"

    existing = list(tags)
    made: list[Proposed] = []

    def taken(tag_type: str, m: float, tid, within: float = 2.0) -> bool:
        return any(t.tag_type == tag_type and abs(t.location_m - m) <= within and (tid is None or t.track_id in (None, tid))
                   for t in existing) or any(p.tag_type == tag_type and abs(p.location_m - m) <= within and p.track_id == tid
                                             for p in made)

    placed = [e for e in elements if e.track_id in tracks and e.location_m is not None]
    # ---- S: signal foot tags
    mains = [e for e in placed if is_signal_type(e.element_type) and e.element_type not in ("Shunt Signal", "Calling-on Signal")]
    signals_for_n: list[tuple] = []
    for e in sorted(placed, key=lambda e: (e.track_id, e.location_m)):
        t = e.element_type or ""
        board = t in ("BSLB Board", "Stop Board/Buffer Stop") or "Berthing" in t
        if not (is_signal_type(t) or board) or t == "Other Misc Signals":
            continue
        if t in ("Shunt Signal", "Calling-on Signal") and any(
                m is not e and m.track_id == e.track_id and abs(m.location_m - e.location_m) <= COLOCATED_M for m in mains):
            continue                                              # stands on a main signal's post: shares its tag
        d = run_dir(e)
        if board:                      # a BSLB / stop board tag is programmed against the line's running (R-785, R-792)
            x = expected_line_direction(line_type(e.track_id), dn)
            if x not in ("Nominal", "Reverse"):
                x = up if "UP" in line_type(e.track_id) else dn if "DN" in line_type(e.track_id) else None
            if x:
                d = "Reverse" if x == "Nominal" else "Nominal"
        if any(x.tag_type == "S" and x.linked_element_id == e.id for x in existing) or taken("S", e.location_m, e.track_id, 1):
            if not board:
                signals_for_n.append((e, d))                      # its foot tag is there: it still needs an approach tag
            continue
        made.append(Proposed("S", _half_up(e.location_m), d, e.track_id, e.id, f"foot tag of {e.element_ref}"))
        if (not board or t == "Stop Board/Buffer Stop") and t != "Shunt Signal":   # a stop board has one (R-794), a shunt none
            signals_for_n.append((e, d))
    # ---- N: after an adjustment tag, the New-TAN tags: at ABS-2 less (0.5 x section speed + 10) m, then as far again
    from .rules.engine import _params
    tan = _params("tan_after_a", None)
    reach, need = 0.5 * tan["max_speed_kmph"] + 10, int(tan["normal_tags"])
    for a in adjustments(existing, station.tracks, dn):
        sg = 1 if a.direction == "Nominal" else -1
        for k in range(1, need + 1):
            m = _half_up(a.abs2_m + sg * reach * k)
            if not taken("N", m, a.track_id, 5):
                made.append(Proposed("N", m, a.direction, a.track_id, None, f"tag {k} after adjustment tag {a.ref}"))
    # ---- N: approach tags 200 m before the signal's foot tag
    for e, d in signals_for_n:
        sg = 1 if d == "Nominal" else -1
        lo, hi = e.location_m - sg * APPROACH_MAX_M, e.location_m - sg * APPROACH_MIN_M
        lo, hi = min(lo, hi), max(lo, hi)
        starter = "Starter" in (e.element_type or "") and ("Advance" in e.element_type or "Intermediate" in e.element_type)
        if starter:
            lo, hi = (lo, e.location_m - sg * 1) if sg > 0 else (e.location_m + 1, hi)
            lo, hi = min(lo, hi), max(lo, hi)
        if any(lo <= t.location_m <= hi and t.track_id in (None, e.track_id) for t in existing) or any(
                lo <= p.location_m <= hi and p.track_id == e.track_id for p in made):
            continue                                              # a tag is already there to be the approach tag
        made.append(Proposed("N", _half_up(e.location_m - sg * APPROACH_M), d, e.track_id, None,
                             f"approach tag {APPROACH_M} m before {e.element_ref}"))
    # ---- L: the adjacent line information tag, 100 m beyond the advanced starter
    for e in placed:
        if "Advance" in (e.element_type or "") and "Starter" in e.element_type and line_type(e.track_id).endswith("MAIN"):
            d = run_dir(e)
            m = _half_up(e.location_m + (ADJ_LINE_M if d == "Nominal" else -ADJ_LINE_M))
            if not (any(t.tag_type == "L" and abs(t.location_m - m) <= 40 and t.track_id in (None, e.track_id) for t in existing)
                    or taken("L", m, e.track_id, 40)):
                made.append(Proposed("L", m, d, e.track_id, e.id, f"adjacent line tag {ADJ_LINE_M} m beyond {e.element_ref}"))
    # ---- T: turnout tags at the point centres
    for e in placed:
        if e.element_type != "Points / Turnout" or e.to_track_id not in tracks or getattr(e, "b_end_m", None) is None:
            continue
        m = _half_up((e.location_m + e.b_end_m) / 2)
        if any(t.tag_type == "T" and (t.linked_element_id == e.id or abs(t.location_m - m) <= 5) for t in existing) or \
                taken("T", m, e.to_track_id, 5):
            continue
        x = expected_line_direction(line_type(e.to_track_id), dn)
        d = x if x in ("Nominal", "Reverse") else up              # turnout tags run in the UP direction (the register's T tags)
        # drawn on the loop a loop turnout leads to; a crossover between two main lines stays on the line it is entered on
        on = e.to_track_id if "LOOP" in line_type(e.to_track_id) else e.track_id
        made.append(Proposed("T", m, d, on, e.id, f"turnout tag at the centre of {e.element_ref}",
                             parity_track=e.to_track_id))
    # ---- G: gate tags
    for e in placed:
        if e.element_type != "LC Gate":
            continue
        for tr in station.tracks:
            if (tr.line_type or "") not in ("DN MAIN", "UP MAIN", "DN LOOP", "UP LOOP") and tr.id != e.track_id:
                continue
            if not (tr.start_m <= e.location_m <= tr.end_m):
                continue
            d = expected_line_direction(tr.line_type, dn)
            d = d if d in ("Nominal", "Reverse") else run_dir(e)
            sg = 1 if d == "Nominal" else -1
            m = _half_up(e.location_m - sg * GATE_M)
            if any(t.tag_type == "G" and t.track_id in (None, tr.id) and abs(t.location_m - m) <= 100 for t in existing) or \
                    taken("G", m, tr.id, 100):
                continue
            made.append(Proposed("G", m, d, tr.id, e.id, f"gate tag {GATE_M} m before {e.element_ref} on {tr.name}"))
    # ---- N: no gap over 1000 m on a line and direction
    groups: dict[tuple, list[float]] = {}
    for t in existing:
        if t.track_id in tracks and t.direction in ("Nominal", "Reverse"):
            groups.setdefault((t.track_id, t.direction), []).append(t.location_m)
    for p in made:
        groups.setdefault((p.track_id, p.direction), []).append(p.location_m)
    for (tid, d), ms in groups.items():
        ms = sorted(set(ms))
        for a, b in zip(ms, ms[1:]):
            if b - a > MAX_GAP_M:
                n = math.ceil((b - a) / MAX_GAP_M) - 1
                step = (b - a) / (n + 1)
                for k in range(1, n + 1):
                    made.append(Proposed("N", _half_up(a + k * step), d, tid, None, f"a tag so that no gap exceeds {MAX_GAP_M} m"))
    # nothing outside the line it is on (the first distant of a block has no approach tag before it)
    made = [p for p in made if p.track_id in tracks and (p.tag_type == "T" or tracks[p.track_id].start_m - 1 <= p.location_m <= tracks[p.track_id].end_m + 1)]
    # ---- N: where the pointwork ends on the arrival side of a main line without a BSLB
    for tr in station.tracks:
        if (tr.line_type or "") not in ("DN MAIN", "UP MAIN"):
            continue
        d = expected_line_direction(tr.line_type, dn)
        m = points_zone_end(station, tr, placed, d)
        if m is not None and not any(abs(t.location_m - m) <= 20 and t.track_id in (None, tr.id) for t in existing) \
                and not any(abs(p.location_m - m) <= 20 and p.track_id == tr.id for p in made):
            made.append(Proposed("N", m, d, tr.id, None, "end of the pointwork: the block section's TIN runs up to here"))
    # ---- N: a shunt signal with no tag at all on its approach gets one 200 m before it
    for e in placed:
        if e.element_type != "Shunt Signal" or any(
                m.track_id == e.track_id and abs(m.location_m - e.location_m) <= COLOCATED_M for m in mains):
            continue
        d = run_dir(e)
        sg = 1 if d == "Nominal" else -1
        lo, hi = sorted((e.location_m - sg * APPROACH_MAX_M, e.location_m - sg * 1))
        if any(lo <= t.location_m <= hi and t.track_id in (None, e.track_id) for t in existing) or any(
                lo <= p.location_m <= hi and p.track_id == e.track_id for p in made):
            continue
        made.append(Proposed("N", _half_up(e.location_m - sg * APPROACH_M), d, e.track_id, None,
                             f"approach tag {APPROACH_M} m before {e.element_ref}"))
    # ---- X: two exit tags where a line runs on from its shunt signal into a siding
    for pt in placed:
        if pt.element_type != "Points / Turnout" or pt.to_track_id is not None or "LOOP" not in line_type(pt.track_id):
            continue
        guards = [e for e in placed if e.element_type == "Shunt Signal" and e.track_id == pt.track_id
                  and abs(e.location_m - pt.location_m) <= SIDING_GUARD_M]
        if not guards:
            out.warnings.append(f"{pt.element_ref} leads to a siding with no shunt signal beside it: enter its exit tags.")
            continue
        g = min(guards, key=lambda e: abs(e.location_m - pt.location_m))
        tr = tracks[pt.track_id]
        sg = 1 if abs(g.location_m - tr.end_m) <= abs(g.location_m - tr.start_m) else -1     # into the siding: off the line
        m = _half_up(g.location_m - sg * SIDING_N_M)
        if not any(abs(t.location_m - m) <= 20 and t.track_id in (None, pt.track_id) for t in existing):
            made.append(Proposed("N", m, "Reverse" if sg > 0 else "Nominal", pt.track_id, None,
                                 f"tag {SIDING_N_M} m on the station side of {g.element_ref}, which guards a siding"))
        for k, off in enumerate(EXIT_OFFSETS_M):
            m = _half_up(g.location_m + sg * off)
            if any(t.tag_type == "X" and abs(t.location_m - m) <= 20 for t in existing):
                continue
            made.append(Proposed("X", m, "Nominal" if sg > 0 else "Reverse", pt.track_id, None,
                                 f"exit tag {k + 1} into the siding of {pt.element_ref}, beyond {g.element_ref}",
                                 exit_set=("1st", "2nd")[k]))
    made = [p for p in made if p.track_id in tracks and (p.tag_type in ("T", "X") or tracks[p.track_id].start_m - 1 <= p.location_m <= tracks[p.track_id].end_m + 1)]
    # ---- numbers
    def order(p):
        """Numbers ascend along each line in its running direction (UP lines towards lower chainage); turnout tags come
        after the line tags, by the line the points lead to (common loop, up main, up loop), as on the Aler register."""
        if p.tag_type == "T":
            to = line_type(p.parity_track)
            rank = {"COMMON LOOP": 0, "UP MAIN": 1, "UP LOOP": 2, "DN LOOP": 3}.get(to, 4)
            return (1, rank, -p.location_m if to.startswith("UP LOOP") else p.location_m)
        lt = line_type(p.track_id)
        return (0, p.track_id, -p.location_m if lt.startswith("UP") else p.location_m)
    made.sort(key=order)
    used = {t.tag_number for t in existing if t.tag_number is not None}
    # a tag entered by hand may carry its number only in its ID ("R-862")
    used |= {int(m.group(1)) for t in existing for m in [re.match(r"^R-?(\d+)", (t.tag_ref or "").strip(), re.I)] if m}
    free = sorted(n for n in (free_numbers or []) if n not in used)
    if free_numbers is None:
        out.warnings.append("No allotment chart is loaded for this station, so the tags are not numbered: give each its R- "
                            "number from the chart.")
    pools = _pools(sorted(free_numbers or []) if free_numbers else [])
    advanced = {e.track_id: e for e in placed if "Advance" in (e.element_type or "") and "Starter" in e.element_type}

    def pool_for(p) -> tuple[str, int | None]:
        """(which sub-range, a number taken from the neighbour instead) for a proposed tag."""
        lt = line_type(p.track_id)
        if p.tag_type == "T" or "LOOP" in lt:
            return "loop", None
        tr = tracks[p.track_id]
        nominal = p.direction == "Nominal"
        run_up = (lt or "").startswith("UP")
        departing_end = max(tr.start_m, tr.end_m) if (not run_up) == (dn == "Nominal") else min(tr.start_m, tr.end_m)
        if abs(p.location_m - departing_end) <= 3 and neighbours:
            # the foot tag at the border the line leaves by is the first number of the next block section's own range
            side = "Higher km" if departing_end >= station.centre_line_m else "Lower km"
            nums = sorted(neighbours.get(side, []))
            want_even = lt.startswith("UP") != (dn == "Reverse")
            nums = [n for n in nums if (n % 2 == 0) == want_even and n not in used]
            if nums:
                return "", (nums[-1] if side == "Lower km" else nums[0])
        arriving_end = max(tr.start_m, tr.end_m) + min(tr.start_m, tr.end_m) - departing_end
        if run_up and p.tag_type == "S" and abs(p.location_m - arriving_end) <= 3 and pools:
            nums = [n for n in free if n % 2 == (0 if dn != "Reverse" else 1) and n >= pools["DN block"][0]]
            if nums:                                              # the up line's arrival border: the last number (R-902)
                free.remove(nums[-1])
                return "", nums[-1]
        adv = advanced.get(p.track_id)
        if adv is not None:
            ahead = p.location_m > adv.location_m if (adv.location_m >= station.centre_line_m) else p.location_m < adv.location_m
            if ahead:
                return ("DN block" if lt.startswith("DN") else "UP block"), None
        return "main", None

    for p in made:
        lt = line_type(p.parity_track if p.parity_track is not None else p.track_id)
        if p.tag_type == "T":                                     # a turnout tag takes the UP direction's (even) numbers
            want_even = True
        elif lt == "COMMON LOOP":
            want_even = False
        elif lt.startswith("UP"):
            want_even = True
        elif lt.startswith("DN"):
            want_even = False
        else:
            want_even = p.direction == up
        # parity follows the SCR rule by default; an ECR workspace (DN = Reverse) numbers the other way round
        if dn == "Reverse":
            want_even = not want_even
        if free_numbers is None:
            continue
        pool, given = pool_for(p) if station.centre_line_m is not None else ("main", None)
        if given is not None:
            p.number, p.ref = given, f"R-{given}"
            used.add(given)
            continue
        lo_n, hi_n = pools.get(pool, (None, None))
        pick = next((n for n in free if (n % 2 == 0) == want_even and (lo_n is None or lo_n <= n <= hi_n)), None)
        if pick is None:                                          # that sub-range is used up: the next free number
            pick = next((n for n in free if (n % 2 == 0) == want_even), None)
        if pick is None:
            out.warnings.append(f"No free {'even' if want_even else 'odd'} number is left in the allotment chart for the "
                                f"{p.tag_type} tag at {p.location_m} m ({tracks[p.track_id].name}): not numbered.")
            continue
        free.remove(pick)
        p.number, p.ref = pick, f"R-{pick}"
    out.tags = made
    return out
