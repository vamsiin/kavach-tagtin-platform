"""What a survey table does not say outright, worked out from how it measures and where things stand.

Checked against the Aler register (every line, direction, points line and type below agrees with it, except one shunt's facing):
  facing        a starter or advanced starter faces away from the station, a home, distant or shunt towards it; a distant
                measured far out from an advanced starter (S24D from S25) lies beyond it and faces the same way
  line          a down-facing signal is on the DN MAIN, an up-facing one on the UP MAIN. A signal or shunt the survey
                measures from a HOME signal is on the common loop (the loop its home leads into); the starter whose stop
                board is the loop line's is on the UP LOOP; a shunt stands on the line of the object that measures it
  points        with fouling-mark rows they lead to a loop (DN side -> common loop, UP side -> UP loop), without them they
                are a crossover between the two main lines
  extent        a main line runs between its outermost distant signals (the station's borders); what lies beyond is the
                neighbour's
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Placement:
    line: str | None = None           # DN MAIN / UP MAIN / COMMON LOOP / UP LOOP
    to_line: str | None = None        # points only
    direction: str | None = None      # Down / Up
    element_type: str | None = None   # a better reading of the type


@dataclass
class Inference:
    places: dict[str, Placement] = field(default_factory=dict)      # by item ref
    drop: set[str] = field(default_factory=set)                     # beyond the station: the neighbour's
    extents: dict[str, tuple[float, float]] = field(default_factory=dict)
    borders: dict[tuple[str, str], tuple[str, float]] = field(default_factory=dict)  # (line, Lower/Higher km) -> (signal, m)
    extra: list = field(default_factory=list)                       # siding points the table names as "KL n"


def infer(items: list, edges: list, centre_m: float, dn_nominal: bool = True, loops: set | None = None) -> Inference:
    """items: survey_import.Item; edges: the table's (from, to, metres) with canonical names."""
    loops = loops if loops is not None else {"COMMON LOOP", "UP LOOP"}
    inf = Inference()
    by = {i.ref: i for i in items}
    pos = {i.ref: i.location_m for i in items}
    for i in items:
        inf.places[i.ref] = Placement()
    measured_from: dict[str, set] = {}
    for a, b, _ in edges:
        measured_from.setdefault(b, set()).add(a)
    homes = [i.ref for i in items if i.element_type.startswith("Main Home")]
    advanced = {i.ref for i in items if i.element_type == "Advanced Starter Signal"}
    signals = {i.ref for i in items if re.match(r"^S\d", i.ref)}
    shunts = {i.ref for i in items if re.match(r"^SH\d", i.ref)}
    distants = {r for r in signals if by[r].element_type.endswith("Distant Signal") or "Distant" in by[r].element_type}

    def face(outward: bool, ref: str) -> str:
        higher = pos[ref] > centre_m
        nominal = higher if outward else not higher
        return "Down" if nominal == dn_nominal else "Up"

    # signals that are measured far out from an advanced starter lie beyond it, facing as it does
    beyond = {d for d in distants for a, b, m in edges if m > 1500 and {a, b} == {d} | ({a, b} & advanced)
              and ({a, b} & advanced)}
    # what is measured on from such a distant (S7D -> S7ID) is the neighbour's, further along the same line
    onward = {x for a, b, m in edges for y, x in ((a, b), (b, a)) if y in beyond and x in signals and x not in beyond
              and x not in advanced and abs(pos[x] - centre_m) > abs(pos[y] - centre_m)}
    for ref in signals:
        p = inf.places[ref]
        if ref in beyond or ref in onward:
            p.direction = face(True, ref)
        elif ref in distants or ref in homes:
            p.direction = face(False, ref)
        else:
            p.direction = face(True, ref)
    # lines of signals: the common loop first (measured from a home), then the loop stop board's starter, then by facing
    common = {r for r in (signals | shunts) - set(homes) - distants if measured_from.get(r, set()) & set(homes)} \
        if "COMMON LOOP" in loops else set()
    loop_owner = {i.ref for i in items if i.line == "LOOP" and i.ref in signals}
    for ref in signals:
        p = inf.places[ref]
        if ref in common:
            p.line = "COMMON LOOP"
        elif ref in loop_owner and "UP LOOP" in loops:
            p.line = "UP LOOP"
        else:
            p.line = "DN MAIN" if (p.direction == "Down") else "UP MAIN"
    # types now that the lines are known
    has_loops = bool(loops)
    for ref in homes:
        if has_loops:
            inf.places[ref].element_type = "Main Home with Junction Route Indicator"
    for ref in signals - set(homes) - distants - advanced:
        line = inf.places[ref].line or ""
        inf.places[ref].element_type = "Loopline Starter" if "LOOP" in line else "Mainline Starter"
    # points: loop turnouts have fouling-mark rows, crossovers do not
    fm_points = {i.ref[3:] for i in items if i.ref.startswith("FM-")}          # "P12"
    pts = [i for i in items if re.match(r"^P\d+$", i.ref)]
    for pt in pts:
        p = inf.places[pt.ref]
        if pt.b_end_m is None:
            continue
        if pt.ref in fm_points:
            froms = set()
            for a, b, _ in edges:
                if b in (f"{pt.ref}A", f"{pt.ref}B"):
                    froms.add(a)
            dn_side = any(inf.places.get(f, Placement()).line == "DN MAIN" for f in froms)
            up_side = any(inf.places.get(f, Placement()).line == "UP MAIN" for f in froms)
            if dn_side and "COMMON LOOP" in loops:
                p.line, p.to_line = "DN MAIN", "COMMON LOOP"
            elif up_side and "UP LOOP" in loops:
                p.line, p.to_line = "UP MAIN", "UP LOOP"
        else:
            p.line, p.to_line = "DN MAIN", "UP MAIN"
    for i in items:
        if i.ref.startswith("FM-"):
            pt = inf.places.get(i.ref[3:])
            if pt is not None:
                inf.places[i.ref].line = pt.to_line
    # shunts: facing the movement that runs over the points next to them on their own line, on the line of what measures them
    for ref in shunts:
        p = inf.places[ref]
        if ref in common:
            p.line = "COMMON LOOP"
            continue
        by_signal, by_points = [], []
        for f in sorted(measured_from.get(ref, set())):
            if f in signals and inf.places[f].line:
                by_signal.append(inf.places[f].line)             # the signal that measures it settles its line
            m = re.match(r"^(P\d+)[AB]$", f)
            if m and m.group(1) in inf.places and inf.places[m.group(1)].line:
                by_points.append(inf.places[m.group(1)].line)
        lines = by_signal or by_points
        main = [l for l in lines if l.endswith("MAIN")]
        p.line = (main or lines or [None])[0]
    for ref in shunts:                   # the way each faces, now that its line is known
        p = inf.places[ref]
        on_line = [m for pt in pts for m, line in ((pt.location_m, inf.places[pt.ref].line), (pt.b_end_m, inf.places[pt.ref].to_line))
                   if m is not None and p.line and line == p.line]
        ends = on_line or [m for pt in pts for m in (pt.location_m, pt.b_end_m) if m is not None]
        if ends:
            near = min(ends, key=lambda m: abs(m - pos[ref]))
            p.direction = "Down" if (near > pos[ref]) == dn_nominal else "Up"
        else:
            p.direction = face(False, ref)
    # boards, sand hump, LC gate, BSLB
    for i in items:
        p = inf.places[i.ref]
        if i.ref == "BSLB":
            p.line, p.direction = "DN MAIN", ("Down" if dn_nominal else "Up")
        elif i.ref.startswith("SB-"):
            p.line = "UP LOOP" if i.ref == "SB-LOOP" and "UP LOOP" in loops else "UP MAIN"
            p.direction = "Down" if dn_nominal else "Up"       # a stop board faces against the line's running
        elif i.ref == "SANDHUMP":
            p.line = "UP LOOP" if "UP LOOP" in loops else None
        elif i.element_type == "LC Gate":
            p.line = "DN MAIN"
    # the siding's points: the table writes them as "KL 17" measured from the shunt signal beside them
    for a, b, m in edges:
        k = re.match(r"^KL(\d+)$", b)
        if k and a in shunts and a in inf.places:
            line = inf.places[a].line
            sg = -1 if pos[a] > centre_m else 1                     # the points lie towards the station from the shunt
            inf.extra.append((f"P{k.group(1)}", round(pos[a] + sg * m), line))
    # the station's borders: its own distants -- those in a chain with one of its home signals (S1 <- S1ID <- S1D) and those
    # measured far out from its advanced starters (S6 -> S7D); the neighbour's signals further on are not the station's
    own_homes = {h for h in homes if abs(pos[h] - centre_m) < 3000}
    chain, grew = set(own_homes), True
    while grew:
        grew = False
        for a, b, m in edges:
            for x, y in ((a, b), (b, a)):
                if x in chain and y in distants and y not in chain and m < 2200:
                    chain.add(y)
                    grew = True
    own = (chain - own_homes) | beyond
    for line in ("DN MAIN", "UP MAIN"):
        ds = sorted((pos[r], r) for r in own if inf.places[r].line == line)
        if len(ds) >= 2 and ds[0][0] < centre_m < ds[-1][0]:
            lo, hi = ds[0], ds[-1]
            inf.extents[line] = (lo[0], hi[0])
            inf.borders[(line, "Lower km")] = (lo[1], lo[0])
            inf.borders[(line, "Higher km")] = (hi[1], hi[0])
    inf.drop |= onward
    for i in items:
        line = inf.places[i.ref].line or ("DN MAIN" if i.element_type == "LC Gate" else None)
        if line in inf.extents:
            lo, hi = inf.extents[line]
            if i.location_m < lo - 1 or i.location_m > hi + 1:
                inf.drop.add(i.ref)
    for line in ("COMMON LOOP", "UP LOOP"):
        ms = [i.location_m for i in items if inf.places[i.ref].line == line and i.ref not in inf.drop]
        for i in pts:
            if inf.places[i.ref].to_line == line:
                ms.append(i.b_end_m)
        ms += [m for _, m, l in inf.extra if l == line]
        if ms:
            inf.extents[line] = (min(ms) - 25, max(ms) + 80)
    return inf
