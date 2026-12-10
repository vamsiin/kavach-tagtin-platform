"""TIN proposal: the TINs (track identification numbers) a station layout needs, worked out from the Elements (with lines),
the borders and the allotment chart.

How the Aler register is built, and what this repeats:
  block TINs    one per line of each neighbouring block section, from the neighbour's border to the station's inner limit: on
                the line trains arrive by, to the Home signal (or the BSLB where there is one); on the line they depart by, to
                the Advanced Starter. The numbers are the neighbour's allotment (Aler-PBP-IB 217-220, Aler-WP-IB 221-224): the
                departing line takes the lower number.
  station TINs  each line between those limits, cut at every stop signal, shunt signal, stop board and BSLB on it; a loop is
                cut at its signals the same way. The numbers are the station's own allotment, in order along the direction
                of running; the colours differ between neighbours (consecutive on a line, or either side of points).

A loop's end beyond its last signal or stop board shares the TIN of the line its points join it to. What it does not do,
because the interlocking decides it: bifurcate a TIN at a turnout for the permitted routes -- the designer sets
those from the ToC (a points' "TIN on A half / B half"). Each proposed TIN is a single piece of one line.
"""
from __future__ import annotations

from dataclasses import dataclass, field

STATION_COLOURS = ["Yellow", "Blue", "Light Blue", "Pink", "Violet", "Magenta", "Brown", "Olive"]
BLOCK_COLOURS = ["Orange", "Dark Green", "Light Green", "Red", "Maroon"]
MIN_PIECE_M = 20
STATION_POOL = 24


@dataclass
class ProposedTin:
    tin_no: int | None
    section_type: str
    start_m: float
    end_m: float
    track_id: int
    color: str = ""
    why: str = ""
    direction: str | None = None       # the direction of the line it is on: Nominal / Reverse, Both for a common loop
    adj: object = None                 # a block TIN: the neighbouring station it serves
    arriving: bool = False             # a block TIN: on the line trains arrive by


@dataclass
class TinProposal:
    tins: list[ProposedTin] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _spaced(cuts: list[float], lo: float, hi: float) -> list[float]:
    """Cuts closer than a minimum piece to the previous one (two signals a few metres apart) are one cut."""
    out: list[float] = []
    for m in sorted(cuts):
        if (not out or m - out[-1] >= MIN_PIECE_M) and m - lo >= MIN_PIECE_M and hi - m >= MIN_PIECE_M:
            out.append(m)
    return out


def propose_tins(station, elements: list, tins: list, own_numbers: list[int] | None,
                 adjacent_numbers: dict[str, list[int]] | None = None) -> TinProposal:
    """station: domain.Station (tracks, adjacent with borders, dn_direction); own_numbers: the station's TIN allotment;
    adjacent_numbers: {adjacent station name: its TIN allotment (the block TINs)}."""
    from .domain import expected_line_direction, is_signal_type, points_zone_end
    out = TinProposal()
    tracks = {t.id: t for t in station.tracks if t.is_kavach}
    dn = getattr(station, "dn_direction", "Nominal") or "Nominal"
    have = {t.track_id for t in tins}
    els = [e for e in elements if e.track_id in tracks and e.location_m is not None]
    used = {t.tin_no for t in tins}

    def lt(tid):
        return (tracks[tid].line_type or "") if tid in tracks else ""

    def stops(tid):
        """Where a station TIN on this line is cut: its signals, shunt signals, stop boards and BSLB."""
        pts = []
        for e in els:
            t = e.element_type or ""
            if e.track_id != tid or t in ("Calling-on Signal",):
                continue
            if (is_signal_type(t) and "Distant" not in t) or t in ("BSLB Board", "Stop Board/Buffer Stop") or "Berthing" in t:
                pts.append(e.location_m)
        return sorted(set(pts))

    def pick(tid, kinds, near=None):
        cands = [e for e in els if e.track_id == tid and any(k in (e.element_type or "") for k in kinds)]
        if near is not None:
            cands.sort(key=lambda e: abs(e.location_m - near))
        return cands

    pieces: list[ProposedTin] = []
    skipped: set[int] = set()
    mains = [t for t in station.tracks if t.id in tracks and lt(t.id) in ("DN MAIN", "UP MAIN")]
    centre = station.centre_line_m
    block_for: dict[tuple[int, str], ProposedTin] = {}
    for t in mains:
        if t.id in have:
            skipped.add(t.id)
            continue
        run = expected_line_direction(lt(t.id), dn)
        sg = 1 if run == "Nominal" else -1
        lo_side, hi_side = (t.start_m, t.end_m)
        # arrival side is behind the line's running direction, departure side ahead
        arr_border, dep_border = (lo_side, hi_side) if sg > 0 else (hi_side, lo_side)
        borders = {}
        for a in station.adjacent:
            for b in a.borders:
                if b.track_id == t.id:
                    borders[a.side] = (a, b.border_m)
        arr_side = "Lower km" if sg > 0 else "Higher km"
        dep_side = "Higher km" if sg > 0 else "Lower km"
        # inner limits: arrival = BSLB, else Home; departure = Advanced Starter
        bs = pick(t.id, ["BSLB"], centre)
        home = pick(t.id, ["Home"], centre)
        adv = pick(t.id, ["Advance"], centre)
        adv = [e for e in adv if "Starter" in e.element_type]
        arr_inner = (bs or home)[0].location_m if (bs or home) else None
        clear = points_zone_end(station, t, els, run)
        if clear is not None:
            arr_inner = clear
        dep_inner = adv[0].location_m if adv else None
        if arr_inner is None:
            out.warnings.append(f"{t.name}: no BSLB or Home signal, so no arrival limit for the block TIN or the station TINs.")
        if dep_inner is None:
            out.warnings.append(f"{t.name}: no Advanced Starter, so no departure limit for the block TIN or the station TINs.")
        for side, inner, arriving in ((arr_side, arr_inner, True), (dep_side, dep_inner, False)):
            if inner is None:
                continue
            a_b = borders.get(side)
            if a_b is None:
                out.warnings.append(f"{t.name}: no border line with the {side.lower()} neighbour, so no block TIN on that side.")
                continue
            a, border = a_b
            lo, hi = sorted((border, inner))
            if hi - lo < MIN_PIECE_M:
                continue
            p = ProposedTin(None, "Block", lo, hi, t.id,
                            why=f"block section with {a.name}: border to the {'Home signal / BSLB' if arriving else 'Advanced Starter'}")
            block_for[(id(a), "arr" if arriving else "dep")] = p
            p.adj, p.arriving = a, arriving
            pieces.append(p)
        if arr_inner is not None and dep_inner is not None:
            lo, hi = sorted((arr_inner, dep_inner))
            cuts = _spaced([m for m in stops(t.id) if lo + MIN_PIECE_M <= m <= hi - MIN_PIECE_M], lo, hi)
            edges = [lo] + cuts + [hi]
            seq = list(zip(edges, edges[1:]))
            for a, b in seq:
                pieces.append(ProposedTin(None, "Station", a, b, t.id, why=f"{t.name} between its signals"))
    for t in station.tracks:
        if t.id not in tracks or lt(t.id) in ("DN MAIN", "UP MAIN"):
            continue
        if t.id in have:
            skipped.add(t.id)
            continue
        cuts = _spaced([m for m in stops(t.id) if t.start_m + MIN_PIECE_M <= m <= t.end_m - MIN_PIECE_M], t.start_m, t.end_m)
        edges = [t.start_m] + cuts + [t.end_m]
        # points that lead to no recorded line are a siding: what lies beyond its first signal is outside KAVACH, no TIN
        sidings = [e.location_m for e in els if e.element_type == "Points / Turnout" and e.track_id == t.id and e.to_track_id is None]
        for a, b in zip(edges, edges[1:]):
            if sidings and b >= t.end_m - 1 and a >= min(sidings) - 1:
                continue
            pieces.append(ProposedTin(None, "Station", a, b, t.id, why=f"{t.name} between its signals"))
    if skipped:
        out.warnings.append("Lines that already have TINs were left alone: " + ", ".join(sorted(tracks[i].name for i in skipped)))
    # ---- block numbers: the departing line takes the lower number of the neighbour's allotment
    by_adj: dict[int, list[ProposedTin]] = {}
    for p in pieces:
        if p.section_type == "Block":
            by_adj.setdefault(id(p.adj), []).append(p)
    for _, ps in by_adj.items():
        a = ps[0].adj
        nums = sorted(n for n in (adjacent_numbers or {}).get(a.name, []) if n not in used)
        ps.sort(key=lambda p: (p.arriving, p.start_m))
        for p, n in zip(ps, nums):
            p.tin_no = n
            used.add(n)
        if len(nums) < len(ps):
            out.warnings.append(f"{a.name}: the allotment chart gives {len(nums)} free block TIN number(s) for {len(ps)} block "
                                f"TIN(s): the rest are not numbered.")
    # ---- station numbers: ascending along each line in its running direction, from the station's own allotment
    free = sorted(n for n in (own_numbers or []) if n not in used)
    if own_numbers is None:
        out.warnings.append("No allotment chart is loaded for this station, so the TINs are not numbered.")
    # a loop's short end beyond its last signal or stop board, joined to another line by points, is one TIN with that line
    # (Aler TIN 169, 177); an end with a sand hump keeps its own (188)
    joined: list[tuple[ProposedTin, ProposedTin]] = []
    for p in pieces:
        tr = tracks[p.track_id]
        if p.section_type != "Station" or "LOOP" not in lt(p.track_id) or not (p.start_m <= tr.start_m + 1 or p.end_m >= tr.end_m - 1):
            continue
        if any(e.element_type == "Sand Hump" and e.track_id == p.track_id and p.start_m - 25 <= e.location_m <= p.end_m + 25
               for e in els):
            continue
        for e in els:
            if e.element_type != "Points / Turnout" or e.to_track_id != p.track_id or getattr(e, "b_end_m", None) is None \
                    or not p.start_m - 1 <= e.b_end_m <= p.end_m + 1:
                continue
            main = next((q for q in pieces if q.section_type == "Station" and q.track_id == e.track_id
                         and q.start_m - 1 <= e.location_m <= q.end_m + 1), None)
            if main is not None:
                joined.append((p, main))
                break
    stubs = {id(p) for p, _ in joined}
    order = sorted((p for p in pieces if p.section_type == "Station" and id(p) not in stubs),
                   key=lambda p: (p.track_id, p.start_m if expected_line_direction(lt(p.track_id), dn) != "Reverse" else -p.end_m))
    if own_numbers is not None:
        # how the team splits a station's 24 numbers (Aler 169-192): DN main from the first, UP main from the ninth, the
        # loops (common loop first) from the seventeenth; an allotment of another size is used in one run
        own = sorted(own_numbers)
        split = len(own) == STATION_POOL
        order.sort(key=lambda p: (0 if lt(p.track_id) == "DN MAIN" else 1 if lt(p.track_id) == "UP MAIN" else
                                  2 if lt(p.track_id) == "COMMON LOOP" else 3) if split else 0)
        for p in order:
            first = own[0] + (0 if lt(p.track_id) == "DN MAIN" else 8 if lt(p.track_id) == "UP MAIN" else 16) if split else 0
            pick = next((n for n in free if n >= first), free[0] if free else None)
            if pick is not None:
                free.remove(pick)
                p.tin_no = pick
            else:
                out.warnings.append(f"No free station TIN number is left in the allotment chart for {tracks[p.track_id].name} "
                                    f"{p.start_m:g}-{p.end_m:g} m.")
    # ---- colours: neighbours differ (consecutive on a line, or either side of points)
    def touching(a, b):
        if a.section_type == "Block" and b.section_type == "Block" and a.adj is b.adj:
            return True                                              # the two lines of one block section differ
        if a.track_id == b.track_id:
            return abs(a.end_m - b.start_m) <= 1 or abs(b.end_m - a.start_m) <= 1
        for e in els:
            if e.element_type == "Points / Turnout" and getattr(e, "b_end_m", None) is not None:
                pa = [x for x in (a, b) if x.track_id == e.track_id and x.start_m - 1 <= e.location_m <= x.end_m + 1]
                pb = [x for x in (a, b) if x.track_id == e.to_track_id and x.start_m - 1 <= e.b_end_m <= x.end_m + 1]
                if pa and pb and pa[0] is not pb[0]:
                    return True
        return False
    done: list[ProposedTin] = []
    for stub, main in joined:
        stub.tin_no = main.tin_no
    # a joined stub is the same TIN as its line: one colour, unlike anything either of them touches
    parts = {id(main): [main] + [s for s, m in joined if m is main] for _, main in joined}
    for p in sorted(pieces, key=lambda p: (p.section_type != "Block", p.track_id, p.start_m)):
        if id(p) in stubs:
            continue
        group = parts.get(id(p), [p])
        palette = BLOCK_COLOURS if p.section_type == "Block" else STATION_COLOURS
        taken = {q.color for q in done if any(touching(g, q) for g in group)}
        colour = next((c for c in palette if c not in taken), palette[0])
        for g in group:
            g.color = colour
            done.append(g)
    for p in pieces:
        d = expected_line_direction(lt(p.track_id), dn)
        p.direction = d if d in ("Nominal", "Reverse", "Both") else None
    out.tins = [p for p in sorted(pieces, key=lambda p: (p.track_id, p.start_m))]
    return out
