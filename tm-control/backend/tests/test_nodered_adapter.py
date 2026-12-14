"""The Node-RED adapter's client for /tm-internal/: the token header, the URL and body of each call, and how each
HTTP status becomes an error code."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tm_control.adapters import httpjson, nodered
from tm_control.adapters.nodered import CopyTaken, NodeRed, NodeRedError

TOKEN = "placeholder-token"
SURVEY = "3f9a1c2e-si"
DEPLOYMENT = "1700000000000-0badf00d-d"
BASE = "http://127.0.0.1:1880/tm-internal"


@pytest.fixture
def wire(monkeypatch):
    """Record every request and answer the canned (status, body) set in wire.answer."""
    calls = []
    state = SimpleNamespace(answer=(200, b"{}"), calls=calls, timeouts=[])

    def get(url, headers=None, timeout=None):
        calls.append(("GET", url, dict(headers or {}), None, None))
        state.timeouts.append(timeout)
        return state.answer

    def post(url, body, content_type, headers=None, timeout=None):
        calls.append(("POST", url, dict(headers or {}), body, content_type))
        state.timeouts.append(timeout)
        return state.answer

    monkeypatch.setattr(httpjson, "get", get)
    monkeypatch.setattr(httpjson, "post", post)
    return state


def answer(value):
    return 200, json.dumps(value).encode()


def test_deployments_sends_the_token_and_parses_the_rows(wire):
    rows = [{"id": DEPLOYMENT, "heading_deg": 45}]
    wire.answer = answer({"deployments": rows})
    assert NodeRed(TOKEN).deployments(SURVEY) == rows
    assert wire.calls == [("GET", f"{BASE}/deployments?survey_id={SURVEY}", {"X-TM-Internal-Token": TOKEN}, None, None)]


def test_usage_and_events_and_report_read_their_bodies(wire):
    client = NodeRed(TOKEN)
    wire.answer = answer({"surveys": [{"survey_id": SURVEY}]})
    assert client.usage() == [{"survey_id": SURVEY}]
    wire.answer = answer({"survey_id": SURVEY, "event_count": 3})
    assert client.events(SURVEY) == {"survey_id": SURVEY, "event_count": 3}
    wire.answer = answer({"schema_version": 7})
    assert client.report() == {"schema_version": 7}
    assert [call[1] for call in wire.calls] == [
        f"{BASE}/surveys/usage", f"{BASE}/surveys/{SURVEY}/events", f"{BASE}/status"]


def test_the_event_span_asks_for_the_whole_table(wire):
    span = {"event_count": 4, "first_event": 1761800000.5, "last_event": 1762500000.25}
    wire.answer = answer(span)
    assert NodeRed(TOKEN).event_span() == span
    assert [call[:2] for call in wire.calls] == [("GET", f"{BASE}/events/span")]


def test_an_event_span_that_isnt_an_object_is_unexpected(wire):
    wire.answer = answer([{"event_count": 4}])
    with pytest.raises(NodeRedError) as raised:
        NodeRed(TOKEN).event_span()
    assert raised.value.code == "unexpected"


def test_a_body_of_the_wrong_shape_is_unexpected(wire):
    wire.answer = answer(["not", "an", "object"])
    with pytest.raises(NodeRedError) as raised:
        NodeRed(TOKEN).usage()
    assert raised.value.code == "unexpected"
    wire.answer = answer({"deployments": "nope"})
    with pytest.raises(NodeRedError) as raised:
        NodeRed(TOKEN).deployments(SURVEY)
    assert raised.value.code == "unexpected"


def test_a_body_that_is_not_json_is_unexpected(wire):
    wire.answer = (200, b"<html>")
    with pytest.raises(NodeRedError) as raised:
        NodeRed(TOKEN).report()
    assert (raised.value.code, raised.value.status) == ("unexpected", 200)


@pytest.mark.parametrize(
    ("status", "code"),
    [(None, "unreachable"), (401, "refused"), (400, "bad_request"), (500, "database_error"), (418, "unexpected")],
)
def test_each_status_maps_to_an_error_code(wire, status, code):
    wire.answer = (status, b'{"error": "x"}')
    with pytest.raises(NodeRedError) as raised:
        NodeRed(TOKEN).deployments(SURVEY)
    assert raised.value.code == code
    assert raised.value.status == status
    assert str(raised.value) == code  # never the body, which could carry what was sent


def test_the_adapter_has_no_set_precision():
    assert not hasattr(NodeRed, "set_precision")


def test_correct_location_posts_json(wire):
    wire.answer = (204, b"")
    assert NodeRed(TOKEN).correct_location(SURVEY, 45.52252, -122.6912) is None
    method, url, headers, body, content_type = wire.calls[0]
    assert (method, url, content_type) == ("POST", f"{BASE}/surveys/{SURVEY}/location", "application/json")
    assert headers == {"X-TM-Internal-Token": TOKEN}
    assert json.loads(body) == {"lat": 45.52252, "lon": -122.6912}


def test_set_timezone_posts_the_body(wire):
    wire.answer = (204, b"")
    assert NodeRed(TOKEN).set_timezone(SURVEY, "Asia/Tokyo") is None
    method, url, headers, body, content_type = wire.calls[0]
    assert (method, url, content_type) == ("POST", f"{BASE}/surveys/{SURVEY}/timezone", "application/json")
    assert headers == {"X-TM-Internal-Token": TOKEN}
    assert json.loads(body) == {"timezone": "Asia/Tokyo"}
    assert NodeRed(TOKEN).set_timezone(SURVEY, None) is None  # clearing is sent as null, the key never left out
    assert json.loads(wire.calls[1][3]) == {"timezone": None}


def test_set_timezone_refused_names_no_zone(wire):
    wire.answer = (400, b'{"error": "bad_request", "detail": "timezone"}')
    with pytest.raises(NodeRedError) as raised:
        NodeRed(TOKEN).set_timezone(SURVEY, "Asia/Tokyo")
    assert raised.value.code == "bad_request" and "Tokyo" not in str(raised.value)


def test_correct_heading_posts_json(wire):
    wire.answer = (204, b"")
    assert NodeRed(TOKEN).correct_heading(DEPLOYMENT, 45) is None
    method, url, _, body, content_type = wire.calls[0]
    assert (method, url, content_type) == ("POST", f"{BASE}/deployments/{DEPLOYMENT}/heading", "application/json")
    assert json.loads(body) == {"heading_deg": 45}
    assert NodeRed(TOKEN).correct_heading(DEPLOYMENT, None) is None  # a blank heading is sent as null
    assert json.loads(wire.calls[1][3]) == {"heading_deg": None}


def test_correct_mounting_posts_the_six_keys(wire):
    wire.answer = (204, b"")
    values = {"heading_deg": 40, "pitch_deg": 15.0, "height_m": 3.66, "view_distance_m": None, "mount": "pole",
              "road_angle_deg": 20.0, "measured": "pitch"}
    assert NodeRed(TOKEN).correct_mounting(DEPLOYMENT, values) is None
    method, url, headers, body, content_type = wire.calls[0]
    assert (method, url, content_type) == ("POST", f"{BASE}/deployments/{DEPLOYMENT}/mounting", "application/json")
    assert headers == {"X-TM-Internal-Token": TOKEN}
    assert json.loads(body) == {  # exactly the six: `measured` stays in the control app
        "heading_deg": 40, "pitch_deg": 15.0, "height_m": 3.66, "view_distance_m": None, "mount": "pole",
        "road_angle_deg": 20.0,
    }
    with pytest.raises(KeyError):  # a key left out is never sent as a clear
        NodeRed(TOKEN).correct_mounting(DEPLOYMENT, {"heading_deg": 40})
    five = {key: values[key] for key in nodered.MOUNTING_KEYS[:5]}
    with pytest.raises(KeyError):  # the angle too: the five alone are not a correction
        NodeRed(TOKEN).correct_mounting(DEPLOYMENT, five)
    assert len(wire.calls) == 1


def test_the_correction_carries_the_five_facts_and_the_angle():
    from tm_control.modules.location.mounting import FIELDS

    # the adapter doesn't import the modules; this keeps the lists one
    assert nodered.MOUNTING_KEYS == (*FIELDS, "road_angle_deg")


def test_a_refused_mounting_raises_without_the_body(wire):
    wire.answer = (400, b'{"error": "bad_request", "detail": "height_m"}')
    values = {"heading_deg": None, "pitch_deg": None, "height_m": 3.66, "view_distance_m": None, "mount": None,
              "road_angle_deg": None}
    with pytest.raises(NodeRedError) as raised:
        NodeRed(TOKEN).correct_mounting(DEPLOYMENT, values)
    assert (raised.value.code, raised.value.status) == ("bad_request", 400)
    assert "height_m" not in str(raised.value) and "3.66" not in repr(raised.value)


def test_recorded_reads_which_open_deployments_have_traffic(wire):
    wire.answer = answer({"deployments": {DEPLOYMENT: True, "1700000000001-0badf00d-d": False,
                                          "1700000000002-0badf00d-d": None}})
    assert NodeRed(TOKEN).recorded(SURVEY) == {
        DEPLOYMENT: True, "1700000000001-0badf00d-d": False, "1700000000002-0badf00d-d": None,
    }
    assert wire.calls == [("GET", f"{BASE}/surveys/{SURVEY}/recorded", {"X-TM-Internal-Token": TOKEN}, None, None)]
    wire.answer = answer({"deployments": {}})
    assert NodeRed(TOKEN).recorded(SURVEY) == {}


@pytest.mark.parametrize("body", [
    {}, {"deployments": []}, {"deployments": None}, {"deployments": {DEPLOYMENT: "yes"}},
    {"deployments": {DEPLOYMENT: 1}}, {"deployments": {DEPLOYMENT: {}}}, [],
])
def test_recorded_refuses_an_answer_that_is_not_ids_to_true_false_or_null(wire, body):
    wire.answer = answer(body)
    with pytest.raises(NodeRedError) as raised:
        NodeRed(TOKEN).recorded(SURVEY)
    assert raised.value.code == "unexpected"


def test_counted_reads_which_cameras_have_counted(wire):
    wire.answer = answer({"cameras": {"camera_1_a1b2c3": True, "picam_h265": False}})
    assert NodeRed(TOKEN).counted(SURVEY) == {"camera_1_a1b2c3": True, "picam_h265": False}
    assert wire.calls == [("GET", f"{BASE}/surveys/{SURVEY}/counted", {"X-TM-Internal-Token": TOKEN}, None, None)]
    wire.answer = answer({"cameras": {}})
    assert NodeRed(TOKEN).counted(SURVEY) == {}


@pytest.mark.parametrize("body", [{}, {"cameras": []}, {"cameras": {"a": None}}, {"cameras": {"a": 1}}, []])
def test_counted_refuses_an_answer_that_is_not_keys_to_true_or_false(wire, body):
    wire.answer = answer(body)
    with pytest.raises(NodeRedError) as raised:
        NodeRed(TOKEN).counted(SURVEY)
    assert raised.value.code == "unexpected"


def test_counted_from_flows_without_the_route_is_unexpected(wire):
    """Flows from before the route (mid-update, or not redeployed) answer 404: that is no answer, never "nothing
    counted"."""
    wire.answer = (404, b"")
    with pytest.raises(NodeRedError) as raised:
        NodeRed(TOKEN).counted(SURVEY)
    assert (raised.value.code, raised.value.status) == ("unexpected", 404)


def test_a_failed_post_raises(wire):
    wire.answer = (400, b'{"error": "bad_request", "detail": "lat"}')
    with pytest.raises(NodeRedError) as raised:
        NodeRed(TOKEN).correct_location(SURVEY, 45.0, -122.0)
    assert raised.value.code == "bad_request"
    assert "45" not in str(raised.value)


def test_keep_copy_posts_the_ticket_and_the_request(wire):
    wire.answer = (204, b"")
    ticket = "0123456789abcdef0123456789abcdef"
    request = {
        "location": "approximate", "rounded_rows": True,
        "places": [{"survey_id": SURVEY, "lat": 45.5225, "lon": -122.6925, "radius_m": 340}],
    }
    assert NodeRed(TOKEN).keep_copy(ticket, request).pictures is False  # flows from before the pictures answer 204
    method, url, headers, body, content_type = wire.calls[0]
    assert (method, url, content_type) == ("POST", f"{BASE}/database/copy", "application/json")
    assert headers == {"X-TM-Internal-Token": TOKEN}
    assert json.loads(body) == {"ticket": ticket, **request}


@pytest.mark.parametrize("answer, expected", [
    ((200, b'{"pictures": true}'), True),
    ((200, b'{"pictures": false}'), False),
    ((200, b'{"pictures": 1}'), False),
    ((200, b'{"pictures": "true"}'), False),
    ((200, b'{}'), False),
    ((200, b'[true]'), False),
    ((200, b'true'), False),
    ((204, b""), False),
])
def test_keep_copy_says_whether_the_pictures_were_taken(wire, answer, expected):
    wire.answer = answer
    ticket = "0123456789abcdef0123456789abcdef"
    request = {"location": "none", "rounded_rows": False, "places": [], "pictures": "f" * 32}
    assert NodeRed(TOKEN).keep_copy(ticket, request).pictures is expected
    assert json.loads(wire.calls[0][3]) == {"ticket": ticket, **request}


@pytest.mark.parametrize("answer, expected", [
    ((204, b""), CopyTaken(False, False)),
    ((200, b'{"pictures": true}'), CopyTaken(True, False)),
    ((200, b'{"map": true}'), CopyTaken(False, True)),
    ((200, b'{"pictures": true, "map": true}'), CopyTaken(True, True)),
    ((200, b'{"map": "yes"}'), CopyTaken(False, False)),
    ((200, b'[]'), CopyTaken(False, False)),
], ids=["none", "pictures", "map", "both", "map-not-true", "a-list"])
def test_keep_copy_reads_which_parts_were_taken(wire, answer, expected):
    wire.answer = answer
    request = {"location": "none", "rounded_rows": False, "places": []}
    assert NodeRed(TOKEN).keep_copy("0123456789abcdef0123456789abcdef", request) == expected


def test_a_refused_copy_raises_without_the_body(wire):
    wire.answer = (400, b'{"error": "bad_request", "detail": "places"}')
    request = {"location": "exact", "rounded_rows": True,
               "places": [{"survey_id": SURVEY, "lat": 45.52252, "lon": -122.6912}]}
    with pytest.raises(NodeRedError) as raised:
        NodeRed(TOKEN).keep_copy("0123456789abcdef0123456789abcdef", request)
    assert raised.value.code == "bad_request"
    for text in (repr(raised.value), str(raised.value)):
        assert "45.52252" not in text and "0123456789abcdef" not in text


def test_after_config_write_does_nothing(wire):
    assert NodeRed(TOKEN).after_config_write() is None
    assert wire.calls == []


def test_status_and_config_path_keep_working(wire):
    wire.answer = answer({"ok": True})
    assert nodered.status(TOKEN) == (200, {"ok": True})
    assert nodered.config_path("/opt/tm") == Path("/opt/tm/node-red-tm/config/config.yml")


def test_config_file_path_in_fake_mode_is_beside_the_state_dir(tmp_path):
    settings = SimpleNamespace(fake=True, state_dir=tmp_path / "fake" / "state")
    manifest = SimpleNamespace(codedir="/opt/traffic-monitor")
    assert nodered.config_file_path(settings, manifest) == tmp_path / "fake" / "node-red-tm" / "config" / "config.yml"


def test_config_file_path_on_a_device_is_under_codedir(tmp_path):
    settings = SimpleNamespace(fake=False, state_dir=tmp_path / "state")
    manifest = SimpleNamespace(codedir="/opt/traffic-monitor")
    assert nodered.config_file_path(settings, manifest) == Path(
        "/opt/traffic-monitor/node-red-tm/config/config.yml")


def test_open_config_is_a_round_trip_file_indented_by_four(tmp_path):
    path = tmp_path / "config.yml"
    path.write_text("sensors:\n    cameras:\n        a: 1\n", encoding="utf-8")
    config = nodered.open_config(path)
    assert config.path == path
    config.data["sensors"]["cameras"]["b"] = 2
    assert config.render() == "sensors:\n    cameras:\n        a: 1\n        b: 2\n"


def test_post_setup_posts_the_body_with_the_token(wire):
    wire.answer = (204, b"")
    body = {"complete": False}
    assert NodeRed(TOKEN).post_setup(body) == []
    method, url, headers, sent, content_type = wire.calls[0]
    assert (method, url, content_type) == ("POST", f"{BASE}/setup", "application/json")
    assert headers == {"X-TM-Internal-Token": TOKEN}
    assert json.loads(sent) == body


def test_post_setup_raises_on_a_503(wire):
    wire.answer = (503, b"{}")
    with pytest.raises(NodeRedError) as raised:
        NodeRed(TOKEN).post_setup({"complete": False})
    assert (raised.value.code, raised.value.status) == ("unexpected", 503)


def test_post_setup_answers_the_cameras(wire):
    wire.answer = (200, b'{"changed": 2, "cameras": ["cam_a", "cam_b"]}')
    assert NodeRed(TOKEN).post_setup({"complete": True}) == ["cam_a", "cam_b"]


@pytest.mark.parametrize(
    "answer",
    [b'{"changed": 1}', b'{"changed": 1, "cameras": "cam_a"}', b'{"changed": 1, "cameras": [1]}',
     b'{"changed": 1, "cameras": ["cam_a", null]}', b"{}", b"[]", b'["cam_a"]'],
)
def test_post_setup_without_cameras_is_an_empty_list(wire, answer):
    wire.answer = (200, answer)
    assert NodeRed(TOKEN).post_setup({"complete": True}) == []


# What Frigate is tracking on a camera


def test_tracked_asks_by_the_key_and_keeps_two_fields(wire):
    wire.answer = answer({"answered": True, "objects": [{"label": "car", "stationary": True, "score": 0.9}]})
    assert NodeRed(TOKEN).tracked("camera 1/a") == [{"label": "car", "stationary": True}]
    [(method, url, headers, sent, _)] = wire.calls
    assert (method, sent) == ("GET", None)
    assert url == f"{BASE}/cameras/camera%201%2Fa/objects"
    assert headers == {"X-TM-Internal-Token": TOKEN}
    assert wire.timeouts == [5] and nodered.OBJECTS_TIMEOUT == 5.0


@pytest.mark.parametrize("body", [{"answered": True, "objects": None}, {"answered": False, "objects": None}])
def test_tracked_is_none_without_a_list(wire, body):
    wire.answer = answer(body)
    assert NodeRed(TOKEN).tracked("cam") is None


@pytest.mark.parametrize("body", [
    [],
    {},
    {"answered": "yes", "objects": []},
    {"answered": True, "objects": {}},
    {"answered": True, "objects": [{"stationary": True}]},
    {"answered": True, "objects": [{"label": 5, "stationary": True}]},
    {"answered": True, "objects": [{"label": "car", "stationary": "true"}]},
    {"answered": True, "objects": ["car"]},
])
def test_tracked_refuses_another_shape(wire, body):
    wire.answer = answer(body)
    with pytest.raises(NodeRedError) as raised:
        NodeRed(TOKEN).tracked("cam")
    assert raised.value.code == "unexpected"


@pytest.mark.parametrize("status, body, code", [(401, b"{}", "refused"), (404, b"{}", "unexpected"), (None, None, "unreachable")])
def test_tracked_raises_when_node_red_refuses_or_is_silent(wire, status, body, code):
    wire.answer = (status, body)
    with pytest.raises(NodeRedError) as raised:
        NodeRed(TOKEN).tracked("cam")
    assert raised.value.code == code
