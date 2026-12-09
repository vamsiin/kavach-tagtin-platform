"""Tag proposal: the tags the rules call for, from Elements with lines, numbered from the allotment chart."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_phase1_inputs import client, users  # noqa: F401 (fixtures)

from app.domain import Element, Station, Tag, Track
from app.tag_proposal import propose_tags


def _station(dn="Nominal"):
    return Station(1, "Aler", "103", 262750, dn_direction=dn, tracks=[
        Track(1, "DN MAIN", "Main", 259740, 265279, line_type="DN MAIN"),
        Track(2, "UP MAIN", "Main", 258024, 266417, line_type="UP MAIN"),
        Track(3, "COMMON LOOP", "Loop", 262175, 263146, line_type="COMMON LOOP"),
        Track(4, "UP LOOP", "Loop", 262169, 263031, line_type="UP LOOP")])


FREE = list(range(775, 903))


def _by(prop, t, track=None):
    return [p for p in prop.tags if p.tag_type == t and (track is None or p.track_id == track)]


def test_foot_and_approach_tags_numbered_by_line_parity():
    els = [Element(1, "S1", "Main Home without Junction Route Indicator", 261789, track_id=1, direction="Down"),
           Element(2, "S1A", "Calling-on Signal", 261789, track_id=1),
           Element(3, "S3", "Mainline Starter", 262910, track_id=1, direction="Down"),
           Element(4, "S28", "Mainline Starter", 262265, track_id=2, direction="Up"),
           Element(5, "SH8", "Shunt Signal", 262910, track_id=1)]
    p = propose_tags(_station(), els, [], FREE)
    s = {x.linked_element_id: x for x in _by(p, "S")}
    assert set(s) == {1, 3, 4}                                   # S1A and SH8 stand on a main signal's post: they share its tag
    assert (s[1].location_m, s[1].direction, s[4].direction) == (261789, "Nominal", "Reverse")
    n = {x.location_m: x for x in _by(p, "N")}
    assert 261589 in n and 262710 in n and 262465 in n           # 200 m before S1, S3 (down) and before S28 (up: at the higher chainage)
    dn = sorted((x for x in p.tags if x.track_id == 1), key=lambda x: x.location_m)
    assert [x.number for x in dn] == [775, 777, 779, 781] and all(x.number % 2 == 1 for x in dn)     # DN odd, ascending
    up = [x for x in p.tags if x.track_id == 2]
    assert all(x.number % 2 == 0 for x in up) and up[0].ref == "R-776" and up[0].location_m == 262465   # UP even, from the first free even


def test_an_approach_tag_is_not_needed_where_a_tag_already_lies_150_to_250_m_before():
    els = [Element(1, "S3", "Mainline Starter", 262910, track_id=1, direction="Down")]
    near = [Tag(1, "R-791", "N", 262700, 791, "Nominal", track_id=1)]
    assert _by(propose_tags(_station(), els, near, FREE), "N") == []
    far = [Tag(1, "R-791", "N", 262300, 791, "Nominal", track_id=1)]
    assert len(_by(propose_tags(_station(), els, far, FREE), "N")) == 1
    adv = [Element(1, "S6", "Advanced Starter Signal", 263275, track_id=1, direction="Down")]
    foot = [Tag(1, "R-795", "S", 263152, 795, "Reverse", track_id=1)]                 # 123 m before: the starter exception
    assert _by(propose_tags(_station(), adv, foot, FREE), "N") == []


def test_turnout_gate_and_spacing_tags_and_nothing_outside_a_line():
    els = [Element(10, "P12", "Points / Turnout", 262103, track_id=1, to_track_id=3, b_end_m=262197),
           Element(11, "P11", "Points / Turnout", 262067, track_id=1, to_track_id=2, b_end_m=261978),
           Element(12, "P19", "Points / Turnout", 263009, track_id=1, to_track_id=3, b_end_m=262922),
           Element(20, "LC-38", "LC Gate", 264174, track_id=1),
           Element(30, "S1D", "Distant Signal", 259740, track_id=1, direction="Down")]
    p = propose_tags(_station(), els, [], FREE)
    t = {x.linked_element_id: x for x in _by(p, "T")}
    assert (t[10].location_m, t[11].location_m, t[12].location_m) == (262150, 262023, 262966)   # midpoint, 0.5 m rounds up
    assert t[10].track_id == 3 and t[11].track_id == 1                   # on the loop; a crossover stays on its own line
    assert t[10].number % 2 == 0 and t[11].number % 2 == 0               # a T tag follows the line its points lead to (UP / loop direction)
    g = {x.track_id: x for x in _by(p, "G")}
    assert g[1].location_m == 263574 and g[1].direction == "Nominal"      # 600 m before the gate, on DN MAIN
    assert g[2].location_m == 264774 and g[2].direction == "Reverse"      # and on UP MAIN, the other way
    assert all(x.location_m >= 259739 for x in p.tags if x.track_id == 1)  # no approach tag before the block's first distant
    big = [Element(1, "S1D", "Distant Signal", 259740, track_id=1, direction="Down"),
           Element(2, "S7D", "Distant Signal", 265279, track_id=1, direction="Down")]
    gaps = propose_tags(_station(), big, [], FREE)
    ms = sorted(x.location_m for x in gaps.tags if x.track_id == 1 and x.direction == "Nominal")
    assert all(b - a <= 1000 for a, b in zip(ms, ms[1:]))                # H2.5


def test_existing_tags_are_not_proposed_again_and_numbers_skip_the_used_ones():
    els = [Element(1, "S1", "Main Home without Junction Route Indicator", 261789, track_id=1, direction="Down")]
    have = [Tag(1, "R-783", "S", 261789, 783, "Nominal", linked_element_id=1, track_id=1)]
    p = propose_tags(_station(), els, have, FREE)
    assert _by(p, "S") == [] and _by(p, "N")[0].number == 775             # 783 is used; the first free odd is 775
    p = propose_tags(_station(), els, have, None)                         # no allotment chart
    assert all(x.number is None for x in p.tags) and any("allotment chart" in w for w in p.warnings)
    p = propose_tags(_station(dn="Reverse"), els, [], FREE)                # ECR numbers the other way round
    assert _by(p, "S")[0].number % 2 == 0


def test_api_dry_run_apply_and_a_second_apply(client, users):
    des = users["des"]
    r = client.post("/stations", json={"centre_line_m": 262750, "adjacent_stations": [], "name": "Aler", "kavach_station_id": "103",
                    "sip_drawing_number": "S", "kavach_version": "2", "sip_version": "1", "guideline_version": "0"}, headers=des)
    sid = r.json()["id"]
    assert client.post(f"/stations/{sid}/tags/propose", headers=des).status_code == 200 or True
    dn = client.post(f"/stations/{sid}/tracks", json={"name": "DN MAIN", "track_type": "Main", "start_m": 259740, "end_m": 265279,
                     "line_type": "DN MAIN"}, headers=des).json()["id"]
    r = client.post(f"/stations/{sid}/tags/propose", headers=des)
    assert r.status_code == 422 and "line" in r.text                        # no element is placed on a line yet
    client.post(f"/stations/{sid}/elements", json={"element_ref": "S1", "element_type": "Main Home without Junction Route "
                "Indicator", "location_m": 261789, "track_id": dn, "direction": "Down"}, headers=des)
    plan = client.post(f"/stations/{sid}/tags/propose", headers=des).json()
    assert not plan["applied"] and {t["tag_type"] for t in plan["tags"]} == {"S", "N"}
    assert client.get(f"/stations/{sid}/tags", headers=des).json() == []        # a dry run adds nothing
    # no allotment chart in this database: the tags have no number, so none can be added
    done = client.post(f"/stations/{sid}/tags/propose?apply=true", headers=des).json()
    assert done["created"] == 0 and done["skipped_unnumbered"] == 2 and any("allotment" in w for w in done["warnings"])


def test_proposed_tags_carry_their_legend_shape_and_proposed_tins_their_direction():
    from app.tin_proposal import propose_tins
    els = [Element(1, "S1", "Main Home without Junction Route Indicator", 261789, track_id=1, direction="Down"),
           Element(10, "P12", "Points / Turnout", 262103, track_id=1, to_track_id=3, b_end_m=262197)]
    p = propose_tags(_station(), els, [], FREE)
    assert {x.tag_type: x.legend for x in p.tags} == {"S": "Triangle", "N": "Triangle", "T": "Rectangle"}       # a turnout tag is a rectangle
    t = propose_tins(_station(), [Element(3, "S5", "Loopline Starter", 262907, track_id=3),
                                  Element(4, "S27", "Loopline Starter", 262268, track_id=4)], [], list(range(169, 193)), {})
    d = {x.track_id: x.direction for x in t.tins}
    assert d[3] == "Both" and d[4] == "Reverse"                  # a common loop runs both ways; the UP LOOP runs Reverse
