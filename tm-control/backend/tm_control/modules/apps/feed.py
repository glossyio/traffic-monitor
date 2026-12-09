"""The rule for a camera's feed: stuck, working, or not judged, from three answers the control app already reads
(Frigate's config, Frigate's stats, and go2rtc's streams). The Cameras check and the feed recovery share it.

Frigate's capture of a camera can stop and stay stopped (issue 288). Its stats then keep the last frame rate they
measured, so the camera still seems to get frames; what shows the stop is that nothing reads the camera's go2rtc
stream any more. A camera someone turned off looks just the same in the stats: Frigate stops its capture and keeps
repeating the last frame rate. Only the camera's switch in Frigate's config, read as Frigate runs it now, tells the
two apart, so a camera that is off is never judged.

A camera Frigate reads directly (not through a go2rtc stream) is never judged either: nothing outside Frigate shows
whether its capture runs.
"""

import re

from tm_control.modules.apps.probes import frigate_cameras, frigate_safe_mode, mapping

STREAM = re.compile(r":8554/([^?#]+)")  # a go2rtc stream in a Frigate input path: rtsp://*:*@host...:8554/<name>
STUCK = "stuck"
WORKING = "working"


def has_reader(stream) -> bool:
    """go2rtc lists the stream's readers under consumers; null or empty means nobody, Frigate included, reads it."""
    return bool(mapping(stream).get("consumers"))


def detect_stream(camera: dict) -> str | None:
    """The go2rtc stream the camera's first input with the detect role reads; None when it has no such input or that
    input isn't a go2rtc stream."""
    for stream_input in mapping(mapping(camera).get("ffmpeg")).get("inputs") or []:
        stream_input = mapping(stream_input)
        roles = stream_input.get("roles")
        if isinstance(roles, list) and "detect" in roles:
            match = STREAM.search(str(stream_input.get("path", "")))
            return match[1] if match else None
    return None


def _fps(stats_camera) -> float | None:
    value = mapping(stats_camera).get("camera_fps")
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def feed_states(config: dict | None, stats: dict | None, streams: dict | None) -> dict[str, str]:
    """Each camera that can be judged, by Frigate's name: STUCK when Frigate reports frames from it (camera_fps above
    0) and nothing reads its detect stream, WORKING when something does. A camera is left out when any answer is
    missing, Frigate is in safe mode, the camera is off in Frigate, it reports no frame rate above 0, it isn't read
    through a go2rtc stream, or go2rtc doesn't list that stream. Never raises, whatever the answers hold."""
    if config is None or stats is None or streams is None:
        return {}
    config, stats, streams = mapping(config), mapping(stats), mapping(streams)
    if frigate_safe_mode(config):
        return {}
    stats_cameras = mapping(stats.get("cameras"))
    states = {}
    for name, camera in frigate_cameras(config).items():
        fps = _fps(stats_cameras.get(name))
        if fps is None or not fps > 0:
            continue
        stream = detect_stream(camera)
        if stream is None or stream not in streams:
            continue
        states[name] = WORKING if has_reader(streams[stream]) else STUCK
    return states
