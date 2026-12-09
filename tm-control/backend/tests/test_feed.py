"""The rule that tells a camera whose feed is stuck (Frigate reports frames, nothing reads its go2rtc stream) from one
that works, and leaves out every camera it can't judge (issue 288)."""

import copy
import json
from pathlib import Path

import pytest

from tm_control.modules.apps.feed import STUCK, WORKING, detect_stream, feed_states

FIXTURES = Path(__file__).resolve().parent / "fixtures"
CAMERA, STREAM_NAME = "picam_h265", "picam_h265_detect"
DIRECT = "rtsp://*:*@192.0.2.10:554/stream"  # a camera Frigate reads directly, not through go2rtc


def go2rtc_path(stream: str) -> str:
    return f"rtsp://*:*@host.containers.internal:8554/{stream}"


@pytest.fixture
def parts():
    """A function that gives fresh copies of the three answers: (config, stats, streams)."""
    names = ("frigate_api_config.json", "frigate_api_stats.json", "go2rtc_streams.json")
    return lambda: tuple(json.loads((FIXTURES / name).read_text()) for name in names)


def test_the_fixture_camera_is_working(parts):
    assert feed_states(*parts()) == {CAMERA: WORKING}


@pytest.mark.parametrize("consumers", [None, []])
def test_frames_reported_and_no_reader_is_stuck(parts, consumers):
    config, stats, streams = parts()
    streams[STREAM_NAME]["consumers"] = consumers
    assert feed_states(config, stats, streams) == {CAMERA: STUCK}


def test_a_camera_turned_off_is_not_judged(parts):
    """Frigate repeats a turned-off camera's last frame rate and nothing reads its stream: the stuck state's look."""
    config, stats, streams = parts()
    config["cameras"][CAMERA]["enabled"] = False
    streams[STREAM_NAME]["consumers"] = None
    assert feed_states(config, stats, streams) == {}


@pytest.mark.parametrize("fps", [0, 0.0, None, "10", True])
def test_no_frame_rate_is_not_judged(parts, fps):
    config, stats, streams = parts()
    stats["cameras"][CAMERA]["camera_fps"] = fps
    streams[STREAM_NAME]["consumers"] = None
    assert feed_states(config, stats, streams) == {}


@pytest.mark.parametrize("missing", [0, 1, 2])
def test_an_answer_that_did_not_come_judges_nothing(parts, missing):
    three = list(parts())
    three[missing] = None
    assert feed_states(*three) == {}


def test_any_reader_counts(parts):
    """A /feeds viewer keeps the stream read while Frigate is stuck; the restart waits until they leave."""
    config, stats, streams = parts()
    streams[STREAM_NAME]["consumers"] = [{"id": 7, "format_name": "mse"}]
    assert feed_states(config, stats, streams) == {CAMERA: WORKING}


def test_cameras_sharing_a_stream_share_its_reader(parts):
    config, stats, streams = parts()
    config["cameras"]["second"] = copy.deepcopy(config["cameras"][CAMERA])
    stats["cameras"]["second"] = dict(stats["cameras"][CAMERA])
    assert feed_states(config, stats, streams) == {CAMERA: WORKING, "second": WORKING}


def test_safe_mode_judges_nothing(parts):
    config, stats, streams = parts()
    config["safe_mode"] = True
    streams[STREAM_NAME]["consumers"] = None
    assert feed_states(config, stats, streams) == {}


def test_a_camera_read_directly_is_not_judged(parts):
    config, stats, streams = parts()
    config["cameras"][CAMERA]["ffmpeg"]["inputs"] = [{"path": DIRECT, "roles": ["detect", "record"]}]
    assert feed_states(config, stats, streams) == {}


def test_a_stream_go2rtc_does_not_list_is_not_judged(parts):
    config, stats, streams = parts()
    del streams[STREAM_NAME]
    assert feed_states(config, stats, streams) == {}


def test_a_camera_missing_from_the_stats_is_not_judged(parts):
    config, stats, streams = parts()
    del stats["cameras"][CAMERA]
    assert feed_states(config, stats, streams) == {}


@pytest.mark.parametrize("read", ["a", "b"])
def test_only_the_detect_inputs_reader_counts(parts, read):
    config, stats, streams = parts()
    config["cameras"][CAMERA]["ffmpeg"]["inputs"] = [
        {"path": go2rtc_path("a"), "roles": ["record"]},
        {"path": go2rtc_path("b"), "roles": ["detect"]},
    ]
    streams["a"] = {"consumers": [{"id": 1}] if read == "a" else None}
    streams["b"] = {"consumers": [{"id": 2}] if read == "b" else None}
    assert feed_states(config, stats, streams) == {CAMERA: WORKING if read == "b" else STUCK}


def test_a_stream_path_with_a_query_is_read_by_its_name(parts):
    config, stats, streams = parts()
    config["cameras"][CAMERA]["ffmpeg"]["inputs"][0]["path"] = go2rtc_path(f"{STREAM_NAME}?video")
    assert detect_stream(config["cameras"][CAMERA]) == STREAM_NAME
    assert feed_states(config, stats, streams) == {CAMERA: WORKING}


def test_one_stuck_and_one_working_are_both_listed(parts):
    config, stats, streams = parts()
    config["cameras"]["second"] = copy.deepcopy(config["cameras"][CAMERA])
    config["cameras"]["second"]["ffmpeg"]["inputs"][0]["path"] = go2rtc_path("second_detect")
    stats["cameras"]["second"] = dict(stats["cameras"][CAMERA])
    streams["second_detect"] = {"consumers": None}
    assert feed_states(config, stats, streams) == {CAMERA: WORKING, "second": STUCK}


def test_detect_stream_without_a_detect_input_is_none(parts):
    config, _, _ = parts()
    config["cameras"][CAMERA]["ffmpeg"]["inputs"][0]["roles"] = ["record"]
    assert detect_stream(config["cameras"][CAMERA]) is None


def test_answers_of_the_wrong_shape_judge_nothing_without_raising():
    assert feed_states({"cameras": []}, {"cameras": 3}, {STREAM_NAME: "x"}) == {}
