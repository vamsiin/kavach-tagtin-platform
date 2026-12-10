"""The points the team raised on the Aler layout: which way shunts and stop boards face, the tags at a siding and at the end
of the pointwork, and one TIN across a loop's short end and the line it joins."""
from types import SimpleNamespace as NS

from app.domain import points_zone_end
from app.station_inference import infer


def _el(ref, kind, m, track, to=None, b=None):
    return NS(element_ref=ref, element_type=kind, location_m=m, track_id=track, to_track_id=to, b_end_m=b)


def test_the_pointwork_ends_just_past_the_outermost_points_where_there_is_no_bslb():
    station = NS(centre_line_m=262750)
    up = NS(id=2)
    els = [_el("S29", "Main Home with Junction Route Indicator", 263325, 2),
           _el("P20", "Points / Turnout", 263044, 1, 2, 263140), _el("P18", "Points / Turnout", 263086, 2, 4, 262993)]
    assert points_zone_end(station, up, els, "Reverse") == 263145
    assert points_zone_end(station, up, els + [_el("BSLB", "BSLB Board", 263200, 2)], "Reverse") is None


def test_a_shunt_faces_the_movement_over_its_points():
    def item(ref, kind, m, b=None):
        return NS(ref=ref, element_type=kind, location_m=m, b_end_m=b, line=None)

    items = [item("P11", "Points / Turnout", 262069, 261979), item("P12", "Points / Turnout", 262103, 262197),
             item("SH10", "Shunt Signal", 261950), item("SH23", "Shunt Signal", 262221),
             item("SB-MAIN", "Stop Board/Buffer Stop", 262977)]
    places = infer(items, [], 262750, True).places
    assert places["SH10"].direction == "Down"        # the points lie at higher chainage: it faces trains running there
    assert places["SH23"].direction == "Up"          # ... at lower chainage
    assert places["SB-MAIN"].direction == "Down"     # a stop board on the UP line faces against its running
