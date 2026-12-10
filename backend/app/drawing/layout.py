"""Builds the RFID Tag / TIN layout sheet as a Scene, in the style of the approved
manual layouts (Aler V2.0.3, RDSO / SCR).

What goes on the sheet (Annexure-H):
  lines drawn as bands in their TIN colours with the TIN boundaries marked (H2.17,
  non-KAVACH white H2.18) and the TIN number in a red box beside the band; tags ON
  their line with their legend shape and letter (H2.15, H2.21), each with its tag
  number in a blue box and its absolute location stacked under it (H2.27); turnouts
  as bands joining the two lines, coloured by the TIN at each end and split at the
  turnout (T) tag, with the A-end and B-end ABS; signals with their aspects, shunt
  signals, boards, LC gates with class and location; the station centre line
  (H2.28); border lines (H2.16); the reference distances (signal to the tag in rear,
  gate tag to LC gate, L / D tags); legend (H2.25), "not drawn to scale" (H2.26),
  revision and signature blocks (H2.24), the Tag / TIN allotment with allotted and
  spare ranges per section (H2.23) and the title block (H2.1, H2.2).

Layout rules (QFTL observations, Oct 2026):
  * Nothing is written on a line: every label sits in a lane beside its line, and a
    label never covers a line, a turnout or another label. Where labels would
    touch they move to the next row out, with a leader back to their tag.
  * Signals stand on the left of the running direction (Nominal above the line,
    Reverse below); tag labels go on the other side.
  * The chainage axis is NOT to scale (features keep their order, gaps are
    compressed); the sheet grows until everything fits rather than shrinking text.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .scene import FAINT, INK, Line, Poly, Rect, Scene, Text, colour, text_len

W, H = 420.0, 297.0          # A3 landscape, mm (the smallest sheet)
SHEETS = [("A3", 420.0, 297.0), ("A2", 594.0, 420.0), ("A1", 841.0, 594.0), ("A0", 1189.0, 841.0)]
MARGIN = 8.0
X0, X1 = 30.0, 400.0         # chainage axis on an A3 sheet (line names are written on the lines)
NAME_W = X0 - MARGIN - 4
BLOCKS_TOP = 96.0            # bottom blocks (legend, allotment, revisions, signatures, title)
TITLE_H = 20.0
BAND = 2.6                   # line band (TIN colour)
TAG = 3.4                    # tag symbol, drawn on the line (its height)
TAG_W = 4.8                  # width of a rectangle tag (T tags, co-located main + duplicate): a rectangle, not a square
LAMP = 1.15                  # signal lamp radius
ARM = 6.0                    # first signal tier: arm height out from the line
TIER = 6.2                   # next tier out, when two signal heads would touch
LBL = 1.8                    # label text size
ROW_GAP = 1.0
BLUE = (0, 60, 200)
RED = (210, 0, 0)
LEADER = (140, 140, 140)
POINTS = "Points / Turnout"
GREY = (190, 190, 190)
UNIT_MM = 1.25               # wanted mm per axis unit (labels are written across, so need room)


# ---------------------------------------------------------------------------
# Input
# ---------------------------------------------------------------------------
@dataclass
class DTrack:
    id: int
    name: str
    start_m: float
    end_m: float
    is_kavach: bool = True
    line_type: str = "OTHER"
    sort_order: int = 0


# Top-to-bottom order of lines on the sheet, as on the manual layouts (Aler V2.0.3):
# COMMON LOOP and DN LOOP above DN MAIN, then UP MAIN, then UP LOOP; other lines
# (sidings etc.) at the bottom. Within a line type the line's sort order decides.
LINE_ORDER = {"COMMON LOOP": 0, "DN LOOP": 1, "DN MAIN": 2, "UP MAIN": 3, "UP LOOP": 4, "OTHER": 5}


def ordered_tracks(tracks: list) -> list:
    return sorted(tracks, key=lambda t: (LINE_ORDER.get(getattr(t, "line_type", "OTHER") or "OTHER", 5),
                                         getattr(t, "sort_order", 0) or 0, t.id))


@dataclass
class DTin:
    tin_no: int
    start_m: float
    end_m: float
    track_id: int | None
    color: str | None = None
    section_type: str = "Station"
    non_kavach: bool = False


@dataclass
class DTag:
    ref: str
    tag_type: str
    location_m: float
    track_id: int | None
    number: int | None = None
    direction: str | None = None
    legend_shape: str | None = None
    pair_group: str | None = None
    is_border: bool = False
    abs2_m: float | None = None
    linked_ref: str | None = None      # element the tag is placed for (a turnout tag -> its points)


@dataclass
class DElement:
    ref: str
    element_type: str
    location_m: float                  # points: the A-end
    track_id: int | None
    to_track_id: int | None = None
    direction: str | None = None       # Nominal / Reverse / Up / Down as entered
    aspects: str | None = None         # as stated, or the default for the type
    aspects_default: bool = False      # True when `aspects` came from the type default
    b_end_m: float | None = None       # points: B-end, on to_track
    lc_class: str | None = None
    lc_manning: str | None = None
    side_pref: str | None = None       # signals: "Above" / "Below" the line; None = by direction
    siding_name: str | None = None     # points to a siding: its name
    siding_shed: str | None = None     # points to a siding: the shed on it
    tin_a_no: int | None = None        # points: TIN on the A half (overrides the line TIN)
    tin_b_no: int | None = None        # points: TIN on the B half


@dataclass
class DTower:
    ref: str
    location_m: float
    owner: str = ""          # "" = this station
    side: str = ""


@dataclass
class DBorder:
    neighbour: str
    side: str
    line_label: str
    location_m: float
    tag_ref: str = ""
    track_id: int | None = None


@dataclass
class DAllotRow:
    label: str
    tag_range: str
    tags_used: int | None
    tags_free: int | None
    tin_range: str
    tins_used: int | None
    tins_free: int | None
    station_id: str = ""
    tags_allotted: str = ""            # numbers used on this layout, compacted ("775-798, 800, 802")
    tags_spare: str = ""
    tins_allotted: str = ""
    tins_spare: str = ""
    border_tags: str = ""


@dataclass
class DAnnotation:
    kind: str                          # Track circuit | Section note | Feature
    label: str
    track_id: int | None
    start_m: float
    end_m: float | None = None


@dataclass
class DrawingData:
    station_name: str
    kavach_station_id: str
    sip_drawing_number: str = ""
    layout_version: str = ""
    zone: str = ""                     # "SCR - South Central Railway"
    dn_direction: str = "Nominal"
    drawn_to_scale: bool = False
    centre_line_m: float | None = None
    tracks: list = field(default_factory=list)
    tins: list = field(default_factory=list)
    tags: list = field(default_factory=list)
    elements: list = field(default_factory=list)
    borders: list = field(default_factory=list)
    towers: list = field(default_factory=list)           # [DTower]
    neighbours: list = field(default_factory=list)       # [(name, side[, distance_m[, KAVACH station id]])]
    revisions: list = field(default_factory=list)        # [(rev, date, description)]
    deviations: list = field(default_factory=list)       # [(check, reason, accepted by or "")]
    signatures: dict = field(default_factory=dict)       # role -> (name, date)
    allotment: list = field(default_factory=list)        # [DAllotRow]
    annotations: list = field(default_factory=list)      # [DAnnotation]
    allotment_ref: str = ""
    generated_at: str = ""
    generated_by: str = ""


def km(m: float | None) -> str:
    return "-" if m is None else f"{m / 1000:.3f}"


def drawing_number(d: DrawingData) -> str:
    name = "".join(c if c.isalnum() else "_" for c in d.station_name.upper()).strip("_")
    return f"RFID_TAG_LAYOUT_{name}_{d.layout_version}"


# ---------------------------------------------------------------------------
# Chainage -> x (ordered, compressed, not to scale)
# ---------------------------------------------------------------------------
def _gap_units(a: float, b: float) -> float:
    return 4.2 + 7.0 * math.log10(1 + (b - a) / 8.0)


class Axis:
    def __init__(self, points: list[float], x0: float = X0, x1: float = X1):
        pts = sorted({round(p, 1) for p in points if p is not None})
        if not pts:
            pts = [0.0, 1.0]
        if len(pts) == 1:
            pts = [pts[0] - 1, pts[0] + 1]
        gaps = [_gap_units(a, b) for a, b in zip(pts, pts[1:])]
        self.units = sum(gaps)
        k = (x1 - x0) / self.units
        xs = [x0]
        for g in gaps:
            xs.append(xs[-1] + g * k)
        self.pts, self.xs, self.k = pts, xs, k

    def __call__(self, m: float) -> float:
        pts, xs = self.pts, self.xs
        if m <= pts[0]:
            return xs[0]
        if m >= pts[-1]:
            return xs[-1]
        lo, hi = 0, len(pts) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if pts[mid] <= m:
                lo = mid
            else:
                hi = mid
        a, b = pts[lo], pts[hi]
        return xs[lo] + (xs[hi] - xs[lo]) * ((m - a) / (b - a) if b > a else 0)


def _fit(text: str, width_mm: float, size: float) -> str:
    n = max(3, int(width_mm / (0.8 * size)))
    return text if len(text) <= n else text[: n - 1] + "…"


def spread(wanted: list[float], pitch: float, lo: float, hi: float) -> list[float]:
    """Positions as close as possible to `wanted` (sorted), keeping the order and at
    least `pitch` apart, inside [lo, hi] where there is room."""
    clusters: list[list] = []          # [start, count, sum of (wanted - offset)]
    for w in wanted:
        clusters.append([w, 1, w])
        while len(clusters) > 1:
            a, b = clusters[-2], clusters[-1]
            if a[0] + a[1] * pitch <= b[0] + 1e-9:
                break
            n = a[1] + b[1]
            total = a[2] + b[2] - b[1] * a[1] * pitch
            clusters[-2:] = [[total / n, n, total]]
        c = clusters[-1]
        c[0] = min(max(c[0], lo), max(lo, hi - (c[1] - 1) * pitch))
    out = []
    for start, n, _ in clusters:
        out.extend(start + i * pitch for i in range(n))
    for i in range(1, len(out)):
        out[i] = max(out[i], out[i - 1] + pitch)
    return out


def _circle(cx: float, cy: float, r: float, n: int = 12) -> list:
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def _travel(direction: str | None, dn_direction: str) -> str | None:
    """'Down' / 'DN' / 'Up' / 'Nominal' / 'Reverse' / 'Nominal (DN)' -> Nominal | Reverse."""
    low = (direction or "").strip().lower()
    if low.startswith(("nom",)):
        return "Nominal"
    if low.startswith("rev"):
        return "Reverse"
    other = "Reverse" if dn_direction == "Nominal" else "Nominal"
    if low.startswith(("dn", "down")):
        return dn_direction
    if low.startswith("up"):
        return other
    return None


def _sig_side(travel: str | None) -> int:
    """Signals stand on the left of the running direction: Nominal (to higher km)
    above the line, Reverse below."""
    return -1 if travel == "Reverse" else 1


def _aspect_list(text: str | None) -> tuple[list, bool, str, str]:
    from ..domain import split_route_indicator
    base, ri, char = split_route_indicator(text)
    lamps = [p for p in base.split("/") if p]
    return lamps, ri is not None, ri or "", char


# ---------------------------------------------------------------------------
# Labels: blocks of text in a lane beside a line, packed into rows
# ---------------------------------------------------------------------------
@dataclass
class _Lab:
    x: float                   # anchor (symbol) x
    lines: list                # [(text, size, rgb, bold, boxed)] nearest-the-line first
    anchor_off: float = 1.4    # where the leader starts, mm out from the line centre
    px: float = 0.0            # placed centre x
    row: int = 0               # 0 = at the lane's start (no leader needed unless shifted), 1 = further out
    off: float = 0.0           # placed: distance from line centre to the label's inner edge
    pri: int = 0               # lower packs first, so takes the spot nearest its anchor (TIN numbers)

    @property
    def w(self) -> float:
        return max(text_len(t, sz, b) + (1.6 if box else 0) for t, sz, _, b, box in self.lines) + 0.6 + \
            (7.0 if getattr(self, "arrow", 0) else 0)

    @property
    def h(self) -> float:
        return sum(sz + (1.7 if box else 1.0) for _, sz, _, _, box in self.lines)


def _tag_lab(x: float, ref: str, where: list[str], rgb=BLUE) -> _Lab:
    lines = [(ref, LBL, rgb, False, True)] + [(w, LBL, INK, False, False) for w in where]
    return _Lab(x, lines)


class _Lane:
    """One side of one line. Labels sit as close to the line as they can: each at the
    smallest distance from the line, and the smallest shift along it, where it touches no
    other label, no obstacle (signal heads, reference-distance lines, border boxes, turnout
    bands) and no leader."""

    def __init__(self):
        self.labs: list[_Lab] = []
        self.obstacles: list = []      # (x_lo, x_hi, off_lo, off_hi): things in this lane labels keep clear of
        self.soft: list = []           # the same, but a label's leader may pass through (a low name beside a points)
        self.start = 0.0
        self.top = 0.0                 # outer edge of the outermost label, mm from the line

    def pack(self, x_lo: float, x_hi: float) -> None:
        placed: list[_Lab] = []
        self.top = self.start
        for lb in sorted(self.labs, key=lambda q: (bool(getattr(q, 'arrow', 0)), q.pri, q.x)):
            w, h = lb.w, lb.h
            # a line's name may slide along its line to find room; tag labels stay near their tag
            shifts = ([i * 3.0 for i in range(60)] if getattr(lb, "arrow", 0)
                      else (0, -1.5, 1.5, -3, 3, -4.5, 4.5, -6, 6, -9, 9, -12, 12, -15, 15, -18, 18, -22, 22))
            offs = sorted({self.start} | {q.off + q.h + ROW_GAP for q in placed}
                          | {o[3] + 0.4 for o in self.obstacles + self.soft if o[3] + 0.4 > self.start})
            done = False
            for off in offs:
                for shift in shifts:
                    cx = min(max(lb.x + shift, x_lo + w / 2), x_hi - w / 2)
                    if self._fits(cx, w, off, h, lb, placed):
                        lb.px, lb.off = cx, off
                        done = True
                        break
                if done:
                    break
            if not done:                                   # nowhere clear: stack outside everything
                lb.px = lb.x
                lb.off = max([self.start] + [q.off + q.h + ROW_GAP for q in placed]
                             + [o[3] + 0.4 for o in self.obstacles + self.soft])
            lb.row = 0 if lb.off - self.start < 0.5 else 1
            placed.append(lb)
            self.top = max(self.top, lb.off + h)

    def _fits(self, cx: float, w: float, off: float, h: float, lb: _Lab, placed: list) -> bool:
        lo, hi = cx - w / 2 - 0.6, cx + w / 2 + 0.6
        o_hi = off + h
        leader = off - lb.anchor_off > 1.2 or abs(cx - lb.x) > 0.3
        for q in placed:
            qlo, qhi = q.px - q.w / 2, q.px + q.w / 2
            if qlo < hi and lo < qhi and q.off < o_hi + ROW_GAP and off < q.off + q.h + ROW_GAP:
                return False
            if q.off > off and lo < q.x < hi:                      # would sit on q's leader
                return False
            if leader and q.off < off and qlo - 0.3 < lb.x < qhi + 0.3:   # its own leader would cross q
                return False
        for x_lo, x_hi, f_lo, f_hi in self.obstacles:
            if x_lo < hi and lo < x_hi and f_lo < o_hi and off < f_hi:
                return False
            if leader and x_lo < lb.x < x_hi and f_lo < off and lb.anchor_off < f_hi:    # leader through it
                return False
        for x_lo, x_hi, f_lo, f_hi in self.soft:
            if x_lo < hi and lo < x_hi and f_lo < o_hi and off < f_hi:
                return False
        return True

    def depth(self) -> float:
        return max(0.0, self.top - self.start) if self.labs else 0.0

    def place_offsets(self) -> None:
        """Offsets are set while packing; kept so callers read the same either way."""


# ---------------------------------------------------------------------------
# Everything along one line
# ---------------------------------------------------------------------------
def lens_sequence(aspects: list) -> list:
    """The lenses of a signal head, nearest the post first, as on the approved layouts: red, yellow, green in
    that order, and a second yellow last where the signal gives a double yellow (R/Y/YY/G is R, Y, G, Y; a distant
    G/YY/Y is Y, G, Y; a loop-line starter R/Y is R, Y)."""
    have = {a for a in aspects if a in ("R", "Y", "G")} | ({"Y"} if "YY" in aspects else set())
    seq = [c for c in ("R", "Y", "G") if c in have] + (["Y"] if "YY" in aspects else [])
    return seq or ["?"]


def lens_count(aspects: list) -> int:
    return len(lens_sequence(aspects))


@dataclass
class _Sig:
    kind: str                 # signal | shunt | board
    m: float
    side: int
    travel: int               # +1 trains run to higher km, -1 to lower
    names: list = field(default_factory=list)     # main signal name(s)
    calling: list = field(default_factory=list)   # calling-on name(s) on the same post
    calling_lens: list = field(default_factory=list)   # the calling-on aspect(s): small lenses after the C marker
    shunts: list = field(default_factory=list)    # shunt signal name(s) on the same post (drawn before the main head)
    home: bool = False                            # a Home signal
    tc_mark: bool = False                         # a track circuit starts / ends within a few metres: marked at the head's end
    aspects: list = field(default_factory=list)
    route: bool = False
    ri_type: str = ""                             # route indicator: J junction, M multi-lamp, S stencil
    ri_char: str = ""
    ri_arms: tuple = ()                           # junction route indicator: +1 an arm upwards, -1 downwards
    board: str = ""
    default: bool = False
    tier: int = 0
    x: float = 0.0

    def head_w(self) -> float:
        if self.kind == "board":
            return 11.6 if self.board == "BSLB" else 11.0
        if self.kind == "shunt":
            return SHUNT_R + 1.0
        main = 2 * LAMP * len(lens_sequence(self.aspects)) if self.names else 0.0
        return (1.0 + self.calling_w() + (len(self.shunts) * (SHUNT_R + 0.8)) + main + (self.ri_w() if self.route else 0)
                + (1.8 if self.tc_mark else 0))

    def ri_w(self) -> float:
        return 1.4 if self.ri_type in ("", "J") else 3.6

    def calling_w(self) -> float:
        """Width of the calling-on part: per name the C marker and each calling-on lens (small lenses)."""
        return len(self.calling) * 1.7 * (1 + max(1, len(self.calling_lens)))

    def extent(self) -> tuple[float, float]:
        """x range the head and its name take."""
        w = self.head_w()
        name_w = text_len(" ".join(self.calling + self.names) + ("*" if self.default else ""), LBL, True)
        if self.kind == "shunt":      # the symbol runs on in the travel direction, the name over it
            return (self.x - 1.0, self.x + SHUNT_R + 2.0 + max(0.0, name_w - SHUNT_R)) if self.travel > 0 else \
                (self.x - SHUNT_R - 2.0 - max(0.0, name_w - SHUNT_R), self.x + 1.0)
        w = max(w, name_w * 0.7)
        if self.kind == "board":
            if self.board == "BSLB":        # the board stands behind its post (against the running direction)
                return (self.x - 11.6, self.x + 0.6) if self.travel > 0 else (self.x - 0.6, self.x + 11.6)
            return (self.x - 0.6, self.x + 11.4) if self.travel > 0 else (self.x - 11.4, self.x + 0.6)
        return (self.x - 0.8, self.x + w + 0.8) if self.travel > 0 else (self.x - w - 0.8, self.x + 0.8)

    def stacked_names(self) -> bool:
        """The calling-on name (over its small lamp) and the main name (over the main lamps) would
        run into each other on one row, so the calling-on name goes on a row of its own above."""
        if not (self.calling and self.names and self.kind == "signal"):
            return False
        c = text_len(" ".join(self.calling), LBL, True)
        m = text_len(" ".join(self.names) + ("*" if self.default else ""), LBL, True)
        main_w = 2 * LAMP * len(lens_sequence(self.aspects))
        cw = self.calling_w()
        dist = cw / 2 + len(self.shunts) * (SHUNT_R + 0.8) + main_w / 2        # calling-on centre to main centre
        return c / 2 + m / 2 + 0.8 > dist

    def top(self) -> float:
        """Outer edge, mm from the line centre."""
        rise = max(LAMP, SHUNT_R - 1.3) if (self.shunts or self.kind == "shunt") else LAMP
        return ARM + self.tier * TIER + rise + 0.6 + LBL + 1.0 + (LBL + 0.6 if self.stacked_names() else 0)


@dataclass
class _Dim:
    a: float
    b: float
    side: int
    row: int = 0


class _LinePlan:
    def __init__(self, track: DTrack):
        self.t = track
        self.lanes = {1: _Lane(), -1: _Lane()}
        self.sigs: list[_Sig] = []
        self.dims: list[_Dim] = []
        self.dim_rows = {1: 0, -1: 0}
        self.tags: list = []            # (DTag, refs, colocated_mates, group)
        self.y = 0.0
        self.x_from = self.x_to = 0.0
        self.lc_top = 0.0               # room above the line for an LC gate caption (top line only)

    def sig_top(self, side: int) -> float:
        top = BAND / 2 + (TAG / 2 if self.tags else 0)
        for s in self.sigs:
            if s.side == side:
                top = max(top, s.top())
        return top + 0.8

    def dim_off(self, side: int, row: int) -> float:
        return self.sig_top(side) + 1.6 + row * 3.4

    def zone(self, side: int) -> float:
        """Out to where this side's signals and reference-distance lines end."""
        return self.sig_top(side) + (self.dim_rows[side] * 3.4 + 1.6 if self.dim_rows[side] else 0) + 0.6

    def lane_start(self, side: int) -> float:
        """Labels start right beside the line (clear of the band and the tag symbols)."""
        return TAG / 2 + 0.9

    def extent(self, side: int) -> float:
        return max(self.zone(side), self.lane_start(side) + self.lanes[side].depth(), 6.0) +             (self.lc_top if side > 0 else 0)


# ---------------------------------------------------------------------------
# Collecting what goes where (positions in chainage; x comes from the axis)
# ---------------------------------------------------------------------------
def tin_doubt(tins: list, t_tag_m: list) -> dict:
    """How doubtful each TIN row is as *the line's own* TIN, for when two rows overlap
    on one line (higher = less likely; the likelier one is drawn on top):
      +2  an end of it is at a turnout (T) tag -- it describes a turnout piece
      +1  the same TIN number also runs on another line (it is that line's TIN)
    Turnouts take their colours from the lines' TINs, so turnout pieces entered as
    TIN rows on a loop must not repaint the loop (e.g. N-171 over N-186 on COMMON LOOP)."""
    lines_of: dict = {}
    for n in tins:
        lines_of.setdefault(n.tin_no, set()).add(n.track_id)
    out = {}
    for n in tins:
        dbt = 0
        if any(abs(n.start_m - m) <= 2 or abs(n.end_m - m) <= 2 for m in t_tag_m):
            dbt += 2
        if len(lines_of[n.tin_no]) > 1:
            dbt += 1
        out[id(n)] = dbt
    return out


def _doubt(d: DrawingData) -> dict:
    if getattr(d, "_doubt", None) is None:
        d._doubt = tin_doubt(d.tins, [t.location_m for t in d.tags if t.tag_type == "T"])
    return d._doubt


def _tin_rank(d: DrawingData, n) -> tuple:
    return (_doubt(d).get(id(n), 0), abs(n.end_m - n.start_m))


PIECE = 3     # doubt at which a TIN row is taken as a turnout piece and not drawn on the line


def _is_piece(d: DrawingData, n) -> bool:
    """Ends at a turnout tag AND is another line's TIN: a turnout piece entered as a
    TIN row on this line. The turnout itself already shows that colour."""
    return _doubt(d).get(id(n), 0) >= PIECE


def _tin_at(d: DrawingData, track_id: int, m: float):
    cands = [n for n in d.tins if n.track_id == track_id and
             min(n.start_m, n.end_m) - 1 <= m <= max(n.start_m, n.end_m) + 1]
    real = [n for n in cands if not _is_piece(d, n)] or cands
    return min(real, key=lambda n: _tin_rank(d, n), default=None)


def _tin_near(d: DrawingData, track_id: int, m: float, reach: float = 60.0):
    """The TIN at chainage m on a line; failing that the nearest one within `reach` m (a turnout's
    far end often lies a little beyond the TIN rows entered for the line it leads to)."""
    n = _tin_at(d, track_id, m)
    if n is not None:
        return n
    cands = [(max(min(o.start_m, o.end_m) - m, m - max(o.start_m, o.end_m), 0.0), o) for o in d.tins
             if o.track_id == track_id]
    cands = [(dist, o) for dist, o in cands if dist <= reach and not _is_piece(d, o)] or             [(dist, o) for dist, o in cands if dist <= reach]
    return min(cands, key=lambda c: (c[0], _tin_rank(d, c[1])), default=(0, None))[1]


def _visible(d: DrawingData, n, lo: float, hi: float) -> float:
    """Length of [lo, hi] of row n not covered by a likelier TIN row on its line."""
    better = sorted((max(lo, min(o.start_m, o.end_m)), min(hi, max(o.start_m, o.end_m))) for o in d.tins
                    if o is not n and o.track_id == n.track_id and o.tin_no != n.tin_no
                    and _tin_rank(d, o) < _tin_rank(d, n))
    covered, cur = 0.0, lo
    for a, b in better:
        if b <= cur:
            continue
        a = max(a, cur)
        if a < b:
            covered += b - a
            cur = b
    return (hi - lo) - covered


def _tin_rgb(n) -> tuple:
    if n is None:
        return GREY
    if n.non_kavach:
        return (255, 255, 255)
    return colour(n.color) or GREY


class _Turnout:
    def __init__(self, e: DElement, ta: int, tb: int | None, a_m: float, b_m: float, b_given: bool):
        self.e, self.ta, self.tb, self.a_m, self.b_m, self.b_given = e, ta, tb, a_m, b_m, b_given
        self.tag: DTag | None = None
        self.b_inferred = False        # B-end worked out from the T tag (the point centre), not stated
        self.stub = 0
        self.xa = self.xb = self.ya = self.yb = 0.0


def _turnouts(d: DrawingData, plans: dict, order: list) -> list[_Turnout]:
    """Points with their A-end (on their line) and B-end (on the line they lead to).
    Without a stated B-end: the facing points of a crossover on the other line, else
    the nearer end of a loop, else 60 m along."""
    pts = [e for e in d.elements if e.element_type == POINTS and e.track_id in plans]
    out, used = [], set()
    for e in sorted(pts, key=lambda e: e.location_m):
        if id(e) in used:
            continue
        used.add(id(e))
        if e.to_track_id in plans:
            if e.b_end_m is not None:
                out.append(_Turnout(e, e.track_id, e.to_track_id, e.location_m, e.b_end_m, True))
                continue
            mate = next((q for q in pts if id(q) not in used and q.track_id == e.to_track_id
                         and q.to_track_id == e.track_id and abs(q.location_m - e.location_m) <= 250), None)
            if mate is not None:
                used.add(id(mate))
                to = _Turnout(e, e.track_id, e.to_track_id, e.location_m, mate.location_m, True)
                to.mate = mate
                out.append(to)
                continue
            pb = plans[e.to_track_id].t
            lo, hi = min(pb.start_m, pb.end_m), max(pb.start_m, pb.end_m)
            near = lo if abs(lo - e.location_m) <= abs(hi - e.location_m) else hi
            b = near if abs(near - e.location_m) <= 250 else e.location_m + (60 if (lo + hi) / 2 > e.location_m else -60)
            out.append(_Turnout(e, e.track_id, e.to_track_id, e.location_m, b, False))
        else:
            to = _Turnout(e, e.track_id, None, e.location_m, e.location_m + 40, False)
            idx = [p.t.id for p in order].index(e.track_id)
            to.stub = 1 if idx == 0 else -1
            out.append(to)
    # turnout (T) tags: the one placed for (linked to) the points first; else a T tag
    # whose chainage lies between the turnout's A-end and B-end -- preferably on one of
    # its two lines, but on any line if that is the only one (a T tag is often entered
    # against the loop it leads to).
    for to in out:
        to.tag = next((t for t in d.tags if t.tag_type == "T" and t.linked_ref
                       and t.linked_ref in (to.e.ref, getattr(to, "mate", to.e).ref)), None)
    # The T tag stands at the centre of its points -- half way between the A-end and the B-end.
    # So where the B-end is not stated, it is 2 x (T tag) - A-end. Each such turnout takes the
    # nearest T tag (within 250 m of its A-end) that is on one of its two lines and that no other
    # turnout has linked or taken. Entering the B-end, or linking the T tag, always overrides this.
    claimed = {id(to.tag) for to in out if to.tag is not None}
    for to in out:
        if to.tb is not None and not to.b_given and to.tag is not None:
            to.b_m, to.b_inferred = 2 * to.tag.location_m - to.a_m, True
    pairs = sorted(((abs(t.location_m - to.a_m), i, j) for i, to in enumerate(out)
                    if to.tb is not None and not to.b_given and to.tag is None
                    for j, t in enumerate(d.tags) if t.tag_type == "T" and id(t) not in claimed and not t.linked_ref
                    and t.track_id in (to.ta, to.tb)),          # on one of the points' own two lines
                   key=lambda x: x[0])
    taken: set = set()
    for dist, i, j in pairs:
        t, to = d.tags[j], out[i]
        if dist > 250 or i in taken or id(t) in claimed:
            continue
        taken.add(i)
        claimed.add(id(t))
        to.tag, to.b_m, to.b_inferred = t, 2 * t.location_m - to.a_m, True
    for to in sorted([o for o in out if o.tag is None and o.tb is not None], key=lambda o: abs(o.b_m - o.a_m)):
        lo, hi = min(to.a_m, to.b_m) - 5, max(to.a_m, to.b_m) + 5
        cands = [t for t in d.tags if t.tag_type == "T" and id(t) not in claimed and not t.linked_ref
                 and lo <= t.location_m <= hi]
        if cands:
            mid = (to.a_m + to.b_m) / 2
            to.tag = min(cands, key=lambda t: (t.track_id not in (to.ta, to.tb), abs(t.location_m - mid)))
            claimed.add(id(to.tag))
    return out


def _collect(d: DrawingData, tracks: list) -> tuple[dict, list]:
    plans = {t.id: _LinePlan(t) for t in tracks}
    order = [plans[t.id] for t in tracks]
    turnouts = _turnouts(d, plans, order)
    on_turnout = {id(to.tag) for to in turnouts if to.tag is not None}

    # tags on their line: one symbol per location (a co-located main + duplicate share it)
    groups: dict[str, list] = {}
    for t in d.tags:
        if t.pair_group:
            groups.setdefault(t.pair_group, []).append(t)
    for p in order:
        on = sorted([t for t in d.tags if t.track_id == p.t.id and id(t) not in on_turnout],
                    key=lambda t: t.location_m)
        drawn: list = []
        for t in on:
            mates = [g for g in groups.get(t.pair_group or "", []) if g is not t]
            if any(abs(g.location_m - t.location_m) < 0.5 and g in drawn for g in mates):
                continue
            together = [t] + [g for g in mates if abs(g.location_m - t.location_m) < 0.5]
            p.tags.append((t, " / ".join(g.ref for g in together), groups.get(t.pair_group or "", [])))
            drawn.append(t)

    # signals, shunt signals and boards on posts -- one copy of a signal entered on two lines
    from ..rules.layout_rules import duplicate_elements
    dups = duplicate_elements([(id(e), e.ref, e.element_type, e.location_m, e.track_id) for e in d.elements],
                              [(t.ref, t.location_m, t.track_id) for t in d.tags if t.tag_type == "S"],
                              {t.id: t.line_type for t in tracks})
    extra_names: dict = {}       # names only on a dropped copy (SH8 of "S5/SH8") go to the kept one
    from ..rules.layout_rules import _ref_parts
    for e in d.elements:
        if id(e) in dups:
            kept = dups[id(e)][0]
            missing = [x for x in e.ref.replace(" ", "").split("/") if x and x.upper() not in _ref_parts(kept[1])]
            extra_names.setdefault(kept[0], []).extend(missing)
    posts: dict = {}
    for e in sorted(d.elements, key=lambda e: e.location_m):
        if id(e) in dups:
            continue
        p = plans.get(e.track_id)
        if p is None or e.element_type in (POINTS, "LC Gate", "Fouling Mark", "Sand Hump", "Marker Board", "Axle Counter",
                                           "Whistle Board (W/L)"):
            continue
        trav = _travel(e.direction, d.dn_direction)
        if trav is None and "BSLB" in e.element_type:
            # a BSLB board stands for the trains arriving along the line, whichever way its S tag is
            # programmed (Aler R-785: Reverse tag, board on the Nominal side), so it follows the line
            from ..domain import expected_line_direction
            trav = expected_line_direction(p.t.line_type, d.dn_direction)
            trav = trav if trav in ("Nominal", "Reverse") else None
        if trav is None:
            foot = [t for t, _, _ in p.tags if t.tag_type == "S" and abs(t.location_m - e.location_m) <= 3]
            trav = _travel(foot[0].direction, d.dn_direction) if foot else None
        if trav is None:
            from ..domain import expected_line_direction
            trav = expected_line_direction(p.t.line_type, d.dn_direction) or "Nominal"
        side, tv = _sig_side(trav), (1 if trav == "Nominal" else -1)
        pref = (e.side_pref or "").lower()
        if pref in ("above", "below"):                  # the designer's choice of side overrides the direction rule
            side = 1 if pref == "above" else -1
        et = e.element_type
        key = (p.t.id, side, round(e.location_m))
        lamps, route, ri_t, ri_c = _aspect_list(e.aspects)
        if "BSLB" in et or "Stop Board" in et or "Berthing" in et:
            board = "BSLB" if "BSLB" in et else "SB" if "Stop" in et else "BTE"
            sig = _Sig("board", e.location_m, side, tv, names=[e.ref], board=board)
        elif et == "Calling-on Signal" or lamps[:1] == ["C"]:
            sig = _Sig("signal", e.location_m, side, tv, calling=[e.ref],
                       calling_lens=[l for l in lamps if l in ("R", "Y", "G")] or ["Y"])
        elif et == "Shunt Signal" or lamps == ["SH"]:
            sig = _Sig("shunt", e.location_m, side, tv, names=[e.ref])
        else:
            sig = _Sig("signal", e.location_m, side, tv, names=[e.ref], aspects=lamps, route=route, ri_type=ri_t, ri_char=ri_c,
                       default=e.aspects_default, home="Home" in et)
        for nm in extra_names.get(id(e), []):
            if nm not in sig.names and nm not in sig.calling:
                sig.names.append(nm)
        old = posts.get(key)
        if old is None:
            posts[key] = sig
            p.sigs.append(sig)
            continue
        # a second element on the same post: combine (home + calling-on + shunt, or a row entered twice)
        if sig.kind == "board":
            continue
        if sig.kind == "shunt":
            if old.kind == "shunt":
                continue                                  # the same shunt entered twice
            old.shunts += [n for n in sig.names if n not in old.shunts]     # on a main signal's post: its own symbol
            continue
        if old.kind in ("board", "shunt") and sig.kind == "signal":
            sig.calling += old.calling
            if old.kind == "shunt":
                sig.shunts += old.names
            old.__dict__.update(sig.__dict__)
            continue
        old.calling_lens += [l for l in sig.calling_lens if l not in old.calling_lens]
        old.home = old.home or sig.home
        old.calling += [c for c in sig.calling if c not in old.calling]
        if sig.aspects and (len(sig.aspects) + sig.route > len(old.aspects) + old.route):
            old.aspects, old.route, old.default = sig.aspects, sig.route, sig.default
            old.ri_type, old.ri_char = sig.ri_type, sig.ri_char
        for n in sig.names:
            if n not in old.names and not any(n == f"{a}/{b}" for a in old.names for b in old.calling + old.names):
                # "S1/S1A" next to "S1" and "S1A" adds nothing
                parts = n.replace(" ", "").split("/")
                if not all(any(q.replace(" ", "") == pp for q in old.names + old.calling) for pp in parts):
                    old.names.append(n)
    # a Home signal whose track circuit starts or ends within a few metres of it: the boundary is marked at the
    # end of its head, on the head's side (the CAD's slanted tick: "1AT track will end there")
    for a in d.annotations:
        if a.kind != "Track circuit" or a.track_id not in plans:
            continue
        for b in (a.start_m, a.end_m):
            if b is None:
                continue
            for sg in plans[a.track_id].sigs:
                if sg.kind == "signal" and sg.home and sg.names and abs(sg.m - b) <= TC_NEAR_M:
                    sg.tc_mark = True
    # a junction route indicator has an arm towards each line a train can be turned on to beyond the signal: one for each
    # set of facing points ahead of it (Aler S1 one arm, S29 two). Its head then carries no track circuit tick.
    for p in order:
        for sg in p.sigs:
            if sg.kind != "signal" or not sg.route or sg.ri_type not in ("", "J"):
                continue
            arms = set()
            # only the points up to the starter that ends the route this signal admits trains on to
            ahead = [(e.location_m - sg.m) * sg.travel for e in d.elements
                     if e.track_id == p.t.id and "Starter" in e.element_type and (e.location_m - sg.m) * sg.travel > 0]
            reach = min(ahead, default=float("inf"))
            for e in d.elements:
                if e.element_type != POINTS or e.b_end_m is None or e.to_track_id not in plans:
                    continue
                for here, other, there in ((e.track_id, e.to_track_id, e.b_end_m), (e.to_track_id, e.track_id, e.location_m)):
                    near = e.location_m if here == e.track_id else e.b_end_m
                    if here == p.t.id and 0 < (near - sg.m) * sg.travel < reach and (there - near) * sg.travel > 0:
                        arms.add(1 if order.index(plans[other]) < order.index(p) else -1)      # listed top to bottom
            sg.ri_arms = tuple(sorted(arms, reverse=True))
            if arms:
                sg.tc_mark = False
    # a shunt signal named inside a main signal's name ("S5/SH8") stands on that post: it is drawn as its own
    # position-light symbol in front of the main head, not left as text
    import re
    for p in order:
        for sg in list(p.sigs):
            if sg.kind != "signal":
                continue
            shunts = [n for nm in sg.names for n in nm.replace(" ", "").split("/") if re.match(r"^SH\d+[A-Z]?$", n, re.I)]
            if not shunts:
                continue
            keep = []
            for nm in sg.names:
                parts = [x for x in nm.replace(" ", "").split("/") if x]
                rest = [x for x in parts if not re.match(r"^SH\d+[A-Z]?$", x, re.I)]
                if rest:
                    keep.append("/".join(rest))
            if keep:
                sg.names = keep
            for n in shunts:
                dup = next((q for q in p.sigs if q.kind == "shunt" and n.upper() in [x.upper() for x in q.names]
                            and abs(q.m - sg.m) <= 3), None)
                if dup is not None:
                    p.sigs.remove(dup)                    # entered as its own element too: one symbol, on the post
                if n.upper() not in [x.upper() for x in sg.shunts]:
                    sg.shunts.append(n)
    return plans, turnouts


def _tin_label_homes(d: DrawingData, order: list) -> dict:
    """tin_no -> (line id, from_m, to_m): where that TIN's number is written. A TIN that runs on
    several lines (N-169 on DN MAIN and the COMMON LOOP) is labelled once, on the line where it
    runs the longest (the first such line in sheet order on a tie)."""
    best: dict = {}
    for p in order:
        spans: dict = {}
        for n in d.tins:
            if n.track_id != p.t.id:
                continue
            lo, hi = _clip(n, p.t)
            if hi - lo < 0.5:
                continue
            vis = _visible(d, n, lo, hi)
            if _is_piece(d, n) or (vis < 0.3 * (hi - lo) and vis < 30):
                continue                   # hidden under the line's own TIN: don't label it
            a, b = spans.get(n.tin_no, (lo, hi))
            spans[n.tin_no] = (min(a, lo), max(b, hi))
        for no, (lo, hi) in spans.items():
            if no not in best or hi - lo > best[no][2] - best[no][1] + 0.5:
                best[no] = (p.t.id, lo, hi)
    return best


def _zone_obstacles(p: "_LinePlan", ax) -> None:
    """What stands beside the line that labels must keep clear of: signal heads (with their
    names), and the reference-distance lines with their end ticks. Labels then sit right
    beside the line wherever nothing is in the way, instead of outside everything."""
    for sg in p.sigs:
        lo, hi = sg.extent()
        p.lanes[sg.side].obstacles.append((lo - 0.4, hi + 0.4, 0.0, sg.top() + 0.4))
    for fx in getattr(p, "fouling", []):
        p.lanes[1].obstacles.append((fx - 1.6, fx + 3.6, 0.0, 7.0))
    for dm in p.dims:
        off = p.dim_off(dm.side, dm.row)
        xa, xb = ax(dm.a), ax(dm.b)
        ob = p.lanes[dm.side].obstacles
        ob.append((xa - 0.7, xa + 0.7, 0.0, off + 0.8))
        ob.append((xb - 0.7, xb + 0.7, 0.0, off + 0.8))
        ob.append((xa, xb, off - 0.9, off + 2.8))


DIM_MAX_M = 250.0      # approach distances are 150-250 m; shorter ones (< 150 m) for starters. Nothing longer is dimensioned.


def _linked_element(d: DrawingData, t: DTag):
    """The element a tag is placed for: same reference, on the tag's own line if there are several."""
    c = [e for e in d.elements if t.linked_ref and e.ref == t.linked_ref]
    return min(c, key=lambda e: (e.track_id != t.track_id, abs(e.location_m - t.location_m)), default=None)


def _dims(d: DrawingData, plans: dict) -> None:
    """Reference distances, as on the approved layouts: from the tag in the rear (the approach tag, or a
    shunt signal's foot tag) to the signal-foot (S) tag of a main or distant signal or a stop board -- 200 m,
    or less for a starter (123 m, 125 m on Aler); and from a gate (G) tag to its LC gate (600 m).
    Not dimensioned: shunt signals' own foot tags, adjacent-line (L) and dead-stop (D) tags, and any
    distance over 250 m."""
    lcs = [e for e in d.elements if e.element_type == "LC Gate"]
    for p in plans.values():
        tags = sorted([t for t, _, _ in p.tags], key=lambda t: t.location_m)
        seen = set()

        def add(a, b, side):
            k = (round(min(a, b)), round(max(a, b)))
            if abs(b - a) >= 1 and k not in seen:
                seen.add(k)
                p.dims.append(_Dim(min(a, b), max(a, b), side))
        for i, t in enumerate(tags):
            trav = _travel(t.direction, d.dn_direction) or "Nominal"
            side = _sig_side(trav)
            bslb = any(sg.kind == "board" and sg.board == "BSLB" and abs(sg.m - t.location_m) <= 3 for sg in p.sigs)
            if t.tag_type == "S" and not bslb:
                el = _linked_element(d, t)
                if el is not None and any(k in el.element_type for k in ("Shunt", "Calling-on", "Calling on")):
                    continue                                   # a shunt signal's foot tag
                rear = tags[i - 1] if trav == "Nominal" and i > 0 else (tags[i + 1] if trav == "Reverse" and
                                                                         i + 1 < len(tags) else None)
                if rear is not None and abs(rear.location_m - t.location_m) <= DIM_MAX_M:
                    add(rear.location_m, t.location_m, side)
            elif t.tag_type == "G" and lcs:
                lc = min(lcs, key=lambda e: abs(e.location_m - t.location_m))
                if abs(lc.location_m - t.location_m) <= 2000:
                    add(t.location_m, lc.location_m, side)


# ---------------------------------------------------------------------------
# Sheet
# ---------------------------------------------------------------------------
def build(d: DrawingData) -> Scene:
    d._doubt = None
    tracks = ordered_tracks(d.tracks or [])
    if not tracks:
        w = max(W, _blocks_width(d) + 2 * MARGIN)
        s = _sheet(d, w, H)
        s.add(Text((X0 + w - 20) / 2, (H + BLOCKS_TOP) / 2, "No lines recorded for this station -- record its "
                   "lines (Registers tab) to draw the layout", 3.5, anchor="middle", rgb=FAINT))
        _blocks(s, d, w)
        return s
    plans, turnouts = _collect(d, tracks)
    _dims(d, plans)
    order = [plans[t.id] for t in tracks]

    # sheet width: the axis at UNIT_MM per unit, and room for the blocks
    probe = Axis(_axis_points(d, tracks, turnouts))
    need_w = max(probe.units * UNIT_MM + X0 + 20 + 2 * END_W, _blocks_width(d) + 2 * MARGIN, W)
    w = need_w
    for _ in range(2):
        need_h = _arrange(d, order, turnouts, w, measure=True)
        w, h = _pick_sheet(need_w, need_h)
    _arrange(d, order, turnouts, w, measure=False, h=h)
    s = _sheet(d, w, h)
    _draw(s, d, order, plans, turnouts, w, h)
    _blocks(s, d, w)
    return s


def _pick_sheet(need_w: float, need_h: float) -> tuple[float, float]:
    for _, sw, sh in SHEETS:
        if need_w <= sw and need_h <= sh and sh <= max(need_h * 1.7, 297):
            return sw, sh
    return math.ceil(max(need_w, W) / 10) * 10, math.ceil(max(need_h, H) / 10) * 10


def _axis_points(d: DrawingData, tracks: list, turnouts: list) -> list:
    pts = [t.start_m for t in tracks] + [t.end_m for t in tracks]
    pts += [t.location_m for t in d.tags] + [e.location_m for e in d.elements]
    pts += [n.start_m for n in d.tins] + [n.end_m for n in d.tins] + [b.location_m for b in d.borders]
    pts += [to.b_m for to in turnouts] + [tw.location_m for tw in d.towers]
    pts += [a.start_m for a in d.annotations] + [a.end_m for a in d.annotations if a.end_m is not None]
    if d.centre_line_m is not None:
        pts.append(d.centre_line_m)
    return pts


END_W = 48.0               # each end of the plan: main lines run on, adjacent station named
TC_NEAR_M = 6.0             # a track circuit boundary this near a Home signal is marked on its head
SHUNT_R = 4.2             # a shunt signal's quarter disc, as on the approved layouts
ABS_LEN = 12.0             # height of the vertical ABS (arrow and text) written at a turnout end
SIDING_NEAR_M = 300.0       # points this near the end of their line lead to a siding that continues the line
SIDING_LEN = 22.0          # a siding that leaves the KAVACH lines (a stub turnout) runs on this far, to a buffer stop


def _x_range(w: float, ends: bool = True) -> tuple[float, float]:
    return (X0 + END_W, w - 20.0 - END_W) if ends else (X0, w - 20.0)


def _sync_dims(order: list) -> None:
    """A reference distance is drawn on the same side as the signal it belongs to (a signal set to the other
    side of the line takes its distance with it)."""
    for p in order:
        for dm in p.dims:
            post = next((g for g in p.sigs if g.kind != "board" and (abs(g.m - dm.a) <= 3 or abs(g.m - dm.b) <= 3)), None)
            if post is not None:
                dm.side = post.side


def _arrange(d: DrawingData, order: list, turnouts: list, w: float, measure: bool, h: float = 0.0) -> float:
    """Positions everything for a sheet `w` wide; returns the height it needs. With
    measure=False, also sets the y of each line on a sheet `h` high."""
    sheet_w = w                       # `w` is reused below for label widths
    x0, x1 = _x_range(w)
    tracks = [p.t for p in order]
    ax = Axis(_axis_points(d, tracks, turnouts), x0, x1)
    d._ax = ax
    idx = {p.t.id: i for i, p in enumerate(order)}
    plans = {p.t.id: p for p in order}

    _sync_dims(order)

    # signal tiers: two heads (with their names) that would touch go on different tiers
    for p in order:
        for side in (1, -1):
            placed = []
            for sg in sorted([s for s in p.sigs if s.side == side], key=lambda s: s.m):
                sg.x = ax(sg.m)
                lo, hi = sg.extent()
                tier = 0
                while any(t == tier and lo < h2 + 1.0 and l2 < hi + 1.0 for l2, h2, t in placed):
                    tier += 1
                sg.tier = tier
                placed.append((lo, hi, tier))
        # reference distances: rows so their captions don't touch
        for side in (1, -1):
            ends: list = []
            for dm in sorted([q for q in p.dims if q.side == side], key=lambda q: q.a):
                xa, xb = ax(dm.a), ax(dm.b)
                for r, right in enumerate(ends):
                    if xa > right + 1.0:
                        dm.row, ends[r] = r, xb
                        break
                else:
                    dm.row = len(ends)
                    ends.append(xb)
            p.dim_rows[side] = len(ends)

    # labels
    tin_homes = _tin_label_homes(d, order)
    for p in order:
        for side in (1, -1):
            p.lanes[side].labs = []
            p.lanes[side].obstacles = []
            p.lanes[side].soft = []
        p.fouling = [ax(e.location_m) for e in d.elements if e.element_type == "Fouling Mark" and e.track_id == p.t.id]
        _zone_obstacles(p, ax)
        for t, refs, group in p.tags:
            trav = _travel(t.direction, d.dn_direction) or "Nominal"
            side = -_sig_side(trav)                # tag labels opposite their signals
            post = next((g for g in p.sigs if abs(g.m - t.location_m) <= 3), None) if t.tag_type == "S" else None
            if post is not None:
                side = -post.side                  # ... and a foot tag's label opposite the signal it is at
            else:                                  # an approach tag follows the signal it is dimensioned to
                dm = next((q for q in p.dims if abs(q.a - t.location_m) <= 1 or abs(q.b - t.location_m) <= 1), None)
                if dm is not None:
                    side = -dm.side
            if t.tag_type == "A" and t.abs2_m is not None:
                where = [f"ABS-1 {km(t.location_m)}", f"ABS-2 {km(t.abs2_m)}"]
            else:
                where = [km(t.location_m)]
            num = f" #{t.number}" if t.number is not None and str(t.number) not in refs else ""
            lb = _tag_lab(ax(t.location_m), refs + num, where, (170, 110, 0) if t.is_border else BLUE)
            lb.anchor_off = TAG / 2
            p.lanes[side].labs.append(lb)
        # TIN numbers in a red box beside the band (never on it): each TIN number once on the sheet,
        # on the line where that TIN runs the longest (as on the approved layouts)
        for no, (tid, lo, hi) in tin_homes.items():
            if tid != p.t.id:
                continue
            lb = _Lab((ax(lo) + ax(hi)) / 2, [(f"N-{no}", 2.1, RED, False, True)], BAND / 2)
            lb.pri = -1                                    # TIN numbers take the spots nearest their TIN
            p.lanes[1].labs.append(lb)
        # signal names are drawn with the head; LC gates get their caption at the top
    for b in d.borders:
        p = plans.get(b.track_id)
        if p is not None:
            side, texts_ = _comm_texts(d, b)
            top_ = _border_box_top(p, b, side)
            bx = ax(b.location_m)
            sg_ = next((g for g in p.sigs if g.side == side and abs(g.m - b.location_m) <= 3), None)
            blo, bhi = bx - TAG / 2 - 1.2, bx + TAG / 2 + 1.2
            if sg_ is not None:
                ea, ec = sg_.extent()
                blo, bhi = min(blo, ea - 0.6), max(bhi, ec + 0.6)
            p.lanes[side].obstacles.append((blo - 0.4, bhi + 0.4, 0.0, top_ + 0.4))
            lb = _Lab(bx, [(f"{texts_[0]}      |      {texts_[1]}", 1.7, INK, False, False)], top_)
            lb.comm = texts_
            p.lanes[side].labs.append(lb)
    # annotations: track circuit names under the line, section notes and site features above it
    for a in d.annotations:
        p = plans.get(a.track_id)
        if p is None:
            continue
        mid = ax((a.start_m + a.end_m) / 2) if a.end_m is not None else ax(a.start_m)
        if a.kind == "Track circuit":
            p.lanes[-1].labs.append(_Lab(mid, [(a.label, 1.9, (60, 60, 60), True, False)], BAND / 2))
        elif a.kind == "Section note":
            p.lanes[1].labs.append(_Lab(mid, [(f"({a.label})", 1.9, INK, False, False)], BAND / 2))
        elif "hump" not in a.label.lower():       # a sand hump writes its own name beside the symbol
            p.lanes[1].labs.append(_Lab(mid, [(a.label.upper(), 1.9, (90, 50, 0), True, False)], BAND / 2))
    # turnout ends: the points' name is written beside each end (left of it, level with the tab) and the
    # A-end / B-end ABS vertically beside it, as on the approved layouts (see _point_abs); labels keep clear
    for to in turnouts:
        pa = plans[to.ta]
        names = _end_names(to)

        def zone(lane, x, nm, away):
            """The vertical ABS (a narrow column, tall) and the name (a low strip beyond it)."""
            w = text_len(nm, LBL, True)
            if away < 0:
                lane.obstacles.append((x - 1.2, x + 2.1, 0.0, ABS_LEN + 2.4))
                lane.soft.append((x - 2.7 - w, x - 1.2, 0.0, 4.8))
            else:
                lane.obstacles.append((x - 2.1, x + 1.2, 0.0, ABS_LEN + 2.4))
                lane.soft.append((x + 1.2, x + 2.7 + w, 0.0, 4.8))
        xa_, xb_ = ax(to.a_m), ax(to.b_m)

        def end_side(plan, x, nm, away, want):
            """The side of the line the end's text goes on: the side facing the other line, or the far side
            when a signal head or board stands there at that x."""
            w = text_len(nm, LBL, True)
            lo, hi = (x - 3.0 - w, x + 2.2) if away < 0 else (x - 2.2, x + 3.0 + w)
            bad = any(g.side == want and g.extent()[0] < hi and lo < g.extent()[1] for g in plan.sigs)
            return -want if bad else want
        if to.tb is not None:
            pb = plans[to.tb]
            to.sa = 1 if idx[to.tb] < idx[to.ta] else -1
            away_a, away_b = (-1 if xb_ >= xa_ else 1), (-1 if xa_ >= xb_ else 1)
            to.side_a = end_side(pa, xa_, names[0], away_a, to.sa)
            to.side_b = end_side(pb, xb_, names[1], away_b, -to.sa)
            zone(pa.lanes[to.side_a], xa_, names[0], away_a)
            zone(pb.lanes[to.side_b], xb_, names[1], away_b)
        else:
            to.sa = to.stub
            to.side_a = end_side(pa, xa_, names[0], -1, to.stub)
            zone(pa.lanes[to.side_a], xa_, names[0], -1)
    # LC gate caption beside the topmost line it crosses (QFTL obs. 3)
    for e in [e for e in d.elements if e.element_type == "LC Gate"]:
        crossed = _lc_crossed(e, order)
        lines = [(t, 2.0 if i == 0 else 1.8, (0, 0, 140), i == 0, False) for i, t in enumerate(_lc_caption(e))]
        lines.reverse()                     # above the line: the title on top
        crossed[0].lanes[1].labs.append(_Lab(ax(e.location_m), lines, 6.0))
    order[0].lc_top = TOWER_H if d.towers else 0.0
    # each line's name (with its running direction) at its start, beside the band
    from ..domain import expected_line_direction
    for p in order:
        nm = p.t.name + ("" if p.t.is_kavach else " (non-KAVACH)")
        w = text_len(nm, 2.4, True) + 8
        lb = _Lab(ax(min(p.t.start_m, p.t.end_m)) + w / 2 + 4, [(nm, 2.4, INK, True, False)], BAND / 2)
        lb.arrow = {"Nominal": 1, "Reverse": -1}.get(expected_line_direction(p.t.line_type, d.dn_direction) or "", 0)
        p.lanes[1].labs.append(lb)

    # an LC gate's road crosses the lines it spans: labels keep clear of its edges, booms and ABS text
    # (its own caption, above the top line, ends up beyond the boom)
    for e in [e for e in d.elements if e.element_type == "LC Gate"]:
        gx = ax(e.location_m)
        crossed = _lc_crossed(e, order)
        for p in crossed:
            for side in (1, -1):
                p.lanes[side].obstacles.append((gx - 2.9, gx + 6.4, 0.0, 12.0))

    # pack labels once without turnouts in the way, to size the gaps between lines
    for p in order:
        for side in (1, -1):
            ln = p.lanes[side]
            ln.start = p.lane_start(side)
            ln.pack(x0, x1)
            ln.place_offsets()
    gaps = [a.extent(-1) + b.extent(1) + 3 for a, b in zip(order, order[1:])]
    gaps = [max(g, 22.0) for g in gaps]
    top_room = order[0].extent(1) + 16.0         # + the running-direction legend
    bottom_room = order[-1].extent(-1)
    need_plan = top_room + sum(gaps) + bottom_room
    need_h = need_plan + BLOCKS_TOP + 6 + 22 + TITLE_H + MARGIN + 6
    if measure:
        return need_h

    # y of each line
    top = h - MARGIN - TITLE_H - 4
    bottom = BLOCKS_TOP + 6 + 22
    spare = max(0.0, (top - bottom) - need_plan)
    extra = min(spare / (len(order) + 1), 4.0)          # keep the lines close, as on the manual layouts
    y = top - extra - top_room
    for i, p in enumerate(order):
        if i:
            y -= gaps[i - 1] + extra
        p.y = y
    # turnout geometry, then pack again with the turnouts as obstacles
    for p in order:
        p.x_from, p.x_to = ax(min(p.t.start_m, p.t.end_m)), ax(max(p.t.start_m, p.t.end_m))
    for to in turnouts:
        pa = plans[to.ta]
        to.xa, to.ya = ax(to.a_m), pa.y
        if to.tb is not None:
            pb = plans[to.tb]
            to.xb, to.yb = ax(to.b_m), pb.y
            if abs(to.xb - to.xa) < 6:
                to.xb = to.xa + (6 if to.b_m >= to.a_m else -6)
            pb.x_from, pb.x_to = min(pb.x_from, to.xb), max(pb.x_to, to.xb)
        else:
            to.xb, to.yb = to.xa + 6, pa.y + to.stub * 12
            lo_m, hi_m = min(pa.t.start_m, pa.t.end_m), max(pa.t.start_m, pa.t.end_m)
            to.cont = 0
            if min(abs(to.a_m - hi_m), abs(to.a_m - lo_m)) <= SIDING_NEAR_M:    # the line runs straight on to the siding
                to.cont = 1 if abs(to.a_m - hi_m) <= abs(to.a_m - lo_m) else -1
                to.room = max(14.0, (sheet_w - 40.0 - pa.x_to) if to.cont > 0 else (pa.x_from - (X0 + 8.0)))
        pa.x_from, pa.x_to = min(pa.x_from, to.xa), max(pa.x_to, to.xa)
        to.path = _turnout_path(to)
    for p in order:
        for side in (1, -1):
            ln = p.lanes[side]
            for to in turnouts:
                (xa, ya), (xb, yb) = to.path[1], to.path[2]
                for _ in [0]:
                    # where the turnout band passes through this lane, as an obstacle
                    lo_y, hi_y = sorted((ya, yb))
                    for f0 in range(0, 60, 2):
                        yy = p.y + side * (ln.start + f0)
                        if lo_y <= yy <= hi_y and hi_y > lo_y:
                            xx = xa + (xb - xa) * (yy - ya) / (yb - ya)
                            ln.obstacles.append((xx - 2.2, xx + 2.2, ln.start + f0 - 1, ln.start + f0 + 3))
                    if to.tb is None and to.ta == p.t.id and side == to.stub:
                        # a siding leaving this line: its stub and the siding line beyond it
                        ln.obstacles.append((to.xa - 2.0, to.xb + SIDING_LEN + 2.5, 0.0,
                                             abs(to.yb - p.y) + BAND + 4.0))
            ln.pack(x0, x1)
            ln.place_offsets()
    return need_h


def _clip(n: DTin, t: DTrack) -> tuple[float, float]:
    lo, hi = min(n.start_m, n.end_m), max(n.start_m, n.end_m)
    tlo, thi = min(t.start_m, t.end_m), max(t.start_m, t.end_m)
    return max(lo, tlo), min(hi, thi)


def _station_id(d: DrawingData) -> str:
    sid = (d.kavach_station_id or "").strip()
    return sid.zfill(5) if sid.isdigit() else sid


def _sheet(d: DrawingData, w: float, h: float) -> Scene:
    """Frame and the heading as on the manual layouts: station name, station ID and
    the absolute location of the station (centre line)."""
    s = Scene(w, h, title=f"RFID Tag / TIN Layout - {d.station_name}")
    s.add(Rect(MARGIN, MARGIN, w - 2 * MARGIN, h - 2 * MARGIN, layer="FRAME", width=0.5))
    name = d.station_name.upper()
    nw = text_len(name, 6.0, False)
    y = h - MARGIN - 9
    s.add(Text(w / 2, y, name, 6.0, "TITLE", anchor="middle"),
          Line(w / 2 - nw / 2 * 0.85, y - 1.6, w / 2 + nw / 2 * 0.85, y - 1.6, "TITLE", width=0.35),
          Text(w / 2, y - 5.6, f"STATION ID-{_station_id(d)}", 2.6, "TITLE", anchor="middle"))
    if d.centre_line_m is not None:
        s.add(Text(w / 2, y - 9.6, f"ABSOLUTE LOCATION: {km(d.centre_line_m)}", 2.6, "TITLE", anchor="middle"))
    # north arrow, as on the manual layouts (the sheet is not geographically oriented; it marks the
    # direction the drawing's top edge is taken to point)
    nx, ny = w / 2 + max(nw / 2 + 28, 60), y - 6
    s.add(Line(nx, ny - 5, nx, ny + 5, "TITLE", width=0.35),
          Poly([(nx, ny + 7), (nx - 1.6, ny + 3), (nx + 1.6, ny + 3)], "TITLE", fill=INK, width=0.05),
          Text(nx, ny + 8.2, "N", 2.6, "TITLE", anchor="middle", bold=True))
    return s


def _draw(s: Scene, d: DrawingData, order: list, plans: dict, turnouts: list, w: float, h: float) -> None:
    ax = d._ax
    x0, x1 = _x_range(w)
    y_of = {p.t.id: p.y for p in order}
    plan_top = order[0].y + order[0].extent(1)
    plan_bottom = order[-1].y - order[-1].extent(-1)

    # centre line (H2.28)
    if d.centre_line_m is not None:
        x = ax(d.centre_line_m)
        s.add(Line(x, plan_bottom - 4, x, plan_top + 2, "CENTRE", rgb=(200, 0, 0), width=0.3),
              Text(x, plan_top + 3.2, km(d.centre_line_m), 2.6, "CENTRE", (200, 0, 0), anchor="middle"))

    # station building under the centre line, as on the manual layouts (H2.4: the station master's
    # panel centre is the station's reference)
    if d.centre_line_m is not None:
        x = ax(d.centre_line_m)
        s.add(Rect(x - 3, plan_bottom - 12, 6, 4, "CENTRE", stroke=INK, fill=(255, 255, 255), width=0.25),
              Rect(x - 2.3, plan_bottom - 11.4, 4.6, 2.8, "CENTRE", stroke=INK, fill=None, width=0.15),
              Poly(_circle(x, plan_bottom - 10.0, 0.35, 8), "CENTRE", fill=INK, width=0.05),
              Text(x, plan_bottom - 15.2, "STATION BUILDING", 1.9, "CENTRE", anchor="middle"))

    # running directions, as on the manual layouts: "<- UP / DOWN ->", "<- REVERSE / NOMINAL ->"
    up_left = d.dn_direction == "Nominal"        # DN runs to higher km (left to right)
    for xc in (x0 + 22, x1 - 22):
        for i, (a, b) in enumerate((("UP", "DOWN") if up_left else ("DOWN", "UP"), ("REVERSE", "NOMINAL"))):
            yy = plan_top + 12.4 - i * 4.2
            txt = f"{a} / {b}"
            hw = text_len(txt, 2.0) / 2
            s.add(Text(xc, yy - 0.7, txt, 2.0, "TEXT", anchor="middle"),
                  Line(xc - hw - 1, yy, xc - hw - 7, yy, "TEXT", width=0.25),
                  Poly([(xc - hw - 7.5, yy), (xc - hw - 5.9, yy + 0.6), (xc - hw - 5.9, yy - 0.6)], "TEXT",
                       fill=INK, width=0.05),
                  Line(xc + hw + 1, yy, xc + hw + 7, yy, "TEXT", width=0.25),
                  Poly([(xc + hw + 7.5, yy), (xc + hw + 5.9, yy + 0.6), (xc + hw + 5.9, yy - 0.6)], "TEXT",
                       fill=INK, width=0.05))

    # main lines run on to the sheet edge at both ends; the adjacent stations named there
    _line_ends(s, d, order, w)

    # turnouts first: the line bands are drawn over their ends
    _flip_close_turnouts(turnouts)
    for to in turnouts:
        _turnout(s, d, to, plans)

    # lines as bands in their TIN colours, TIN boundaries marked
    unknown = set()
    for p in order:
        y = p.y
        s.add(Rect(p.x_from, y - BAND / 2, p.x_to - p.x_from, BAND, "TRACKS", stroke=INK,
                   fill=(255, 255, 255), width=0.2))
        bounds = set()
        # least likely first, so the line's own TIN ends up on top where rows overlap
        tins = sorted([n for n in d.tins if n.track_id == p.t.id and not _is_piece(d, n)],
                      key=lambda n: tuple(-v for v in _tin_rank(d, n)))
        for n in tins:
            lo, hi = _clip(n, p.t)
            if hi - lo < 0.5:
                continue
            rgb = (255, 255, 255) if n.non_kavach else colour(n.color)
            if rgb is None:
                unknown.add(n.color or "(blank)")
                rgb = GREY
            xa, xb = ax(lo), ax(hi)
            if abs(lo - min(p.t.start_m, p.t.end_m)) < 1:
                xa = p.x_from
            if abs(hi - max(p.t.start_m, p.t.end_m)) < 1:
                xb = p.x_to
            s.add(Rect(xa, y - BAND / 2, xb - xa, BAND, "TINS", stroke=None, fill=rgb))
            bounds.update({round(xa, 2), round(xb, 2)})
        s.add(Rect(p.x_from, y - BAND / 2, p.x_to - p.x_from, BAND, "TRACKS", stroke=INK, fill=None, width=0.2))
        for bx in sorted(bounds):
            if p.x_from + 0.5 < bx < p.x_to - 0.5:
                s.add(Line(bx, y - BAND / 2 - 1.0, bx, y + BAND / 2 + 1.0, "TINS", width=0.45))
    _annotation_marks(s, d, plans)
    if unknown:
        s.add(Text(x0, plan_bottom - 19, "TIN colour(s) not recognised, drawn grey: " + ", ".join(sorted(unknown)),
                   2, "TINS", (200, 0, 0)))

    # T tags on the turnouts (over the line bands), the ABS of each turnout end, and fouling marks
    for to in turnouts:
        _turnout_tag(s, to)
        _turnout_tin_labels(s, d, to)
        _point_abs(s, to, [(e.track_id, e.location_m) for e in d.elements if e.element_type == "Fouling Mark"])
    _fouling_marks(s, d, plans, turnouts)
    _sand_humps(s, d, plans)

    # borders (H2.16): a red box round the border tag and its signal, and the
    # "COMM. EXIT FOR ... <- | -> COMM. ENTRY FOR ..." note, as on the manual layouts
    for b in d.borders:
        x = ax(b.location_m)
        if b.track_id in y_of:
            p = plans[b.track_id]
            side, _ = _comm_texts(d, b)
            top = _border_box_top(p, b, side)
            sg = next((g for g in p.sigs if g.side == side and abs(g.m - b.location_m) <= 3), None)
            lo, hi = x - TAG / 2 - 1.2, x + TAG / 2 + 1.2
            if sg is not None:
                a, c = sg.extent()
                lo, hi = min(lo, a - 0.6), max(hi, c + 0.6)
            y = p.y
            y0, y1 = y - side * (BAND / 2 + 2.2), y + side * top
            s.add(Rect(lo, min(y0, y1), hi - lo, abs(y1 - y0), "BORDER", stroke=RED, fill=None, width=0.35))
        else:
            s.add(Line(x, plan_bottom - 4, x, plan_top, "BORDER", rgb=(0, 90, 200), width=0.35, dash=True),
                  Text(x - 0.8, plan_top - 1, f"BORDER {b.tag_ref} km {km(b.location_m)}", LBL, "BORDER",
                       (0, 90, 200), angle=90, anchor="end"))

    # LC gates: across the lines, with class / gate no. / manning and location
    _lc_gates(s, d, order, plan_top)
    # Stationary KAVACH towers (input 5), along the top
    notes = [p.y + lb.off + 3.5 for p in order for lb in p.lanes[1].labs if getattr(lb, "comm", None)]   # above the COMM. notes
    _towers(s, d, max([order[0].y + order[0].extent(1) - TOWER_H + 5.0] + notes), x0, x1)

    # signals, tags, distances, labels
    for p in order:
        for sg in p.sigs:
            _signal(s, sg, p.y)
        for t, refs, group in p.tags:
            _tag_symbol(s, t, ax(t.location_m), p.y, group, d.dn_direction)
        for dm in p.dims:
            _dim(s, ax(dm.a), ax(dm.b), p.y, dm.side, p.dim_off(dm.side, dm.row), abs(dm.b - dm.a))
    for p in order:
        for side in (1, -1):
            _leaders(s, p, side)
    for p in order:
        for side in (1, -1):
            _labels(s, p, side)

    unplaced = [t.ref for t in d.tags if t.track_id not in y_of]
    if unplaced:
        s.add(Text(x0, plan_bottom - 23, _fit("Not placed on a line, not drawn: " + ", ".join(unplaced), x1 - x0, 2),
                   2, "TEXT", (200, 0, 0)))


def _comm_texts(d: DrawingData, b: DBorder) -> tuple[int, tuple[str, str]]:
    """(side of the line, (left text, right text)) for a border: a train crossing it
    leaves one station's KAVACH and enters the other's."""
    # the border tag: by its ref, else the border tag on that line at the border; the
    # border's "tag" is sometimes the border signal's name -- then the signal's direction
    tag = next((t for t in d.tags if t.ref == b.tag_ref), None) or min(
        [t for t in d.tags if t.is_border and t.track_id == b.track_id and abs(t.location_m - b.location_m) <= 10],
        key=lambda t: abs(t.location_m - b.location_m), default=None)
    trav = _travel(tag.direction, d.dn_direction) if tag is not None else None
    if trav is None:
        el = next((e for e in d.elements if e.ref == b.tag_ref), None)
        trav = _travel(el.direction, d.dn_direction) if el is not None else None
    trav = trav or "Nominal"
    low = "lower" in (b.side or "").lower() or "reverse" in (b.side or "").lower()
    left, right = (b.neighbour, d.station_name) if low else (d.station_name, b.neighbour)
    if trav == "Nominal":            # running left to right
        txt = (f"COMM. EXIT FOR {left}", f"COMM. ENTRY FOR {right}")
    else:
        txt = (f"COMM. ENTRY FOR {left}", f"COMM. EXIT FOR {right}")
    return _sig_side(trav), (txt[0].upper(), txt[1].upper())


def _border_box_top(p, b: DBorder, side: int) -> float:
    sg = next((g for g in p.sigs if g.side == side and abs(g.m - b.location_m) <= 3), None)
    return (sg.top() if sg is not None else TAG / 2 + 2.0) + 0.6


def _line_ends(s: Scene, d: DrawingData, order: list, w: float) -> None:
    """As on the manual layouts, the main lines run on past the station's last feature
    to the edge of the plan (in the colour of their end TIN), and the adjacent station
    on each side is named between them."""
    ax = d._ax
    x0, x1 = _x_range(w)
    e0, e1 = X0 + 2, w - 22.0
    mains = [p for p in order if p.t.line_type in ("DN MAIN", "UP MAIN")] or order[:1]
    for p in mains:
        lo_m, hi_m = min(p.t.start_m, p.t.end_m), max(p.t.start_m, p.t.end_m)
        for xa, xb, m in ((e0, p.x_from, lo_m), (p.x_to, e1, hi_m)):
            if xb - xa < 1:
                continue
            rgb = _tin_rgb(_tin_at(d, p.t.id, m))
            s.add(Rect(xa, p.y - BAND / 2, xb - xa, BAND, "TRACKS", stroke=INK, fill=rgb, width=0.2))
    sides: dict[bool, list] = {True: [], False: []}
    for nb in d.neighbours:
        name, side = nb[0], nb[1]
        dist = nb[2] if len(nb) > 2 else None
        kid = nb[3] if len(nb) > 3 else ""
        code = nb[4] if len(nb) > 4 else ""
        low = "lower" in (side or "").lower() or "reverse" in (side or "").lower()
        if name not in [n[0] for n in sides[low]]:
            sides[low].append((name, dist, kid, code))
    ys = sorted(p.y for p in mains)
    ymid = (ys[0] + ys[-1]) / 2 if len(ys) > 1 else ys[0] - 8
    for low, items in sides.items():
        # name, then "(KAVACH ID 00104: -10.45 KM)" -- the neighbour's ID and its distance from this
        # station's centre line, as the approved layouts write them
        step = 6.4
        for i, (name, dist, kid, code) in enumerate(items):
            xt = e0 + 1 if low else e1 - 1
            anchor = "start" if low else "end"
            y = ymid + 1.5 - i * step - (len(items) - 1) * step / 2 + (step / 2 if (dist is not None or kid) else 0)
            s.add(Text(xt, y, name.upper() + (f" ({code.upper()})" if code else ""), 2.4, "TEXT", anchor=anchor, bold=True))
            sub = []
            if kid:
                sub.append(f"ID {str(kid).zfill(5) if str(kid).isdigit() else kid}")
            if dist is not None:
                sub.append(f"{'-' if low else '+'}{dist / 1000:.2f} KM")
            if sub:
                s.add(Text(xt, y - 3.0, "(" + ": ".join(sub) + ")", 1.9, "TEXT", anchor=anchor))


def _annotation_marks(s: Scene, d: DrawingData, plans: dict) -> None:
    """On the line itself: a joint tick at each end of a track circuit, a bracket under a
    section note's stretch, and a small hatched block where a site feature stands."""
    ax = d._ax
    for a in d.annotations:
        p = plans.get(a.track_id)
        if p is None:
            continue
        y = p.y
        xa = ax(a.start_m)
        xb = ax(a.end_m) if a.end_m is not None else xa
        if a.kind == "Track circuit":
            for x in (xa, xb):
                s.add(Line(x, y - BAND / 2 - 1.4, x, y + BAND / 2 + 1.4, "ANNOTATIONS", width=0.5))
        elif a.kind == "Section note":
            for x in (xa, xb):
                s.add(Line(x, y + BAND / 2, x, y + BAND / 2 + 1.6, "ANNOTATIONS", width=0.25))
            s.add(Line(xa, y + BAND / 2 + 1.6, xb, y + BAND / 2 + 1.6, "ANNOTATIONS", width=0.25, dash=True))
        elif "hump" in a.label.lower():
            _sand_hump(s, p, xa, a.label)
        else:
            w = max(xb - xa, 4.0)
            x0 = (xa + xb) / 2 - w / 2
            s.add(Rect(x0, y + BAND / 2 + 0.4, w, 2.6, "ANNOTATIONS", stroke=INK, fill=(235, 220, 195), width=0.25),
                  Line(x0, y + BAND / 2 + 0.4, x0 + w, y + BAND / 2 + 3.0, "ANNOTATIONS", width=0.15),
                  Line(x0, y + BAND / 2 + 3.0, x0 + w, y + BAND / 2 + 0.4, "ANNOTATIONS", width=0.15))


def _sand_hump(s: Scene, p: "_LinePlan", x: float, label: str = "Sand hump") -> None:
    """A sand hump, as on the approved layouts: a half disc closing the end of the line, a bar across the line a little
    inside it with a foot, and its name beside the disc. It sits on whichever end of the line is nearer to x."""
    y = p.y
    left = abs(x - p.x_from) <= abs(x - p.x_to)
    xe = p.x_from if left else p.x_to
    out = -1 if left else 1                              # away from the line
    r = BAND * 1.25
    arc = [(xe + out * r * math.sin(k * math.pi / 12), y + r * math.cos(k * math.pi / 12)) for k in range(13)]
    xb = xe - out * 4.0                                  # the bar, 4 mm in from the end
    s.add(Poly(arc, "ANNOTATIONS", stroke=INK, fill=(255, 255, 255), width=0.35),
          Line(xe, y - r, xe, y + r, "ANNOTATIONS", width=0.5),
          Line(xb, y + BAND / 2 + 0.7, xb, y - BAND / 2 - 2.0, "ANNOTATIONS", width=0.6),
          Line(xb, y - BAND / 2 - 2.0, xb - out * 3.0, y - BAND / 2 - 2.0, "ANNOTATIONS", width=0.6),
          Text(xe + out * (r + 1.6), y - 0.7, (label or "Sand hump").upper(), 1.8, "ANNOTATIONS",
               anchor="end" if left else "start"))


def _sand_humps(s: Scene, d: DrawingData, plans: dict) -> None:
    """Sand Hump elements (Registers > Elements): drawn at the end of their line nearest the chainage entered."""
    for e in d.elements:
        p = plans.get(e.track_id)
        if e.element_type == "Sand Hump" and p is not None:
            _sand_hump(s, p, d._ax(e.location_m), "Sand hump")


def _band_poly(xa, ya, xb, yb, width) -> list:
    dx, dy = xb - xa, yb - ya
    ln = math.hypot(dx, dy) or 1
    nx, ny = -dy / ln * width / 2, dx / ln * width / 2
    return [(xa + nx, ya + ny), (xb + nx, yb + ny), (xb - nx, yb - ny), (xa - nx, ya - ny)]


def _turnout_path(to) -> list:
    """Centre line of a turnout as on the manual layouts: a short tab alongside each
    line (just clear of its band), and the diagonal between them."""
    xa, ya, xb, yb = to.xa, to.ya, to.xb, to.yb
    if to.tb is None:
        return [(xa, ya), (xa, ya), (xb, yb), (xb, yb)]
    dy = 1 if yb > ya else -1
    sx = 1 if xb >= xa else -1
    c = min(3.0, abs(xb - xa) / 4)
    off = BAND / 2 + BAND * 0.45
    a0, b0 = (xa, ya + dy * off), (xb, yb - dy * off)
    return [a0, (xa + sx * c, a0[1]), (xb - sx * c, b0[1]), b0]


def _split(to: _Turnout) -> float:
    """Where along the turnout its two TINs meet and its T tag stands: the point centre, half
    way between the A-end and the B-end (the T tag's own chainage is not used -- on the
    compressed axis it would not land at the centre)."""
    return 0.5


def _half_tins(d: DrawingData, to: _Turnout) -> tuple:
    """The TIN on each half of a turnout: ((no, row, source), (no, row, source)) for the A half and the B half.
    The designer's own entry (points: TIN on A / B half) wins; else a TIN row entered for the turnout piece (it ends
    at the turnout's T tag, on one of its two lines, and runs out on that half's side); else the TIN of the line at
    that end. `source` is "set", "row" or "line"."""
    if getattr(to, "halves", None) is not None:
        return to.halves
    e = to.e
    mid = (to.a_m + to.b_m) / 2
    t_at = to.tag.location_m if to.tag is not None else mid
    out = []
    for half, over, track, m in (("A", e.tin_a_no, to.ta, to.a_m), ("B", e.tin_b_no, to.tb, to.b_m)):
        line = _tin_near(d, track, m) if track is not None else None
        if over is not None:
            row = next((n for n in d.tins if n.tin_no == over and n.track_id in (to.ta, to.tb)), None) or \
                next((n for n in d.tins if n.tin_no == over), None)
            out.append((over, row, "set"))
            continue
        toward = 1 if m >= mid else -1            # which side of the centre this half lies on
        piece = None
        for n in d.tins:
            if n.track_id not in (to.ta, to.tb) or not _is_piece(d, n):
                continue
            lo, hi = min(n.start_m, n.end_m), max(n.start_m, n.end_m)
            if abs(lo - t_at) <= 2 and toward > 0 or abs(hi - t_at) <= 2 and toward < 0:
                piece = n
                break
        if piece is not None and (line is None or piece.tin_no != line.tin_no):
            out.append((piece.tin_no, piece, "row"))
        else:
            out.append((line.tin_no if line is not None else None, line, "line"))
    to.halves = (out[0], out[1])
    return to.halves


def _turnout(s: Scene, d: DrawingData, to: _Turnout, plans: dict) -> None:
    """The turnout as a band from its A-end to its B-end, each half in the colour of
    the TIN at that end, split at the turnout tag (QFTL obs. 2); cranked like the
    manual layouts, with a tab alongside each line."""
    (_, ra, _), (_, rb, _) = _half_tins(d, to)
    ca = _tin_rgb(ra)
    cb = _tin_rgb(rb) if to.tb is not None else (255, 255, 255)
    (p0, p1, p2, p3) = to.path
    f = _split(to)
    pm = (p1[0] + (p2[0] - p1[0]) * f, p1[1] + (p2[1] - p1[1]) * f)
    wd = BAND * 0.9
    segs = [(p0, p1, ca), (p1, pm, ca), (pm, p2, cb), (p2, p3, cb)]
    if getattr(to, "cont", 0):
        segs = []                                  # a siding that continues the line has no diagonal
    for a, b, rgb in segs:
        if math.hypot(b[0] - a[0], b[1] - a[1]) > 0.05:
            s.add(Poly(_band_poly(a[0], a[1], b[0], b[1], wd), "POINTS", stroke=None, fill=rgb))
    for a, b in (() if getattr(to, "cont", 0) else ((p0, p1), (p1, p2), (p2, p3))):
        if math.hypot(b[0] - a[0], b[1] - a[1]) > 0.05:
            s.add(Poly(_band_poly(a[0], a[1], b[0], b[1], wd), "POINTS", stroke=INK, fill=None, width=0.2))
    if to.tb is not None:
        # a square end on each tab, closing it against the line
        for q in (p0, p3):
            s.add(Line(q[0], q[1] - wd / 2, q[0], q[1] + wd / 2, "POINTS", width=0.2))
    elif getattr(to, "cont", 0):
        _siding_continuation(s, d, to, plans)
    else:
        _siding(s, d, to, wd)
    s.add(Poly(_circle(to.xa, to.ya, 0.6, 8), "POINTS", fill=INK, width=0.1))


def _siding_continuation(s: Scene, d: DrawingData, to: _Turnout, plans: dict) -> None:
    """A siding that leaves the KAVACH lines at these points (Aler P17 -> the tower wagon siding), drawn as on the
    approved layout: the line carries straight on, outlined in white, past its last tag to the shed (a long box
    standing on the line, named over it) and on to a buffer stop (a bar with "BS"); the siding's name over the
    line with a leader. Names come from the points' own Siding name / Shed fields."""
    p = plans[to.ta]
    sg = to.cont                                    # +1: continues to the right, -1: to the left
    x0 = p.x_to if sg > 0 else p.x_from
    y = p.y
    shed = (to.e.siding_shed or "").strip()
    name = (to.e.siding_name or "").strip()
    wd = BAND * 0.9
    room = getattr(to, "room", 60.0)
    shed_w = min(26.0, max(12.0, room - 22.0)) if shed else 0.0
    length = min(room, (12.0 + shed_w + 10.0))
    xe = x0 + sg * length
    xs = x0 + sg * 6.0                              # the shed starts a little after the line's end
    # the siding band, white (outside KAVACH), with the shed box over its middle
    s.add(Rect(min(x0, xe), y - wd / 2, abs(xe - x0), wd, "POINTS", stroke=INK, fill=(255, 255, 255), width=0.2))
    if shed:
        sx0, sx1 = sorted((xs, xs + sg * shed_w))
        s.add(Rect(sx0, y - wd / 2 - 0.4, sx1 - sx0, wd + 0.8, "POINTS", stroke=INK, fill=(255, 255, 255), width=0.3),
              Text((sx0 + sx1) / 2, y + wd / 2 + 1.4, shed.upper(), 1.5, "POINTS", anchor="middle"))
    # the buffer stop: a bar across the line end, and "BS"
    s.add(Line(xe, y - BAND * 1.1, xe, y + BAND * 1.1, "POINTS", width=0.7),
          Text(xe + sg * 1.6 + (0 if sg > 0 else 0), y - 0.7, "BS", 1.8, "POINTS", anchor="start" if sg > 0 else "end"))
    if name:
        lines = _wrap_text(name.upper(), 26)
        yt = y + wd / 2 + 7.5
        mid = (x0 + xe) / 2
        for i, ln in enumerate(lines):
            s.add(Text(xe + sg * 2.0, yt + (len(lines) - 1 - i) * 2.2, ln, 1.5, "POINTS",
                       anchor="start" if sg > 0 else "end"))
        s.add(Line(xe + sg * 0.2, y + wd / 2 + 4.2, xe + sg * 2.4, yt - 0.6, "POINTS", LEADER, 0.15))


def _wrap_text(text: str, width: int) -> list:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return lines or [text]


def _siding(s: Scene, d: DrawingData, to: _Turnout, wd: float) -> None:
    """A siding that leaves the KAVACH lines at these points (P17 on Aler): the line runs on past
    the end of the turnout, outlined in white as a line outside KAVACH, to a buffer stop, and
    is named. A name entered as a Feature annotation on the line near the points is used."""
    x0, x1, y = to.xb, to.xb + SIDING_LEN, to.yb
    s.add(Rect(x0, y - wd / 2, x1 - x0, wd, "POINTS", stroke=INK, fill=(255, 255, 255), width=0.2))
    # buffer stop: a bar across the line end, with a small block behind it
    s.add(Line(x1, y - BAND, x1, y + BAND, "POINTS", width=0.7),
          Rect(x1, y - 0.7, 1.2, 1.4, "POINTS", stroke=INK, fill=INK, width=0.1))
    name = next((a.label for a in d.annotations if a.kind == "Feature" and a.track_id == to.ta
                 and "siding" in a.label.lower() and abs(a.start_m - to.a_m) <= 300), "SIDING")
    up = to.stub > 0
    s.add(Text((x0 + x1) / 2, y + (wd / 2 + 1.0 if up else -(wd / 2 + 1.0) - 1.6), name.upper(), 1.7, "POINTS",
               anchor="middle", bold=True))


def _vertical_abs(s: Scene, x: float, y: float, side: int, text: str, rgb=INK, away: int = -1) -> None:
    """An ABS written vertically AT the end of a turnout or a fouling mark, as on the approved layouts: an arrow from
    the text to the end (the arrow stands in the end's tab, 1.3 mm in from the end) and the text beside the arrow.
    `away` = -1 puts the text left of the arrow, +1 right of it (the side the turnout does not lean to)."""
    yl = y + side * (BAND / 2 + 2.4)                              # the arrow's tip: the outer edge of the end's tab
    y0 = yl + side * 2.2                                          # its tail; the text starts just beyond
    ax_ = x - away * 1.3                                          # over the tab, towards the turnout
    xt = ax_ - 0.55 if away < 0 else ax_ + 0.55 + 1.5             # rotated text: its glyphs lie left of this x
    if side > 0:
        s.add(Text(xt, y0 + 0.4, text, 1.5, "POINTS", rgb, angle=90, anchor="start", bold=True))
    else:
        s.add(Text(xt, y0 - 0.4, text, 1.5, "POINTS", rgb, angle=90, anchor="end", bold=True))
    s.add(Line(ax_, y0, ax_, yl, "POINTS", width=0.2),
          Poly([(ax_, yl), (ax_ - 0.45, yl + side * 0.9), (ax_ + 0.45, yl + side * 0.9)], "POINTS", fill=INK, width=0.05))


def _end_names(to: _Turnout) -> tuple:
    """The name written beside the A-end and the B-end of a turnout (a crossover's other half has its own)."""
    if to.tb is None:
        return (to.e.ref + " (siding)", "")
    mate = getattr(to, "mate", None)
    return (to.e.ref, mate.ref if mate is not None else to.e.ref)


def _point_abs(s: Scene, to: _Turnout, marks: list = ()) -> None:
    """The points' name and the A-end / B-end ABS (metres, vertical) beside each end of a turnout, on the side
    the turnout does not lean to. A B-end that is not stated (worked out or estimated) is grey with a ~."""
    sa = getattr(to, "sa", 1)
    names = _end_names(to)

    def end(x, y, side, away, abs_text, rgb, text, track_id, m):
        _vertical_abs(s, x, y, side, abs_text, rgb, away)
        yb = y + side * (BAND / 2 + 1.0) - (LBL if side < 0 else 0)
        # where a fouling mark stands by this end, the name is written close to the end so that the mark's box clears it
        gap = 0.5 if any(t == track_id and abs(f - m) <= 6 for t, f in marks) else 1.9
        if away < 0:
            s.add(Text(x - gap, yb, text, LBL, "POINTS", anchor="end", bold=True))
        else:
            s.add(Text(x + gap, yb, text, LBL, "POINTS", anchor="start", bold=True))
    end(to.xa, to.ya, getattr(to, "side_a", sa), -1 if to.xb >= to.xa else 1, f"{to.a_m:.0f}", INK, names[0], to.ta, to.a_m)
    if to.tb is not None:
        end(to.xb, to.yb, getattr(to, "side_b", -sa), -1 if to.xa >= to.xb else 1,
            ("" if to.b_given else "~") + f"{to.b_m:.0f}", INK if to.b_given else FAINT, names[1], to.tb, to.b_m)


def _fouling_marks(s: Scene, d: DrawingData, plans: dict, turnouts: list | None = None) -> None:
    """Fouling marks (as entered in the elements register): a small box with F over M and its ABS written vertically
    next to it. As on the approved layout, a fouling mark of points stands beside the points' B-end arrow, on the side
    of the line the diagonal comes from, just outside the turnout (beyond the B-end, away from the A-end)."""
    ax = d._ax
    for e in d.elements:
        p = plans.get(e.track_id)
        if e.element_type != "Fouling Mark" or p is None:
            continue
        x, y = ax(e.location_m), p.y
        above, off = True, 0.0
        for to in turnouts or []:
            if to.tb is None:
                continue
            for mine, other, m, far in ((to.tb, to.ta, to.b_m, to.a_m), (to.ta, to.tb, to.a_m, to.b_m)):
                if mine == e.track_id and abs(m - e.location_m) <= 6 and plans.get(other) is not None:
                    above = plans[other].y > p.y
                    off = 6.5 if m >= far else -5.0
        x += off
        # ... clear of a signal or board standing there: it moves to the far side of that post
        side = 1 if above else -1
        for g in p.sigs:
            lo, hi = g.extent()
            if g.side == side and lo < x + 3.2 and x - 1.1 < hi:
                x = lo - 3.6 if g.travel > 0 else hi + 1.6
        yb = (y + BAND / 2 + 0.6) if above else (y - BAND / 2 - 0.6 - 4.6)
        s.add(Rect(x - 1.1, yb, 2.2, 4.6, "POINTS", stroke=INK, fill=(255, 255, 255), width=0.25),
              Text(x, yb + 2.8, "F", 1.5, "POINTS", anchor="middle", bold=True),
              Text(x, yb + 0.5, "M", 1.5, "POINTS", anchor="middle", bold=True),
              Text(x + 2.9, yb + 0.2, f"{e.location_m:.0f}", 1.5, "POINTS", angle=90, anchor="start", bold=True))


def _flip_close_turnouts(turnouts: list, close_m: float = 30.0) -> None:
    """Two turnouts whose centres are closer than 30 m: the second one's labels (T tag number and ABS, half TINs) go on
    the other side of its diagonal, so the two sets never sit on top of each other."""
    ts = sorted([t for t in turnouts if t.tb is not None], key=lambda t: (t.a_m + t.b_m) / 2)
    for i, t in enumerate(ts):
        t.flip = False
        near = [u for u in ts[:i] if abs((u.a_m + u.b_m) / 2 - (t.a_m + t.b_m) / 2) < close_m]
        if near:
            t.flip = not any(u.flip for u in near)


def _open_side(to: _Turnout) -> int:
    side = 1 if (to.xb - to.xa) * (to.yb - to.ya) < 0 else -1      # the open side of the slope
    return -side if getattr(to, "flip", False) else side


def _turnout_tin_labels(s: Scene, d: DrawingData, to: _Turnout) -> None:
    """The TIN number of a turnout half, written beside that half of the diagonal, only where it differs from the
    TIN of the line it joins (a half that carries the line's TIN is named by the line's own label). Where both halves
    carry the same TIN and it is not the line's, one label at the centre."""
    if to.tb is None or getattr(to, "cont", 0):
        return
    (na, _, sa), (nb, _, sb) = _half_tins(d, to)
    la, lb = _tin_near(d, to.ta, to.a_m), _tin_near(d, to.tb, to.b_m)
    sa = "line" if na is None or (la is not None and la.tin_no == na) else sa      # same as the line's TIN: no label
    sb = "line" if nb is None or (lb is not None and lb.tin_no == nb) else sb
    (p0, p1, p2, p3) = to.path
    ang = math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0]))
    if ang > 90:
        ang -= 180
    if ang < -90:
        ang += 180
    r = math.radians(ang)
    nx, ny = -math.sin(r), math.cos(r)
    side = _open_side(to)
    items = []
    if na is not None and na == nb and (sa != "line" or sb != "line"):
        items.append((0.5, na))
    else:
        if sa != "line" and na is not None:
            items.append((0.22, na))
        if sb != "line" and nb is not None:
            items.append((0.78, nb))
    for f, no in items:
        x, y = p1[0] + (p2[0] - p1[0]) * f, p1[1] + (p2[1] - p1[1]) * f
        txt = f"N-{no}"
        bw_, bh_ = text_len(txt, 2.1) + 1.6, 2.1 + 1.2
        sd_ = -side if f == 0.5 else side            # the centre label goes opposite the T tag's number and ABS
        cx, cy = x + sd_ * nx * (BAND * 0.45 + bh_ / 2 + 1.0), y + sd_ * ny * (BAND * 0.45 + bh_ / 2 + 1.0)
        tx, ty = math.cos(r), math.sin(r)
        box = [(cx + a * tx * bw_ / 2 + b * nx * bh_ / 2, cy + a * ty * bw_ / 2 + b * ny * bh_ / 2)
               for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        s.add(Poly(box, "LABELS", stroke=RED, fill=(255, 255, 255), width=0.2),
              Text(cx - nx * 2.1 * 0.36, cy - ny * 2.1 * 0.36, txt, 2.1, "LABELS", RED, angle=ang, anchor="middle", bold=True))


def _turnout_tag(s: Scene, to: _Turnout) -> None:
    if to.tag is None:
        if to.tb is not None:          # flag it on the drawing rather than leave it silently blank
            (p0, p1, p2, p3) = to.path
            xm, ym = (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2
            s.add(Rect(xm - TAG_W / 2, ym - TAG / 2, TAG_W, TAG, "TAGS", stroke=RED, fill=(255, 255, 255), width=0.3),
                  Text(xm, ym - 0.75, "?", 1.7, "TAGS", RED, anchor="middle", bold=True),
                  Text(xm + TAG_W / 2 + 1, ym - 0.6, f"no T tag on {to.e.ref}", 1.6, "TAGS", RED))
        return
    f = _split(to)
    (p0, p1, p2, p3) = to.path
    xm, ym = p1[0] + (p2[0] - p1[0]) * f, p1[1] + (p2[1] - p1[1]) * f
    t = to.tag
    s.add(Rect(xm - TAG_W / 2, ym - TAG / 2, TAG_W, TAG, "TAGS", fill=(255, 255, 255), width=0.3),
          Text(xm, ym - 0.75, "T", 1.7, "TAGS", anchor="middle", bold=True))
    # its number in a box and its ABS beside it, along the band, one above the other (as on the approved layouts:
    # the number in a blue box nearest the band, the ABS in plain text outside it), not as one run of text
    ang = math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0]))
    if ang > 90:
        ang -= 180
    if ang < -90:
        ang += 180
    r = math.radians(ang)
    tx, ty = math.cos(r), math.sin(r)             # along the band
    nx, ny = -math.sin(r), math.cos(r)            # up, perpendicular to it
    side = _open_side(to)                                       # the open side of the slope
    bw_, bh_ = text_len(t.ref, LBL) + 1.8, LBL + 1.3
    d1 = TAG_W / 2 + 0.6 + bh_ / 2
    c1 = (xm + side * nx * d1, ym + side * ny * d1)
    box = [(c1[0] + a * tx * bw_ / 2 + b * nx * bh_ / 2, c1[1] + a * ty * bw_ / 2 + b * ny * bh_ / 2)
           for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    s.add(Poly(box, "LABELS", stroke=BLUE, fill=(255, 255, 255), width=0.2),
          Text(c1[0] - nx * LBL * 0.36, c1[1] - ny * LBL * 0.36, t.ref, LBL, "LABELS", BLUE, angle=ang, anchor="middle"))
    d2 = d1 + bh_ / 2 + 0.9 + LBL / 2
    c2 = (xm + side * nx * d2, ym + side * ny * d2)
    s.add(Text(c2[0] - nx * LBL * 0.36, c2[1] - ny * LBL * 0.36, km(t.location_m), LBL, "LABELS", INK, angle=ang,
               anchor="middle"))


_LC_CLASS_SHORT = {"SPECIAL": "SPL"}


def _lc_caption(e: DElement) -> list[str]:
    cls = (e.lc_class or "").strip().upper()
    num = e.ref.upper().replace("LC-", "").replace("LC", "").strip(" -")
    title = (f"'{_LC_CLASS_SHORT.get(cls, cls)}' CLASS " if cls else "") + f"LC GATE NO. {num or e.ref}"
    return [title] + ([e.lc_manning] if e.lc_manning else [])


def _lc_crossed(e: DElement, order: list) -> list:
    """The lines an LC gate crosses: those running past its chainage (top first)."""
    crossed = [p for p in order if min(p.t.start_m, p.t.end_m) - 1 <= e.location_m <= max(p.t.start_m, p.t.end_m) + 1]
    return crossed or [p for p in order if p.t.id == e.track_id] or order[:1]


def _lc_gates(s: Scene, d: DrawingData, order: list, plan_top: float) -> None:
    """LC gate as on the manual layouts: the road crossing the lines as two dashed
    edges with a centre line, a gate boom (blue, white gate panel) beyond the outer
    lines on each side, and the gate's ABS written along the road."""
    ax = d._ax
    road = (0, 0, 120)
    for e in [e for e in d.elements if e.element_type == "LC Gate"]:
        x = ax(e.location_m)
        crossed = _lc_crossed(e, order)
        y_hi = max(p.y for p in crossed) + BAND / 2 + 4.5
        y_lo = min(p.y for p in crossed) - BAND / 2 - 4.5
        for dx in (-2.0, 2.0):
            s.add(Line(x + dx, y_lo - 1.5, x + dx, y_hi + 1.5, "LC", rgb=INK, width=0.25, dash=True))
        s.add(Line(x, y_lo - 1.5, x, y_hi + 1.5, "LC", rgb=INK, width=0.2))
        for yb, sg in ((y_hi + 1.5, 1), (y_lo - 1.5, -1)):
            s.add(Poly([(x - 7.5, yb), (x - 2.0, yb + 1.3), (x - 2.0, yb - 1.3)], "LC", stroke=INK,
                       fill=(50, 50, 235), width=0.15),
                  Rect(x - 2.0, yb - 1.3, 4.0, 2.6, "LC", stroke=INK, fill=(255, 255, 255), width=0.15),
                  Poly([(x + 2.0, yb + 1.3), (x + 2.0, yb - 1.3), (x + 7.5, yb)], "LC", stroke=INK,
                       fill=(50, 50, 235), width=0.15),
                  Line(x + 7.5, yb, x + 7.5, yb + sg * 1.8, "LC", width=0.2))
        # ABS along the road, between the top two lines it crosses
        if len(crossed) > 1:
            ys = sorted((p.y for p in crossed), reverse=True)
            ym = (ys[0] + ys[1]) / 2
        else:
            ym = crossed[0].y - 8
        s.add(Text(x + 4.6, ym, km(e.location_m), 1.9, "LC", road, angle=90, anchor="middle"))


TOWER_H = 17.0
TOWER_RGB = (120, 0, 140)


def _towers(s: Scene, d: DrawingData, y: float, x0: float, x1: float) -> None:
    """Each tower as a lattice mast with its ref, km and (for an adjacent station's
    tower) the station; captions that would touch are spread apart."""
    if not d.towers:
        return
    ax = d._ax
    tws = sorted(d.towers, key=lambda t: t.location_m)
    caps = []
    for t in tws:
        lines = [t.ref, f"km {km(t.location_m)}"] + ([t.owner] if t.owner else [])
        caps.append((t, lines, max(text_len(x, 1.7, True) for x in lines) + 1.5))
    xs = [ax(t.location_m) for t in tws]
    widths = [c[2] for c in caps]
    pitch = max(widths) + 2 if widths else 10
    cx = spread([x + 4 + pitch / 2 for x in xs], pitch, x0, x1 + pitch)
    s.add(Text(x0 - 3, y + 3.5, "TOWERS", 2.2, "TOWERS", TOWER_RGB, anchor="end", bold=True))
    for (t, lines, w), x, c in zip(caps, xs, cx):
        # mast: two legs, cross-bracing, antenna
        s.add(Line(x - 1.6, y, x, y + 8, "TOWERS", TOWER_RGB, 0.35),
              Line(x + 1.6, y, x, y + 8, "TOWERS", TOWER_RGB, 0.35),
              Line(x - 1.07, y + 2.7, x + 1.07, y + 2.7, "TOWERS", TOWER_RGB, 0.2),
              Line(x - 1.07, y + 2.7, x + 0.53, y + 5.3, "TOWERS", TOWER_RGB, 0.2),
              Line(x + 1.07, y + 2.7, x - 0.53, y + 5.3, "TOWERS", TOWER_RGB, 0.2),
              Line(x, y + 8, x, y + 9.5, "TOWERS", TOWER_RGB, 0.3),
              Poly(_circle(x, y + 9.8, 0.5, 8), "TOWERS", stroke=TOWER_RGB, fill=TOWER_RGB, width=0.1),
              Line(x, y - 0.5, x, y - 2.5, "TOWERS", TOWER_RGB, 0.15, dash=True))
        left = c - w / 2
        if left - x > 3:
            s.add(Line(x + 1.2, y + 6, left - 0.4, y + 6, "TOWERS", LEADER, 0.12))
        for i, ln in enumerate(lines):
            s.add(Text(left, y + 7.6 - i * 2.6, ln, 1.7, "TOWERS", TOWER_RGB if i == 0 else INK, bold=i == 0))


def _leaders(s: Scene, p: _LinePlan, side: int) -> None:
    """Leaders first (all lanes), so every label block is drawn over them."""
    for lb in p.lanes[side].labs:
        if getattr(lb, "arrow", 0):
            continue
        if abs(lb.px - lb.x) > 0.3 or lb.row > 0 or lb.off - lb.anchor_off > 1.2:
            a = p.y + side * lb.anchor_off
            bend = p.y + side * (lb.off - 0.6)
            s.add(Line(lb.x, a, lb.x, bend, "LEADERS", LEADER, 0.12),
                  Line(lb.x, bend, lb.px, p.y + side * lb.off, "LEADERS", LEADER, 0.12))


def _labels(s: Scene, p: _LinePlan, side: int) -> None:
    ln = p.lanes[side]
    for lb in ln.labs:
        arrow = getattr(lb, "arrow", 0)
        cx = lb.px
        if arrow:
            tw = lb.w - 7.0
            cx = lb.px - arrow * 3.5
            ya = p.y + side * (lb.off + 1.3)
            xa = cx + arrow * (tw / 2 + 0.3)
            xb = xa + arrow * 6
            s.add(Line(xa, ya, xb, ya, "TRACKS", width=0.3),
                  Poly([(xb, ya), (xb - arrow * 1.6, ya + 0.6), (xb - arrow * 1.6, ya - 0.6)], "TRACKS",
                       fill=INK, width=0.05))
        comm = getattr(lb, "comm", None)
        if comm:               # "COMM. EXIT FOR A <-+-> COMM. ENTRY FOR B"
            yy = p.y + side * (lb.off + 1.2)
            s.add(Line(cx - 6, yy, cx + 6, yy, "BORDER", width=0.25),
                  Poly([(cx - 6.5, yy), (cx - 4.9, yy + 0.6), (cx - 4.9, yy - 0.6)], "BORDER", fill=INK, width=0.05),
                  Poly([(cx + 6.5, yy), (cx + 4.9, yy + 0.6), (cx + 4.9, yy - 0.6)], "BORDER", fill=INK, width=0.05),
                  Line(cx, yy, cx, p.y + side * lb.off, "BORDER", width=0.25),
                  Text(cx - 7.2, yy - 0.6, comm[0], 1.7, "BORDER", anchor="end"),
                  Text(cx + 7.2, yy - 0.6, comm[1], 1.7, "BORDER", anchor="start"))
            continue
        # a white backing behind the block, so leaders of outer labels pass behind it
        if not arrow:
            yb0 = p.y + side * lb.off
            yb1 = p.y + side * (lb.off + lb.h)
            s.add(Rect(lb.px - lb.w / 2, min(yb0, yb1), lb.w, abs(yb1 - yb0), "LABELS", stroke=None,
                       fill=(255, 255, 255)))
        # lines stacked outward from the line: the first one nearest
        o = lb.off
        for text, size, rgb, bold, boxed in lb.lines:
            hgt = size + (1.7 if boxed else 1.0)
            y_base = p.y + side * (o + (0.85 if boxed else 0.5)) if side > 0 else p.y - (o + hgt - (0.85 if boxed else 0.5))
            if boxed:
                bw = text_len(text, size, bold) + 1.6
                yb = (p.y + side * o) if side > 0 else (p.y - o - hgt + 0.3)
                s.add(Rect(cx - bw / 2, yb, bw, hgt - 0.3, "LABELS", stroke=rgb, fill=(255, 255, 255), width=0.2))
            s.add(Text(cx, y_base, text, size, "LABELS", rgb, anchor="middle", bold=bold))
            o += hgt


def _dim(s: Scene, xa: float, xb: float, y: float, side: int, off: float, metres: float) -> None:
    yy = y + side * off
    s.add(Line(xa, y + side * (BAND / 2 + 0.5), xa, yy + side * 0.8, "DIMENSIONS", INK, 0.12),
          Line(xb, y + side * (BAND / 2 + 0.5), xb, yy + side * 0.8, "DIMENSIONS", INK, 0.12),
          Line(xa, yy, xb, yy, "DIMENSIONS", INK, 0.15),
          Poly([(xa, yy), (xa + 1.2, yy + 0.4), (xa + 1.2, yy - 0.4)], "DIMENSIONS", fill=INK, width=0.05),
          Poly([(xb, yy), (xb - 1.2, yy + 0.4), (xb - 1.2, yy - 0.4)], "DIMENSIONS", fill=INK, width=0.05),
          Text((xa + xb) / 2, yy + 0.5, f"{metres:.0f}m", 1.6, "DIMENSIONS", anchor="middle"))


def _lens(s: Scene, cx: float, cy: float, r: float, colour: str = "Y") -> None:
    """One lens of a signal head, as drawn on the approved layouts: an open circle whose pattern says the
    colour -- red two vertical bars, yellow a diagonal, green a horizontal bar (no colours, no letters)."""
    k = r * 0.72
    s.add(Poly(_circle(cx, cy, r, 16), "SIGNALS", fill=(255, 255, 255), width=0.22))
    if colour == "R":
        h = r * 0.9
        s.add(Line(cx - r * 0.32, cy - h, cx - r * 0.32, cy + h, "SIGNALS", width=0.2),
              Line(cx + r * 0.32, cy - h, cx + r * 0.32, cy + h, "SIGNALS", width=0.2))
    elif colour == "G":
        s.add(Line(cx - r, cy, cx + r, cy, "SIGNALS", width=0.22))
    elif colour == "Y":
        s.add(Line(cx - k, cy - k, cx + k, cy + k, "SIGNALS", width=0.22))


def _signal(s: Scene, sg: _Sig, y: float) -> None:
    sd, tv, x = sg.side, sg.travel, sg.x
    arm = ARM + sg.tier * TIER
    ya = y + sd * arm
    # post from the line, arrow at the foot
    s.add(Line(x, y + sd * (BAND / 2 + 0.2), x, ya + sd * 1.0, "SIGNALS", width=0.3),
          Poly([(x, y + sd * (BAND / 2 + 0.1)), (x - 0.5, y + sd * (BAND / 2 + 1.3)),
                (x + 0.5, y + sd * (BAND / 2 + 1.3))], "SIGNALS", fill=INK, width=0.05))
    name_y = ya + sd * (LAMP + 0.9) - (0 if sd > 0 else LBL)
    if sg.kind == "board":
        # as on the approved layouts: the post runs a little past the connector, which meets the board.
        # SB: a plain box in the running direction. BSLB: a box crossed by an X with a small circle at its
        # far end and a divider near the post, standing BEHIND the post (against the running direction of
        # the home signal it serves)
        bslb = sg.board == "BSLB"
        bw, bh = (9.4, 4.4) if not bslb else (10.0, 4.6)
        cx = x + (-tv if bslb else tv) * (bw / 2 + 1.6)
        near = cx + (tv if bslb else -tv) * bw / 2                 # the box edge nearest the post
        far = cx - (tv if bslb else -tv) * bw / 2
        s.add(Line(x, ya, x, ya + sd * 2.4, "BOARDS", width=0.3),
              Line(x, ya, near, ya, "BOARDS", width=0.3),
              Rect(cx - bw / 2, ya - bh / 2, bw, bh, "BOARDS", fill=(255, 255, 255), width=0.3))
        if bslb:
            s.add(Line(cx - bw / 2, ya - bh / 2, cx + bw / 2, ya + bh / 2, "BOARDS", width=0.2),
                  Line(cx - bw / 2, ya + bh / 2, cx + bw / 2, ya - bh / 2, "BOARDS", width=0.2),
                  Line(near - (tv * 1.9), ya - bh / 2, near - (tv * 1.9), ya + bh / 2, "BOARDS", width=0.25),
                  Poly(_circle(far + tv * 1.3, ya, 0.7, 10), "BOARDS", fill=(255, 255, 255), width=0.2))
            s.add(Text(cx, ya + sd * (bh / 2 + 0.8) - (0 if sd > 0 else LBL), "BSLB", LBL, "SIGNALS", anchor="middle", bold=True))
        else:
            s.add(Text(cx, ya - 0.85, sg.board, 2.3, "BOARDS", anchor="middle"))
        return
    if sg.kind == "shunt":
        _shunt(s, x, y, ya, sd, tv, sg.names[0] if sg.names else "")
        return
    # main signal, as on the approved layouts: from the post along the line in the running direction -- the calling-on
    # C marker and its small aspect lens(es), then any shunt signal on the post, then the main lenses (R, Y, G ...),
    # then the route indicator; each group named over itself
    cur = x + tv * 0.8
    s.add(Line(x, ya, cur, ya, "SIGNALS", width=0.3))
    for name in sg.calling:
        c0 = cur
        cx = cur + tv * 0.85
        s.add(Poly(_circle(cx, ya, 0.75, 12), "SIGNALS", fill=(255, 255, 255), width=0.2),
              Text(cx, ya - 0.34, "C", 0.85, "SIGNALS", anchor="middle", bold=True))     # the C marker
        cur += tv * 1.7
        for colour in (sg.calling_lens or ["Y"]):
            s.add(Line(cur - tv * 0.05, ya, cur + tv * 0.25, ya, "SIGNALS", width=0.3))
            _lens(s, cur + tv * 0.85, ya, 0.75, colour)                               # the calling-on aspect
            cur += tv * 1.7
        ny = name_y + sd * (LBL + 0.6) if sg.stacked_names() else name_y
        s.add(Text((c0 + cur) / 2, ny, name, LBL, "SIGNALS", anchor="middle", bold=True))
        if sg.stacked_names():
            s.add(Line((c0 + cur) / 2, ya + sd * 0.8, (c0 + cur) / 2, ny - (0 if sd > 0 else -LBL) - sd * 0.2,
                       "SIGNALS", LEADER, 0.12))
        s.add(Line(cur - tv * 0.1, ya, cur + tv * 0.2, ya, "SIGNALS", width=0.3))
    for sh in sg.shunts:                                                               # a shunt signal on this post
        w = SHUNT_R + 0.8
        _shunt(s, x, y, ya, sd, tv, sh, x0=cur, connector=False)
        cur += tv * w
    start = cur
    if sg.names:
        for colour in lens_sequence(sg.aspects or ["?"]):      # one lens symbol per lens of the head
            _lens(s, cur + tv * LAMP, ya, LAMP, colour)
            cur += tv * 2 * LAMP
        if sg.route and sg.ri_type in ("M", "S"):
            _route_box(s, cur, ya, sd, tv, sg.ri_type, sg.ri_char)
            cur += tv * 3.6
        elif sg.route:
            s.add(Line(cur, ya, cur + tv * 0.5, ya, "SIGNALS", width=0.3))
            for up in (sg.ri_arms or (1, -1)):
                s.add(Line(cur + tv * 0.5, ya, cur + tv * 1.6, ya + up * 1.1, "SIGNALS", width=0.45))
            cur += tv * 1.6
        if sg.tc_mark:                       # the track circuit boundary: a short arm and a slanted tick
            s.add(Line(cur, ya, cur + tv * 0.6, ya, "SIGNALS", width=0.3),
                  Line(cur + tv * 0.6, ya, cur + tv * 2.0, ya + sd * 2.4, "SIGNALS", width=0.45))
            cur += tv * 1.8
        label = " / ".join(sg.names) + ("*" if sg.default else "")
        s.add(Text((start + cur) / 2, name_y, label, LBL, "SIGNALS", anchor="middle", bold=True))


def _route_box(s: Scene, cur: float, ya: float, sd: int, tv: int, ri: str, char: str) -> None:
    """Multi-lamp route indicator: a square dot-matrix (lamps) with the character it shows; stencil type: a double-line
    box with the letter. Both stand on the head's end, joined by a short arm."""
    s.add(Line(cur, ya, cur + tv * 0.5, ya, "SIGNALS", width=0.3))
    a, b = sorted((cur + tv * 0.5, cur + tv * 3.4))
    for off, w in ((0.0, 0.3), (0.35, 0.15)) if ri == "S" else ((0.0, 0.3),):
        s.add(Poly([(a + off, ya - 1.45 + off), (b - off, ya - 1.45 + off), (b - off, ya + 1.45 - off), (a + off, ya + 1.45 - off)],
                   "SIGNALS", fill=(255, 255, 255), width=w))
    mx = (a + b) / 2
    if ri == "M":                                   # Type I: 35 lamps, 7 rows x 5 columns; the lit ones form the character
        for ix in range(5):
            for iy in range(7):
                s.add(Poly(_circle(a + 0.35 + ix * 0.55, ya - 1.2 + iy * 0.4, 0.1, 6), "SIGNALS", fill=(0, 0, 0), width=0.04))
        s.add(Text(mx, ya - 0.5, char or "?", 1.3, "SIGNALS", RED, anchor="middle", bold=True))
        return
    s.add(Text(mx, ya - 0.5, char or "?", 1.3, "SIGNALS", anchor="middle", bold=True))


def _shunt(s: Scene, x: float, y: float, ya: float, sd: int, tv: int, name: str, x0: float | None = None,
           connector: bool = True) -> None:
    """A position-light shunt signal as on the approved layouts: a quarter disc whose square corner is on the post
    side and the line side, with three small open lamp circles; its name over it. `x0` places it after a calling-on
    group on a main signal's post."""
    R_ = SHUNT_R
    x0 = (x + tv * 0.6) if x0 is None else x0
    y_ref = ya - sd * 1.3                                          # the edge nearest the line
    arc = [(R_ * math.cos(k * math.pi / 24), R_ * math.sin(k * math.pi / 24)) for k in range(13)]
    pts = [(0.0, 0.0)] + arc
    s.add(Poly([(x0 + tv * u, y_ref + sd * v) for u, v in pts], "SIGNALS", fill=(255, 255, 255), width=0.25))
    for u, v in ((0.19, 0.24), (0.16, 0.80), (0.71, 0.59)):
        s.add(Poly(_circle(x0 + tv * u * R_, y_ref + sd * v * R_, 0.42, 8), "SIGNALS", fill=(255, 255, 255), width=0.18))
    if connector:
        s.add(Line(x, y_ref + sd * 0.35 * R_, x0, y_ref + sd * 0.35 * R_, "SIGNALS", width=0.3))
    yn = y_ref + sd * (R_ + 0.8) - (0 if sd > 0 else LBL)
    s.add(Text(x0 + tv * R_ * 0.45, yn, name, LBL, "SIGNALS", anchor="middle", bold=True))


def _tag_symbol(s: Scene, t: DTag, x: float, y: float, group: list, dn_direction: str = "Nominal") -> None:
    """A tag ON its line (QFTL obs. 5): legend shape with the tag-type letter inside."""
    others = [g for g in group if g is not t]
    colocated = bool(others) and all(abs(g.location_m - t.location_m) < 0.5 for g in others)
    shape = t.legend_shape or ("Rectangle" if colocated or t.tag_type == "T" else "Triangle")
    fill = (255, 230, 120) if t.is_border else (255, 255, 255)
    base = y - TAG / 2
    if shape == "Triangle":
        trav = _travel(t.direction, dn_direction)
        # a pair at one place points each way it is read; exit tags, some metres apart, show their own direction
        ahead = (others[0].location_m > t.location_m) if others and t.tag_type != "X" else (trav != "Reverse")
        tip = x + TAG / 2 if ahead else x - TAG / 2
        back = x - TAG / 2 if ahead else x + TAG / 2
        s.add(Poly([(back, base), (back, base + TAG), (tip, base + TAG / 2)], "TAGS", fill=fill, width=0.3))
        tx = x - (0.35 if ahead else -0.35)
    else:
        s.add(Rect(x - TAG_W / 2, base, TAG_W, TAG, "TAGS", fill=fill, width=0.3))
        tx = x
    s.add(Text(tx, y - 0.65, t.tag_type, 1.5, "TAGS", anchor="middle", bold=True))


def _tag(s: Scene, t: DTag, x: float, y: float, group: list, refs: str) -> None:
    """One tag with its number and location stacked beside it (used on its own)."""
    _tag_symbol(s, t, x, y, group)
    where = ([f"ABS-1 {km(t.location_m)}", f"ABS-2 {km(t.abs2_m)}"] if t.tag_type == "A" and t.abs2_m is not None
             else [km(t.location_m)])
    s.add(Text(x, y - 5, refs, LBL, "TAGS", BLUE, anchor="middle"))
    for i, w in enumerate(where):
        s.add(Text(x, y - 8 - i * 3, w, LBL, "TAGS", anchor="middle"))


# ---------------------------------------------------------------------------
# Blocks along the bottom
# ---------------------------------------------------------------------------
def _wrap(text: str, width: float, size: float) -> list[str]:
    """Split at ", " to fit a cell; very long single items are cut."""
    parts = [p.strip() for p in str(text).split(",")]
    lines, cur = [], ""
    for p in parts:
        cand = f"{cur}, {p}" if cur else p
        if text_len(cand, size) <= width or not cur:
            cur = cand
        else:
            lines.append(cur + ",")
            cur = p
    lines.append(cur)
    return [x if "," in x.rstrip(",") else _fit(x, width + 2, size) for x in lines]


def _grid(s: Scene, x: float, y_top: float, widths: list, rows: list, size: float = 1.7,
          header_rows: int = 1, layer: str = "BLOCKS", min_h: float = 4.0) -> float:
    """A table whose cells wrap; returns the y of its bottom edge."""
    total = sum(widths)
    y = y_top
    for i, row in enumerate(rows):
        cells = [_wrap(c, cw - 1.6, size) for cw, c in zip(widths, row)]
        hgt = max(min_h, max(len(c) for c in cells) * (size + 1.1) + 1.2)
        s.add(Line(x, y, x + total, y, layer, width=0.2))
        cx = x
        for cw, lines in zip(widths, cells):
            for j, ln in enumerate(lines):
                s.add(Text(cx + 0.8, y - 1.0 - (j + 1) * (size + 1.1) + 0.9, ln, size, layer, bold=i < header_rows))
            cx += cw
        top = y
        y -= hgt
        cx = x
        for cw in [0] + widths:
            cx += cw
            s.add(Line(cx, top, cx, y, layer, width=0.2))
    s.add(Line(x, y, x + total, y, layer, width=0.2))
    return y


def _table(s: Scene, x: float, y_top: float, widths: list, rows: list, size: float = 1.9,
           row_h: float = 4.2, header: bool = True, layer: str = "BLOCKS") -> float:
    w = sum(widths)
    y = y_top
    for i, row in enumerate(rows):
        s.add(Line(x, y, x + w, y, layer, width=0.2))
        cx = x
        for cw, cell in zip(widths, row):
            s.add(Text(cx + 1, y - row_h + 1.2, _fit(str(cell), cw - 1.5, size), size, layer,
                       bold=header and i == 0))
            cx += cw
        y -= row_h
    s.add(Line(x, y, x + w, y, layer, width=0.2))
    cx = x
    for cw in [0] + widths:
        cx += cw
        s.add(Line(cx, y_top, cx, y, layer, width=0.2))
    return y


def _heading(s: Scene, x: float, y: float, text: str) -> None:
    s.add(Text(x, y + 1.2, text, 2.4, "BLOCKS", bold=True))


LEGEND_W, LEGEND2_W, REV_W, TITLE_W = 58.0, 70.0, 120.0, 78.0
TS_W = 112.0                 # station title & signatures block (bottom left, as on the manual layouts)


def _allot_widths(d: DrawingData) -> list:
    n = max(1, len(d.allotment))
    return [16.0, 15.0] + [36.0] * n


def _blocks_width(d: DrawingData) -> float:
    return TS_W + 5 + REV_W + 5 + LEGEND_W + LEGEND2_W + sum(_allot_widths(d)) + 6 + TITLE_W + 8


def _blocks(s: Scene, d: DrawingData, w: float = W) -> None:
    top = BLOCKS_TOP
    s.add(Line(MARGIN, top + 6, w - MARGIN, top + 6, "FRAME", width=0.4))

    _title_and_signatures(s, d, MARGIN + 3, top)
    _revisions(s, d, MARGIN + 3 + TS_W + 5, top)

    # Legend (H2.25): tags
    x = MARGIN + 3 + TS_W + 5 + REV_W + 5
    _heading(s, x, top, "LEGEND")
    types = [("N", "Normal tag"), ("S", "Signal foot tag"), ("T", "TIN discrimination / turnout tag"),
             ("G", "Gate tag"), ("X", "Exit tag"), ("L", "Adjacent line tag"), ("A", "Adjustment / junction tag"),
             ("D", "Dead stop tag")]
    y = top - 5
    for code, text in types:
        if code == "T":
            s.add(Rect(x, y - 0.6, 4.2, 3.0, "BLOCKS", fill=(255, 255, 255), width=0.2))
        else:
            s.add(Poly([(x, y - 0.6), (x, y + 2.4), (x + 3.0, y + 0.9)], "BLOCKS", fill=(255, 255, 255), width=0.2))
        s.add(Text(x + (2.1 if code == "T" else 1.1), y + 0.3, code, 1.3, "BLOCKS", anchor="middle", bold=True),
              Text(x + 5.6, y + 0.3, text, 1.8, "BLOCKS"))
        y -= 3.9
    s.add(Rect(x, y - 0.6, 4.2, 3.0, "BLOCKS", fill=(255, 255, 255), width=0.2),
          Text(x + 5.6, y + 0.3, "Main & duplicate co-located", 1.8, "BLOCKS"))
    y -= 3.9
    s.add(Rect(x, y - 0.6, 4.2, 3.0, "BLOCKS", fill=(255, 230, 120), width=0.2),
          Text(x + 5.6, y + 0.3, "Border tag", 1.8, "BLOCKS"))
    y -= 3.9
    bw = text_len("R-775", 1.6) + 1.6
    s.add(Rect(x, y - 0.5, bw, 2.8, "BLOCKS", stroke=BLUE, fill=(255, 255, 255), width=0.2),
          Text(x + bw / 2, y + 0.2, "R-775", 1.6, "BLOCKS", BLUE, anchor="middle"),
          Text(x + bw + 2, y + 0.2, "tag no. / ABS (km) under it", 1.7, "BLOCKS"))
    y -= 3.9
    other = "Reverse" if d.dn_direction == "Nominal" else "Nominal"
    s.add(Text(x, y, f"SIP Down = {d.dn_direction}, SIP Up = {other}", 1.7, "BLOCKS"),
          Text(x, y - 3.1, "Signals: Nominal above the line, Reverse below", 1.7, "BLOCKS"),
          Text(x, y - 6.2, "Line colours = TIN colours; | = TIN boundary", 1.7, "BLOCKS"))

    # Legend: signals, turnouts, boards, LC gates
    x2 = x + LEGEND_W
    y = top - 3.2
    s.add(Text(x2, y, "Signals (head points in the running direction)", 1.7, "BLOCKS", bold=True))
    y -= 4.6
    for lens, text in ((["R", "Y", "G"], "Home / main starter: R, Y, G"),
                       (["Y", "G", "Y"], "Distant: Y, G and a 2nd Y (no red)"),
                       (["R", "Y", "G", "Y"], "Home + distant: R, Y, G, 2nd Y"),
                       (["R", "Y"], "Loop-line starter: R, Y;  advanced starter: R, G")):
        s.add(Line(x2, y - 1.4, x2, y + 1.4, "BLOCKS", width=0.3), Line(x2, y, x2 + 0.8, y, "BLOCKS", width=0.3))
        for i, colour in enumerate(lens):
            _lens(s, x2 + 0.8 + LAMP + i * 2 * LAMP, y, LAMP, colour)
        s.add(Text(x2 + 12, y - 0.6, text, 1.6, "BLOCKS"))
        y -= 4.2
    s.add(Text(x2, y - 0.4, "Lens: R = two vertical bars, Y = diagonal, G = horizontal bar", 1.5, "BLOCKS"))
    y -= 4.0
    s.add(Line(x2, y - 1.4, x2, y + 1.4, "BLOCKS", width=0.3), Line(x2, y, x2 + 0.8, y, "BLOCKS", width=0.3))
    s.add(Poly(_circle(x2 + 1.65, y, 0.75, 12), "BLOCKS", fill=(255, 255, 255), width=0.2),
          Text(x2 + 1.65, y - 0.34, "C", 0.85, "BLOCKS", anchor="middle", bold=True))
    _lens(s, x2 + 2.5 + LAMP, y, LAMP, "R")
    s.add(Line(x2 + 2.5 + 2 * LAMP, y, x2 + 3.0 + 2 * LAMP, y, "BLOCKS", width=0.3),
          Line(x2 + 3.0 + 2 * LAMP, y, x2 + 4.1 + 2 * LAMP, y + 1.1, "BLOCKS", width=0.4),
          Line(x2 + 3.0 + 2 * LAMP, y, x2 + 4.1 + 2 * LAMP, y - 1.1, "BLOCKS", width=0.4),
          Text(x2 + 12, y + 0.2, "Small lens C: calling-on (before the main head)", 1.6, "BLOCKS"),
          Text(x2 + 12, y - 2.0, "> junction route indicator · dotted box multi-lamp · double box stencil", 1.3, "BLOCKS"))
    y -= 5.4
    r = 2.4
    s.add(Poly([(x2 + 0.4, y - r / 2)] + [(x2 + 0.4 + r * math.cos(a), y - r / 2 + r * math.sin(a))
                                          for a in [i * math.pi / 16 for i in range(9)]], "BLOCKS",
               fill=(255, 255, 255), width=0.2),
          Text(x2 + 12, y - 0.6, "Shunt signal (position light)", 1.6, "BLOCKS"))
    y -= 4.2
    s.add(Text(x2, y - 0.6, "*  aspects by signal type (not stated in the inputs)", 1.6, "BLOCKS"))
    y -= 4.2
    s.add(Rect(x2, y - 1.6, 7, 2.8, "BLOCKS", fill=(255, 255, 255), width=0.25),
          Line(x2, y - 1.6, x2 + 7, y + 1.2, "BLOCKS", width=0.2), Line(x2, y + 1.2, x2 + 7, y - 1.6, "BLOCKS", width=0.2),
          Text(x2 + 12, y - 0.6, "BSLB board;  SB stop board", 1.6, "BLOCKS"))
    y -= 4.2
    s.add(Poly(_band_poly(x2, y - 1.2, x2 + 4, y - 1.2, 1.6), "BLOCKS", stroke=None, fill=(245, 195, 0)),
          Poly(_band_poly(x2 + 1.5, y - 1.2, x2 + 4.5, y + 1.6, 1.4), "BLOCKS", stroke=INK, fill=(110, 190, 245),
               width=0.15),
          Text(x2 + 12, y - 0.6, "Turnout: TIN colour at each end; A-end / B-end ABS", 1.6, "BLOCKS"))
    y -= 4.2
    s.add(Poly([(x2 + 4, y), (x2 + 0.5, y + 1.2), (x2 + 0.5, y - 0.2)], "BLOCKS", fill=(40, 40, 220), width=0.15),
          Poly([(x2 + 4, y), (x2 + 7.5, y + 1.2), (x2 + 7.5, y - 0.2)], "BLOCKS", fill=(40, 40, 220), width=0.15),
          Text(x2 + 12, y - 0.6, "LC gate (class, gate no., location)", 1.6, "BLOCKS"))
    y -= 4.2
    s.add(Line(x2 + 1.5, y - 1.4, x2 + 2.6, y + 1.6, "BLOCKS", TOWER_RGB, 0.3),
          Line(x2 + 3.7, y - 1.4, x2 + 2.6, y + 1.6, "BLOCKS", TOWER_RGB, 0.3),
          Text(x2 + 12, y - 0.6, "Stationary KAVACH tower", 1.6, "BLOCKS"))
    y -= 4.2
    s.add(Line(x2, y + 0.5, x2 + 8, y + 0.5, "BLOCKS", width=0.15),
          Text(x2 + 4, y + 1.0, "200m", 1.4, "BLOCKS", anchor="middle"),
          Text(x2 + 12, y - 0.6, "Reference distance (signal / G / L / D tag)", 1.6, "BLOCKS"))

    # Allotment (H2.23), as on the approved layouts: allotted and spare per section
    x = x2 + LEGEND2_W
    widths = _allot_widths(d)
    _heading(s, x, top, "RFID TAG / TIN ALLOTMENT")
    cols = d.allotment or [DAllotRow("No allotment chart loaded", "", None, None, "", None, None)]
    rows = [["", ""] + [c.label for c in cols],
            ["STATION ID", ""] + [c.station_id or "-" for c in cols],
            ["RFID", "RANGE"] + [c.tag_range or "-" for c in cols],
            ["", "ALLOTTED"] + [c.tags_allotted or "-" for c in cols],
            ["", "SPARE"] + [c.tags_spare or "-" for c in cols],
            ["TIN", "RANGE"] + [c.tin_range or "-" for c in cols],
            ["", "ALLOTTED"] + [c.tins_allotted or "-" for c in cols],
            ["", "SPARE"] + [c.tins_spare or "-" for c in cols],
            ["BORDER", "TAGS"] + [c.border_tags or "-" for c in cols]]
    yb = _grid(s, x, top - 2, widths, rows, size=1.6, header_rows=1, min_h=3.8)
    s.add(Text(x + sum(widths) / 2, yb - 3.4, f"TOTAL NO. OF TAGS - {len(d.tags):03d}   ·   TINs: "
               f"{len({n.tin_no for n in d.tins})}", 1.9, "BLOCKS", BLUE, anchor="middle", bold=True))
    if d.allotment_ref:
        s.add(Text(x, yb - 7, _fit(f"As per {d.allotment_ref}", sum(widths), 1.5), 1.5, "BLOCKS", FAINT))

    # S&T title block, at the right-hand edge
    x = w - MARGIN - 2 - 76
    s.add(Rect(x, MARGIN + 2, 76, top - MARGIN - 0.5, "BLOCKS", width=0.4))
    lines = [("SIGNAL & TELECOMMUNICATIONS", 2.4, True), ("KAVACH", 2.2, False),
             (d.station_name.upper(), 3.8, True), ("KAVACH RFID TAG / TIN LAYOUT", 2.2, False),
             ("", 1.0, False),
             (f"REF. SIG. PLAN NO.  {d.sip_drawing_number or '-'}", 2.0, False),
             (f"KAVACH station ID  {_station_id(d)}", 2.0, False),
             (f"Version (X.Y.Z)  {d.layout_version}", 2.0, False),
             (f"Zone  {d.zone or '-'}", 2.0, False),
             ("", 1.0, False),
             ("DRG. No.", 1.8, False), (drawing_number(d), 2.0, True),
             ("", 1.0, False),
             ("NOT DRAWN TO SCALE" if not d.drawn_to_scale else "Drawn to scale", 2.2, True),
             ("Ref: RDSO/SPN/196/2020 Annexure-H (Amdt-5)", 1.6, False),
             (f"Generated {d.generated_at[:16].replace('T', ' ')} by {d.generated_by}", 1.6, False),
             (f"SHEET 01 OF 01  ·  {_sheet_name(w, s.height)}", 1.8, False)]
    y = top - 2.5
    for text, size, bold in lines:
        y -= size
        if text:
            s.add(Text(x + 38, y, _fit(text, 72, size), size, "BLOCKS", bold=bold, anchor="middle"))
        y -= 2.0


def _title_and_signatures(s: Scene, d: DrawingData, x: float, top: float) -> None:
    """Bottom-left block of the manual layouts: station, layout title, SIP and drawing
    number, and who prepared / checked / validated / approved it (H2.24)."""
    W_ = TS_W
    yt = top - 2
    rows_h = [14.0, 5.5, 5.5, 5.0, 6.0, 6.0]
    ys = [yt]
    for hgt in rows_h:
        ys.append(ys[-1] - hgt)
    s.add(Rect(x, ys[-1], W_, yt - ys[-1], "BLOCKS", width=0.35))
    for yy in ys[1:-1]:
        s.add(Line(x, yy, x + W_, yy, "BLOCKS", width=0.2))
    xm = x + W_ * 0.56
    s.add(Line(xm, ys[0], xm, ys[3], "BLOCKS", width=0.2))
    s.add(Text(x + W_ * 0.28, ys[0] - 6.0, d.station_name.upper(), 3.4, "BLOCKS", RED, anchor="middle", bold=True),
          Text(x + W_ * 0.28, ys[0] - 10.5, _fit(d.zone or "", W_ * 0.54, 1.8), 1.8, "BLOCKS", anchor="middle"),
          Text(xm + 2, ys[0] - 5.0, f"REF. SIP :  {d.sip_drawing_number or '-'}", 2.0, "BLOCKS"),
          Text(xm + 2, ys[0] - 10.0, f"VERSION :  {d.layout_version}", 2.0, "BLOCKS"),
          Text(x + W_ * 0.28, ys[1] - 3.9, "RFID TAG / TIN LAYOUT", 2.0, "BLOCKS", anchor="middle"),
          Text(xm + 2, ys[1] - 3.9, "DRG NO:", 1.9, "BLOCKS"),
          Text(x + W_ * 0.28, ys[2] - 3.9, "NOT DRAWN TO SCALE" if not d.drawn_to_scale else "DRAWN TO SCALE", 2.0,
               "BLOCKS", anchor="middle"),
          Text(xm + (W_ - (xm - x)) / 2, ys[2] - 3.9, _fit(drawing_number(d), W_ - (xm - x) - 2, 1.9), 1.9,
               "BLOCKS", RED, anchor="middle"))
    # prepared / checked / validated / approved
    lab_w = 12.0
    cw = (W_ - lab_w) / 4
    s.add(Line(x + lab_w, ys[3], x + lab_w, ys[6], "BLOCKS", width=0.2))
    for i in range(1, 4):
        s.add(Line(x + lab_w + i * cw, ys[3], x + lab_w + i * cw, ys[6], "BLOCKS", width=0.2))
    s.add(Text(x + lab_w / 2, ys[4] - 4.0, "DATE", 1.7, "BLOCKS", anchor="middle"),
          Text(x + lab_w / 2, ys[5] - 4.0, "NAME", 1.7, "BLOCKS", anchor="middle"))
    for i, role in enumerate(("Prepared", "Checked", "Validated", "Approved")):
        cx = x + lab_w + i * cw + cw / 2
        name, date = d.signatures.get(role, ("", ""))
        s.add(Text(cx, ys[3] - 3.5, f"{role.upper()} BY", 1.7, "BLOCKS", anchor="middle"),
              Text(cx, ys[4] - 4.0, date or "", 1.7, "BLOCKS", anchor="middle"),
              Text(cx, ys[5] - 4.0, _fit(name or "", cw - 1.5, 1.7), 1.7, "BLOCKS", anchor="middle"))


def _revisions(s: Scene, d: DrawingData, x: float, top: float) -> None:
    """Revision history as on the manual layouts: REV. NO / REVISION HISTORY / DATE."""
    rows = [["REV. NO", "REVISION HISTORY", "DATE"]] + [[r, desc, dt or "-"] for r, dt, desc in d.revisions[-6:]]
    if len(rows) == 1:
        rows.append(["-", "No revisions recorded", "-"])
    if d.deviations:                                     # a check that was waived is stated on the sheet itself
        shown = d.deviations[:6]
        rows += [["DEV.", _fit(f"{check}: {reason}", REV_W - 38.0, 1.7), "ACCEPTED" if by else "PENDING"]
                 for check, reason, by in shown]
        if len(d.deviations) > len(shown):
            rows.append(["DEV.", f"{len(d.deviations) - len(shown)} more: see the verification report", ""])
    _grid(s, x, top - 2, [14.0, REV_W - 36.0, 22.0], rows, size=1.7, header_rows=1, min_h=4.4)


def _sheet_name(w: float, h: float = 0) -> str:
    for name, sw, sh in SHEETS:
        if abs(sw - w) < 1 and (not h or abs(sh - h) < 1):
            return name
    return f"{w:.0f} x {h:.0f} mm" if h else f"{w:.0f} mm long"
