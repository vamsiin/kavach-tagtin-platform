"""Site-survey import: the chainage of every signal, points, stop board ... from the survey's distance table.

The Aler Site Survey Report ("Physical odometry measurements") is a table of From / To / distance in metres between two
objects, measured along the line (S1 to P12B 314 m, S1 to STN Center 960.7 m ...). It gives no absolute chainage, but one
row ties an object to the station centre, whose chainage the SIP gives ("Km.262.75"). The distances are therefore
solved from the centre outwards; where the table measures the same object twice, the values are averaged and a
disagreement is reported.

What it can and cannot give:
  gives    reference, kind (from the name: S1D distant, S1ID inner distant, S1A calling-on, SH22 shunt signal, P12A / P12B
           points, SB stop board, BSLB, LC 38, FM fouling mark, sand hump) and the chainage
  cannot   the line each object stands on, which end of points is the A-end, a signal's lamps, whether a plain "S3" is a
           home, a starter or an advanced starter -- a survey table does not say. Those rows are added as drafts: the type
           is a best reading of the name, the line is left empty, and the remarks say what to confirm from the SIP.
Only objects that are missing are added.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

CENTRE = "STNCENTER"


class SurveyUnreadable(Exception):
    """The survey could not be read as a table of distances."""


# ---------------------------------------------------------------------------
# reading the table: [(from, to, metres)]
# ---------------------------------------------------------------------------
def survey_rows(path: str, ext: str) -> list[tuple[str, str, float]]:
    ext = (ext or "").lower()
    if ext == ".pdf":
        return _pdf_rows(path)
    if ext in (".csv", ".xlsx", ".xls"):
        return _sheet_rows(path, ext)
    raise SurveyUnreadable(f"A {ext or 'this'} file cannot be read as a table of distances. Use the survey as a PDF with text, "
                           f"an Excel sheet or a CSV with the columns From, To, Chainage.")


def _num(s) -> float | None:
    try:
        return float(str(s).strip().replace(",", ""))
    except ValueError:
        return None


def _sheet_rows(path: str, ext: str) -> list[tuple[str, str, float]]:
    rows: list[list] = []
    if ext == ".csv":
        import csv
        with open(path, newline="", encoding="utf-8-sig") as f:
            rows = [list(r) for r in csv.reader(f)]
    elif ext == ".xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        for ws in wb.worksheets:
            rows += [list(r) for r in ws.iter_rows(values_only=True)]
    else:
        import xlrd
        wb = xlrd.open_workbook(path)
        for ws in wb.sheets():
            rows += [ws.row_values(i) for i in range(ws.nrows)]
    out = []
    for r in rows:
        cells = [("" if c is None else str(c)).strip() for c in r]
        nums = [i for i, c in enumerate(cells) if _num(c) is not None and c != ""]
        if len(cells) >= 3 and nums and not _num(cells[0]) and not _num(cells[1]) and cells[0] and cells[1]:
            out.append((cells[0], cells[1], _num(cells[nums[0] if nums[0] >= 2 else nums[-1]])))
    if not out:
        raise SurveyUnreadable("No From / To / Chainage rows were found in the sheet.")
    return out


def _pdf_rows(path: str) -> list[tuple[str, str, float]]:
    """The three columns (From, To, Chainage) are told apart by where their text sits on the page, from the header row."""
    items: list[list[tuple[float, float, str]]] = []
    try:
        try:
            import pymupdf as mu
        except ImportError:
            import fitz as mu
    except ImportError:
        mu = None
    if mu is not None:
        with mu.open(path) as pdf:
            for page in pdf:
                it = []
                for b in page.get_text("dict").get("blocks", []):
                    for ln in b.get("lines", []):
                        for sp in ln.get("spans", []):
                            t = sp.get("text", "").strip()
                            if t:
                                it.append((sp["bbox"][0], -sp["bbox"][1], t))
                items.append(it)
    else:
        try:
            import pypdf
        except ImportError:
            raise SurveyUnreadable("Reading a PDF needs the 'pypdf' package (pip install pypdf), which is not installed on "
                                   "this server.")
        for page in pypdf.PdfReader(path).pages:
            it: list = []

            def visit(text, cm, tm, font_dict, font_size, _acc=it):
                t = (text or "").strip()
                if t:
                    _acc.append((float(tm[4]), float(tm[5]), t))
            page.extract_text(visitor_text=visit)
            items.append(it)
    out: list[tuple[str, str, float]] = []
    for it in items:
        head = {t.lower(): x for x, y, t in it if t.lower() in ("from", "to", "chainage")}
        if not {"from", "to", "chainage"} <= head.keys():
            continue
        b1 = head["to"] - 90          # data sits left of its header: From at x~47 under a header at ~107, To at ~196 under ~264
        b2 = head["chainage"] - 15
        it = sorted(it, key=lambda c: -c[1])
        groups: list[list] = []
        for c in it:                     # one row = text at (nearly) the same height
            if groups and abs(groups[-1][0] - c[1]) < 2.5:
                groups[-1][1].append(c)
            else:
                groups.append([c[1], [c]])
        for _, g in groups:
            g = sorted(g)
            a = [t for x, y, t in g if x < b1]
            b = [t for x, y, t in g if b1 <= x < b2]
            n = [_num(t) for x, y, t in g if x >= b2 and _num(t) is not None]
            if a and b and n:
                out.append((a[0], b[0], n[0]))
    if not out:
        raise SurveyUnreadable("No From / To / Chainage table was found in the PDF (it may be a scanned picture).")
    return out


# ---------------------------------------------------------------------------
# names
# ---------------------------------------------------------------------------
_SKIP = re.compile(r"^(\d{2,4}/\d{1,3}|KL\d+|S\d+/\d+D?OFLC\d+)$")        # km posts, a level crossing's own signals


def canon(name: str) -> str:
    n = re.sub(r"\s+", "", (name or "").upper())
    n = re.sub(r"^UPIB", "", n)
    n = re.sub(r"(.+?)TO(S\d.*)$", r"\1", n) if re.match(r"^S\d+TOS\d", n) else n
    n = re.sub(r"TO$", "", n) if len(n) > 3 else n
    if n in ("STNCENTERPOINT", "STNCENTRE", "STNCENTER", "STATIONCENTER"):
        return CENTRE
    return n


@dataclass
class SurveyData:
    chainage: dict[str, float] = field(default_factory=dict)
    items: list[Item] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    rows: int = 0
    edges: list = field(default_factory=list)


def _clean_edges(rows):
    edges = []
    seen = set()
    for a, b, d in rows:
        ca, cb = canon(a), canon(b)
        if not ca or not cb or ca == cb or d <= 0 or _SKIP.match(ca) or _SKIP.match(cb):
            continue
        if ca.startswith("FM") or cb == "SB" or ca.endswith("LINESB"):      # measured separately (boards, fouling marks)
            continue
        if (ca, cb, d) in seen:
            continue
        seen.add((ca, cb, d))
        edges.append((ca, cb, d))
    return edges


def _total_gap(edges, pos) -> float:
    return sum(min(abs(abs(pos[a] - pos[b]) - d), 500.0) if a in pos and b in pos else 0.0 for a, b, d in edges) +         500.0 * len({x for a, b, _ in edges for x in (a, b)} - set(pos))


def solve(rows: list[tuple[str, str, float]], centre_m: float, dn_nominal: bool = True) -> tuple[dict, list[str]]:
    pos, warnings, _ = solve_with_directions(rows, centre_m, dn_nominal)
    return pos, warnings


def solve_with_directions(rows, centre_m: float, dn_nominal: bool = True) -> tuple[dict, list[str], dict]:
    """Chainage of every object that the table ties to the station centre.

    A row measures between two objects along the line, usually from one object towards the next in its running direction
    (S1 -> P12B +314 on the down line, S28 -> P13B -114.8 on the up line). The first object measured to the centre is taken
    as a down-line signal, which fixes which way the table runs. Each object then takes the side on which the rows that
    measure it agree. The rows are tried in several orders and the solution in which the rows agree best is kept."""
    import random
    edges = _clean_edges(rows)
    best = None
    orders = [list(edges), list(reversed(edges))]
    rnd = random.Random(7)
    for _ in range(40):
        e = list(edges)
        rnd.shuffle(e)
        orders.append(e)
    tie = next((e for e in edges if CENTRE in (e[0], e[1])), None)      # fixed: the table's first row to the centre
    if tie is None:
        return {CENTRE: centre_m}, ["The survey has no row to the station centre (STN Center), so no chainage can be worked out."], {}
    for order in orders:
        pos, run = _solve_once(order, centre_m, dn_nominal, tie)
        score = _total_gap(edges, pos)
        if best is None or score < best[0] - 20.0:      # a real gain, not a different guess for a leaf
            best = (score, pos, run)
    pos, run = best[1], best[2]
    warnings = []
    for a, b, d in edges:
        if a in pos and b in pos:
            gap = abs(abs(pos[a] - pos[b]) - d)
            if gap > 5:
                warnings.append(f"The survey measures {a} to {b} as {d:g} m, but their solved places are "
                                f"{abs(pos[a] - pos[b]):.1f} m apart")
    unplaced = sorted({x for a, b, _ in edges for x in (a, b)} - set(pos))
    if unplaced:
        warnings.append("Not tied to the station centre by any chain of rows, so no chainage: " + ", ".join(unplaced))
    if CENTRE not in {x for a, b, _ in edges for x in (a, b)}:
        warnings.append("The survey has no row to the station centre (STN Center), so no chainage can be worked out.")
    return pos, warnings, run


def _solve_once(edges, centre_m: float, dn_nominal: bool, tie) -> tuple[dict, dict]:
    if tie is None:
        return {CENTRE: centre_m}, ["The survey has no row to the station centre (STN Center), so no chainage can be worked out."]
    pos: dict[str, float] = {CENTRE: centre_m}
    run: dict[str, int] = {}             # running direction of an object as a From (+1 towards higher chainage)
    arrive: dict[str, int] = {}          # the direction by which it was reached
    s0 = 1 if dn_nominal else -1
    a, b, d = tie
    if a == CENTRE:
        pos[b] = centre_m + s0 * d
        arrive[b] = s0
    else:
        pos[a] = centre_m - s0 * d
        run[a] = s0
    def place(a, b, d, known, other, best):
        pos[other] = best
        moved = 1 if best > pos[known] else -1                     # displacement of `other` from `known`
        if known == a:                                             # a -> b: b is ahead of a
            run.setdefault(a, moved)
            arrive.setdefault(b, moved)
        else:                                                      # a -> b with b known: a is behind b
            run.setdefault(a, -moved)
            arrive.setdefault(a, -moved)

    def checks_for(a, b, d, other, known):
        return [(x, y, dd) for x, y, dd in edges if other in (x, y) and (x, y, dd) != (a, b, d)
                and (x if y == other else y) in pos and (x if y == other else y) != known]

    for _ in range(len(edges) * 3 + 5):
        # 1. an object that two or more rows tie to placed objects: the side that agrees with them
        sure = None
        for a, b, d in edges:
            if (a in pos) == (b in pos):
                continue
            known, other = (a, b) if a in pos else (b, a)
            ch = checks_for(a, b, d, other, known)
            if not ch:
                continue
            cands = [pos[known] + d, pos[known] - d]
            res = sorted((sum(abs(abs(c - pos[x if y == other else y]) - dd) for x, y, dd in ch), c) for c in cands)
            if res[0][0] <= 6 * len(ch) and res[1][0] - res[0][0] > 15:
                if sure is None or len(ch) > sure[0]:
                    sure = (len(ch), a, b, d, known, other, res[0][1])
        if sure is not None:
            _, a, b, d, known, other, best = sure
            place(a, b, d, known, other, best)
            continue
        # 2. otherwise an object tied by one row only: the From object keeps the direction it already has
        guess = None
        for a, b, d in edges:
            if (a in pos) == (b in pos):
                continue
            known, other = (a, b) if a in pos else (b, a)
            sg = (run.get(a) or arrive.get(a)) if known == a else (run.get(b) or arrive.get(b))
            if sg is None:
                continue
            guess = (a, b, d, known, other, pos[known] + sg * d if known == a else pos[known] - sg * d)
            break
        if guess is None:
            guess = next(((a, b, d, *(((a, b) if a in pos else (b, a))), None) for a, b, d in edges
                          if (a in pos) != (b in pos)), None)
            if guess is None:
                break
            a, b, d, known, other, _ = guess
            guess = (a, b, d, known, other, pos[known] + d if known == a else pos[known] - d)
        a, b, d, known, other, best = guess
        place(a, b, d, known, other, best)
    # refine: a greedy pass can put an object on the wrong side; every object with two or more rows takes the place that
    # best agrees with all of them, until nothing moves
    inc: dict[str, list[tuple[str, float]]] = {}
    for x, y, dd in edges:
        inc.setdefault(x, []).append((y, dd))
        inc.setdefault(y, []).append((x, dd))
    for _ in range(25):
        moved = False
        for node, nbs in inc.items():
            nbs = [(n, dd) for n, dd in nbs if n in pos]
            if node == CENTRE or node not in pos or len(nbs) < 2:
                continue
            cands = {pos[n] + sg * dd for n, dd in nbs for sg in (1, -1)}
            def cost(c, _nbs=nbs):
                return sum(abs(abs(c - pos[n]) - dd) for n, dd in _nbs)
            best = min(cands, key=cost)
            if cost(best) + 1e-6 < cost(pos[node]) - 1.0:
                pos[node] = best
                moved = True
        if not moved:
            break
    return pos, run


# ---------------------------------------------------------------------------
# what each object is
# ---------------------------------------------------------------------------
@dataclass
class Item:
    ref: str
    element_type: str
    location_m: float
    b_end_m: float | None = None
    note: str = ""
    direction: str | None = None        # Nominal / Reverse: the way a signal runs, as the table measures from it
    line: str | None = None             # MAIN / LOOP: the kind of line, where the table says


def _is_signal(n: str) -> bool:
    return bool(re.match(r"^S\d", n))


def classify(n: str) -> str | None:
    """Element type from the object's name, or None for something that is not a register element."""
    if re.match(r"^SH\d+$", n):
        return "Shunt Signal"
    if re.match(r"^S\d+A$", n):
        return "Calling-on Signal"
    if re.match(r"^S\d+D$", n):
        return "Distant Signal"
    if re.match(r"^S\d+ID$", n):
        return "Inner Distant Signal"
    if re.match(r"^S\d+/\d+ID$", n):
        return "Gate-cum-Inner Distant Signal"
    if re.match(r"^S\d+ID/\d+D$", n):
        return "Gate Inner Distant-cum-Distant Signal"
    if re.match(r"^S\d+$", n):
        return "SIGNAL"               # home / starter / advanced starter: decided from its neighbours
    if n == "BSLB":
        return "BSLB Board"
    if n == "SANDHUMP":
        return "Sand Hump"
    if re.match(r"^LC\d+$", n):
        return "LC Gate"
    return None


def build_items(rows: list[tuple[str, str, float]], centre_m: float, dn_nominal: bool = True,
                lo_m: float | None = None, hi_m: float | None = None) -> SurveyData:
    from .domain import POINTS
    data = SurveyData(rows=len(rows))
    pos, warnings, run = solve_with_directions(rows, centre_m, dn_nominal)
    data.warnings += warnings
    edges = _clean_edges(rows)
    data.edges = edges + [(canon(a), canon(b), d) for a, b, d in rows if canon(b).startswith("KL")]   # KL n: a siding's points
    deg: dict[str, int] = {}
    for a, b, _ in edges:
        deg[a] = deg.get(a, 0) + 1
        deg[b] = deg.get(b, 0) + 1
    names = set(pos)
    # the way an object runs: the side most of the rows measured from it go to (S28: three rows towards lower chainage, one
    # back towards its stop board, so it runs towards lower chainage = the up line)
    votes: dict[str, int] = {}
    for a, b, d in edges:
        if a in pos and b in pos and abs(pos[b] - pos[a]) > 1:
            votes[a] = votes.get(a, 0) + (1 if pos[b] > pos[a] else -1)
    run = {k: (1 if v > 0 else -1 if v < 0 else None) for k, v in votes.items()}
    for _ in range(4):                      # a signal measured from another signal far out (S24D -> S25) runs the same way
        for a, b, d in edges:
            if d > 500 and _is_signal(a) and _is_signal(b) and run.get(a) and not run.get(b):
                run[b] = run[a]

    for a, b, d in edges:
        pair = (a, b)
        if d <= 1500 or not all(x in pos for x in pair):
            continue
        dist = next((x for x in pair if re.match(r"^S\d+D$", x)), None)
        sig = next((x for x in pair if re.match(r"^S\d+$", x)), None)
        if dist and sig and not any(m in names for m in (f"{sig}D", f"{sig}ID")):
            pos[dist] = pos[sig] + (d if pos[sig] > centre_m else -d)

    def inside(m: float) -> bool:
        return (lo_m is None or m >= lo_m) and (hi_m is None or m <= hi_m)

    def single(n: str) -> str:
        return " Placed from a single measurement: check the side and the distance." if deg.get(n, 0) < 2 else ""
    far = []
    # signals, shunts, boards, LC gates, sand hump
    for n in sorted(names, key=lambda k: pos[k]):
        kind = classify(n)
        if kind is None or n == CENTRE:
            continue
        if not inside(pos[n]):
            far.append(n)
            continue
        if kind == "SIGNAL":
            # a Home has its distants in the survey: S1D / S1ID, or a chain of distants measured into it (S30/29ID -> S29,
            # about a kilometre); an advanced starter is measured from a distant much further out (S24D -> S25, 3.8 km)
            has_distant = any(m in names for m in (f"{n}D", f"{n}ID")) or any(
                b == n and (a.endswith("ID") or a.endswith("D")) and a != n and _is_signal(a) and d < 2000
                for a, b, d in edges)
            beyond = any(re.match(r"^S\d+D$", x) and abs(pos[x] - pos[n]) > 1500 and (a == n or b == n)
                         for a, b, _ in edges for x in (a, b) if x != n)
            kind = ("Main Home without Junction Route Indicator" if has_distant else
                    "Advanced Starter Signal" if beyond else "Various types of Starter Signals")
            note = {"Main Home without Junction Route Indicator": "A Home signal (it has its distants in the survey): confirm "
                    "whether it has a route indicator.", "Advanced Starter Signal": "An advanced starter (it measures to a "
                    "distant more than 1.5 km on): confirm.",
                    "Various types of Starter Signals": "A starter: confirm whether it is a main-line, loop-line or "
                    "intermediate starter."}[kind]
        else:
            note = ""
        r = run.get(n)
        data.items.append(Item(n, kind, round(pos[n]), note=(note + single(n)).strip(),
                               direction=("Nominal" if r == 1 else "Reverse" if r == -1 else None) if _is_signal(n) or n.startswith("SH") else None))
    # points: the two ends P12A / P12B
    pts: dict[str, dict[str, float]] = {}
    for n in names:
        m = re.match(r"^P(\d+)([AB])$", n)
        if m:
            pts.setdefault(m.group(1), {})[m.group(2)] = pos[n]
    fm_from_b = {k for k in pts}
    fms: dict[str, list[float]] = {}
    for a, b, d in rows:
        ca, cb = canon(a), canon(b)
        m = re.match(r"^P(\d+)([AB])$", cb)
        if ca.startswith("FM") and m and cb in pos:
            fms.setdefault(m.group(1), []).append((cb, d))
    for num, ends in sorted(pts.items(), key=lambda kv: min(kv[1].values())):
        a, b = ends.get("A"), ends.get("B")
        if a is None or b is None:
            e = a if a is not None else b
            if inside(e):
                data.items.append(Item(f"P{num}", POINTS, round(e),
                                       note="Only one end of the points is in the survey: enter the other end (B-end)."))
            continue
        if not (inside(a) or inside(b)):
            continue
        # the end the fouling-mark rows are measured from is the one on the main line: the register's A-end; crossovers
        # (no fouling-mark rows) keep the survey's A end
        from_end = next((e for (e, _) in fms.get(num, [])), None)
        a_end, b_end = (b, a) if from_end == f"P{num}B" else (a, b)
        data.items.append(Item(
            f"P{num}", POINTS, round(a_end), b_end_m=round(b_end),
            note=("A-end and B-end are set from the survey's A / B labels" +
                  (" turned round, because its fouling marks are measured from the B end" if from_end == f"P{num}B" else "") +
                  ": confirm against the SIP, and give the line it stands on and the line it leads to.")))
        # its fouling mark: the survey measures it from the end, towards the other end
        marks = fms.get(num, [])
        if marks:
            end, _ = marks[0]
            d = sum(x for _, x in marks) / len(marks)
            ref_end = pos[end]
            other = b if end == f"P{num}A" else a
            fm = ref_end + (d if other > ref_end else -d)
            data.items.append(Item(f"FM-P{num}", "Fouling Mark", round(fm),
                                   note=f"Fouling mark of P{num}: {d:.1f} m from {end} towards the other end, as the survey measures it."))
    # stop boards: the survey measures them from the starter and, separately, from the station centre
    cands: dict[str, list[float]] = {}
    for a, b, d in rows:
        ca, cb = canon(a), canon(b)
        if ca.endswith("LINESB") and cb == CENTRE:
            cands[ca[:-6]] = [centre_m + d, centre_m - d]
    sb_rows: dict[str, float] = {}
    for a, b, d in rows:
        ca, cb = canon(a), canon(b)
        if cb == "SB" and ca in pos:
            sb_rows[ca] = d
    used = set()
    for kind, cl in sorted(cands.items()):
        pick = None
        for sg, d in sb_rows.items():
            for c in (pos[sg] + d, pos[sg] - d):
                for x in cl:
                    if abs(c - x) <= 4 and (kind, x) not in used:
                        pick = (x + c) / 2
        if pick is None:
            continue
        owner = next((sg for sg, d in sb_rows.items() if any(abs((pos[sg] + sd * d) - pick) <= 4 for sd in (1, -1))), None)
        r = run.get(owner) if owner else None
        data.items.append(Item(f"SB-{kind}", "Stop Board/Buffer Stop", round(pick), line=kind,
                               direction=("Nominal" if r == 1 else "Reverse" if r == -1 else None),
                               note=f"The {kind.lower()} line's stop board: measured from the station centre and from its starter."))
        if owner:
            for it in data.items:
                if it.ref == owner:
                    it.line = kind                     # the starter whose stop board is on the loop line / the main line
    if far:
        data.warnings.append("Outside the station's lines (not added): " + ", ".join(far))
    remote = sorted(i.ref for i in data.items if abs(i.location_m - centre_m) > 2500 and i.element_type != "LC Gate")
    if remote:
        data.warnings.append("Far from the station centre, so the side the survey table runs to cannot be checked against "
                             "anything: confirm " + ", ".join(remote))
    return data


# ---------------------------------------------------------------------------
# putting it in the Elements register
# ---------------------------------------------------------------------------
def _key(ref: str) -> str:
    return re.sub(r"[\s\-]+", "", (ref or "").upper())


def _display(ref: str) -> str:
    if re.match(r"^LC\d+$", ref):
        return f"LC-{ref[2:]}"
    return {"SANDHUMP": "HUMP-1"}.get(ref, ref)


def centre_for(db, station) -> float | None:
    """The station centre: the station's own, else the one in its current SIP."""
    if station.centre_line_m is not None:
        return station.centre_line_m
    try:
        from .documents import service as docsvc
        from .sip_import import parse_sip_items, text_items
        doc = docsvc.current_documents(db, station.id).get(docsvc.SIP)
        if doc is not None:
            return parse_sip_items(text_items(str(docsvc.absolute_path(doc)), docsvc.file_extension(doc.original_filename))).centre_m
    except Exception:
        return None
    return None


AUTO = "Auto-filled from the Site Survey"


def import_from_document(db, station, doc) -> dict:
    """Read the stored survey and fill the Elements (with their lines, directions and types), the lines' extents, the borders
    and provisional track circuits. Rows the survey filled before are brought up to date; rows a person entered are never
    touched. Never raises."""
    from . import models
    from .documents import service as docsvc
    from .domain import POINTS, default_aspects
    from .station_inference import infer
    from .rf_survey_import import mark_border_tags
    from .adjustment import adjustments, corrected
    empty = dict(read=False, reason=None, elements_added=[], already_there=[], warnings=[], centre_m=None, rows=0,
                 tags_created=0, tins_created=0, proposal_warnings=[])
    try:
        rows = survey_rows(str(docsvc.absolute_path(doc)), docsvc.file_extension(doc.original_filename))
    except SurveyUnreadable as ex:
        return {**empty, "reason": str(ex)}
    except Exception as ex:
        return {**empty, "reason": f"The survey could not be read ({type(ex).__name__}: {ex})."}
    centre = centre_for(db, station)
    if centre is None:
        return {**empty, "read": True, "rows": len(rows),
                "reason": "The station centre is not known yet: upload the SIP (it carries Km.262.75 / CH:0.00m) or enter the "
                          "station centre line, then press Fill Registers on the survey."}
    dn_nominal = (getattr(station, "dn_direction", None) or "Nominal") == "Nominal"
    tracks = list(station.tracks)
    by_line = {(t.line_type or ""): t for t in tracks}
    try:
        data = build_items(rows, centre, dn_nominal, None, None)
        inf = infer(data.items, data.edges, centre, dn_nominal, {l for l in by_line if "LOOP" in l})
    except Exception as ex:
        return {**empty, "reason": f"The survey could not be worked out ({type(ex).__name__}: {ex})."}
    out = dict(read=True, reason=None, elements_added=[], already_there=[], warnings=[w for w in data.warnings
               if not w.startswith("Far from")], centre_m=centre, rows=data.rows, tags_created=0, tins_created=0,
               proposal_warnings=[])
    note = f"{AUTO} {doc.original_filename} (revision {doc.revision})"

    # what the survey calls for: [(ref, type, chainage, b_end, line, to_line, direction, remark)]
    wanted = []
    for it in data.items:
        if it.ref in inf.drop:
            continue
        pl = inf.places[it.ref]
        etype = pl.element_type or it.element_type
        wanted.append((_display(it.ref), etype, it.location_m, it.b_end_m, pl.line, pl.to_line, pl.direction, it.note))
        if etype.startswith("Main Home") and abs(it.location_m - centre) < 3000:
            wanted.append((f"{it.ref}A", "Calling-on Signal", it.location_m, None, pl.line, None, pl.direction,
                           "The calling-on signal of this Home (assumed from practice: a survey does not list it): confirm."))
    for ref, m, line in inf.extra:
        wanted.append((ref, POINTS, m, None, line, None, None, "A siding's points (the table writes them as KL n)."))
    if inf.drop:
        out["warnings"].append("Beyond the station's borders, so the neighbour's (not added): " + ", ".join(sorted(inf.drop)))

    # an adjustment (A) tag already in the register re-bases the chainage of its line beyond it
    adj = adjustments(db.query(models.TagORM).filter_by(station_id=station.id).all(), tracks,
                      "Nominal" if dn_nominal else "Reverse")
    for a in adj:
        out["warnings"].append(f"Adjustment tag {a.ref}: what lies beyond it is registered {a.abs2_m - a.abs1_m:+g} m "
                               f"(ABS-2 less ABS-1) from where the survey's distances put it.")

    def fix(line_id, m):
        return corrected(adj, line_id, m)[0]

    # the lines the SIP made get the extent the survey shows: border signal to border signal, a loop around what is on it
    for line, (lo, hi) in inf.extents.items():
        t = by_line.get(line)
        if t is not None and (t.remarks or "").startswith("Auto-filled from SIP") and not t.hand_edited:
            t.start_m, t.end_m = float(round(fix(t.id, lo))), float(round(fix(t.id, hi)))
            t.remarks = f"Auto-filled from SIP; start and end taken from the site survey ({line})."
    # ... and the borders its neighbours have on the main lines
    for a in station.adjacent_stations:
        if not (a.remarks or "").startswith("Auto-filled from SIP") or a.hand_edited:
            continue
        from_survey = False
        for bd in a.borders:
            t = next((t for t in tracks if t.id == bd.track_id), None)
            hit = inf.borders.get(((t.line_type or "") if t else "", a.side))
            if hit:
                bd.border_m, bd.border_tag_ref = float(round(fix(bd.track_id, hit[1]))), hit[0]
                from_survey = True
        if from_survey:
            a.remarks = a.remarks.replace("The border chainage is provisional (half way to the neighbour): confirm it from the "
                                          "RFID layout.", "Border chainages are from the site survey (the border signals).")

    def tid(line):
        return by_line[line].id if line in by_line else None

    have = {_key(e.element_ref): e for e in db.query(models.ElementORM).filter_by(station_id=station.id).all()}
    wanted_keys = set()
    for ref, etype, m, b_end, line, to_line, direction, remark in wanted:
        k = _key(ref)
        wanted_keys.add(k)
        m, moved = corrected(adj, tid(line), m)
        if b_end is not None:
            b_end = fix(tid(to_line), b_end)
        if moved:
            remark += f" Corrected location: beyond adjustment tag {', '.join(moved)}."
        fields = dict(element_type=etype, location_m=float(round(m)), b_end_m=float(round(b_end)) if b_end is not None else None,
                      track_id=tid(line), to_track_id=tid(to_line), direction=direction, aspects=default_aspects(etype))
        if line and to_line:
            remark = remark.replace(", and give the line it stands on and the line it leads to", "")
        text = f"{note}. {remark} Worked out from the survey's distances (station centre {centre:g} m).".replace("  ", " ")
        if k in have:
            ex = have[k]
            out["already_there"].append(ref)
            if ex.hand_edited:
                if abs(ex.location_m - fields["location_m"]) > 0.5:
                    out["warnings"].append(f"{ref}: changed by hand to {ex.location_m:g} m and kept; the survey gives "
                                           f"{fields['location_m']:g} m.")
            elif (ex.remarks or "").startswith(AUTO):              # filled by an earlier reading: bring it up to date
                for f, v in fields.items():
                    setattr(ex, f, v)
                ex.remarks = text
            continue
        row = models.ElementORM(station_id=station.id, element_ref=ref, source_document_id=doc.id, remarks=text, **fields)
        db.add(row)
        have[k] = row
        out["elements_added"].append(f"{ref} {etype} at {fields['location_m']:g}")
    db.flush()
    # rows an earlier reading added that this one no longer calls for (e.g. the neighbour's signals)
    tagged = {t.linked_element_id for t in db.query(models.TagORM).filter_by(station_id=station.id).all()
              if not (t.remarks or "").startswith("Proposed by")}
    # the tags and TINs proposed before were worked out from the old rows: they are proposed afresh below
    for t in db.query(models.TagORM).filter_by(station_id=station.id).all():
        if (t.remarks or "").startswith("Proposed by the tag rules") and not t.hand_edited:
            db.delete(t)
    for t in db.query(models.TINORM).filter_by(station_id=station.id).all():
        if (t.remarks or "").startswith("Proposed by the TIN rules") and not t.hand_edited:
            db.delete(t)
    db.flush()
    for k, e in list(have.items()):
        if k not in wanted_keys and (e.remarks or "").startswith(AUTO) and e.id not in tagged and not e.hand_edited:
            db.delete(e)
    db.commit()
    _provisional_circuits(db, station, centre)
    out.update(auto_propose(db, station))
    mark_border_tags(db, station)
    return out


def _provisional_circuits(db, station, centre: float) -> None:
    """Track circuits on the drawing: each home signal's (1AT, 29AT) and each berthing circuit (DMT, UMT, ULT, CLT) divided
    in three between the innermost points ends on its line -- provisional, by the team's method. Only names not there yet."""
    from . import models
    from .domain import POINTS
    from .track_circuits import BERTHING_PREFIX, home_signal_circuits, split_berthing_circuit
    try:
        db.refresh(station)
        els = [e.to_domain() for e in db.query(models.ElementORM).filter_by(station_id=station.id).all()]
        d = station.to_domain()
        wanted = home_signal_circuits(d, [e for e in els if abs(e.location_m - centre) < 3000])
        for t in station.tracks:
            prefix = BERTHING_PREFIX.get(t.line_type or "")
            if not prefix:
                continue
            ends = []
            for e in els:
                if e.element_type == POINTS and e.to_track_id is not None and e.b_end_m is not None:
                    if e.track_id == t.id:
                        ends.append(e.location_m)
                    if e.to_track_id == t.id:
                        ends.append(e.b_end_m)
            below, above = [x for x in ends if x < centre], [x for x in ends if x > centre]
            if below and above:
                wanted += split_berthing_circuit(prefix, t.id, max(below), min(above))
        have = {a.label.upper() for a in station.annotations if a.kind == "Track circuit"}
        for w in wanted:
            if w["label"].upper() not in have:
                have.add(w["label"].upper())
                db.add(models.AnnotationORM(station_id=station.id, kind="Track circuit", **w))
        db.commit()
    except Exception:
        db.rollback()


def auto_propose(db, station) -> dict:
    """With the Elements on their lines and an allotment chart loaded, add the proposed tags and TINs at once (they are marked
    "Proposed"; the lines were assumed from the survey, so the designer checks them). Never raises."""
    res = dict(tags_created=0, tins_created=0, proposal_warnings=[])
    try:
        from .routers.tag_proposals import build_tag_proposal, build_tin_proposal
        db.refresh(station)
        t = build_tag_proposal(db, station, True)
        res["tags_created"] = t.created
        res["proposal_warnings"] += t.warnings
        db.refresh(station)
        n = build_tin_proposal(db, station, True)
        res["tins_created"] = n.created
        res["proposal_warnings"] += n.warnings
    except Exception as ex:                                    # no line yet, no chart ...: say so, add nothing
        detail = getattr(ex, "detail", None) or str(ex)
        res["proposal_warnings"].append(f"Tags and TINs were not proposed: {detail}")
        try:
            db.rollback()
        except Exception:
            pass
    return res
