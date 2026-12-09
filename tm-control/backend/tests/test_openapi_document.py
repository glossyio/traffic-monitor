"""The UI's API client is typed from a committed copy of the app's OpenAPI document, which must match the app."""

import json
from pathlib import Path

from tm_control.app import create_app

REPO = Path(__file__).resolve().parents[3]
COMMITTED = REPO / "tm-control" / "ui" / "src" / "api" / "openapi.json"


def test_committed_openapi_document_matches_the_app(settings):
    committed = json.loads(COMMITTED.read_text())
    assert create_app(settings).openapi() == committed, (
        "run: PYTHONPATH=tm-control/backend python -m tm_control dump-openapi > tm-control/ui/src/api/openapi.json"
        " && (cd tm-control/ui && npm run api:generate)"
    )


def test_sharing_paths_are_declared_with_their_answers(settings):
    """The Sharing page's client is typed from these, so each path declares its success answer and its model."""
    paths = create_app(settings).openapi()["paths"]
    expected = {
        ("/api/v1/sharing", "get"): "200",
        ("/api/v1/sharing", "put"): "200",
        ("/api/v1/sharing/default", "put"): "200",
        ("/api/v1/sharing/download", "post"): "200",
        ("/api/v1/sharing/download/preview", "get"): "200",
        ("/api/v1/sharing/notice", "get"): "200",
        ("/api/v1/sharing/preview", "get"): "200",
        ("/api/v1/sharing/reviewed", "post"): "204",
    }
    for (path, method), status in expected.items():
        responses = paths[path][method]["responses"]
        assert status in responses, (path, method)
        if status != "204":
            assert "$ref" in str(responses[status]["content"]["application/json"]["schema"]), (path, method)


def test_the_sharing_body_asks_for_a_location_and_not_the_old_exact_box(settings):
    schemas = create_app(settings).openapi()["components"]["schemas"]
    body = schemas["SharingIn"]
    assert "location" in body["properties"] and "size" in body["properties"]
    assert "exact_location" not in body["properties"]
    assert "location" in body["required"] and "size" not in body["required"]
    assert body["properties"]["public_map"]["type"] == "boolean"
    assert "place_map" in body["properties"] and "place_map" not in body["required"]
    assert body["properties"]["confirm_places"]["type"] == "boolean"
    assert "confirm_places" not in body["required"]
    state = schemas["SharingState"]["properties"]
    assert "location" in state and "exact_location" not in state
    assert "areas" in schemas["SurveyOut"]["properties"]
    assert schemas["SurveyOut"]["properties"]["areas"]["items"]["$ref"].endswith("/AreaSize")
    summary = schemas["SharingSummary"]
    assert summary["properties"]["kind"]["enum"] == ["none", "no_location", "approximate", "exact", "file"]


def test_the_copy_is_asked_of_the_sharing_page_only(settings):
    paths = create_app(settings).openapi()["paths"]
    assert "/api/v1/surveys/database-copy" not in paths
    assert "post" in paths["/api/v1/sharing/download"]


def test_surveys_paths_are_declared_with_their_answers(settings):
    """The Location page's client is typed from these, so each path declares its success answer and its model."""
    paths = create_app(settings).openapi()["paths"]
    expected = {
        ("/api/v1/surveys", "get"): "200",
        ("/api/v1/surveys", "post"): "201",
        ("/api/v1/surveys/import", "post"): "200",
        ("/api/v1/surveys/{survey_id}", "patch"): "200",
        ("/api/v1/surveys/{survey_id}", "delete"): "204",
        ("/api/v1/surveys/{survey_id}/deploy", "post"): "200",
        ("/api/v1/surveys/{survey_id}/deployments", "get"): "200",
        ("/api/v1/surveys/{survey_id}/events", "get"): "200",
        ("/api/v1/surveys/{survey_id}/location", "post"): "200",
        ("/api/v1/surveys/{survey_id}/timezone", "put"): "200",
        ("/api/v1/surveys/{survey_id}/deployments/{deployment_id}/heading", "post"): "200",
        ("/api/v1/surveys/{survey_id}/mounting", "get"): "200",
        ("/api/v1/surveys/{survey_id}/mounting", "put"): "200",
        ("/api/v1/surveys/{survey_id}/map", "put"): "200",
        ("/api/v1/surveys/{survey_id}/map/preview", "get"): "200",
    }
    for (path, method), status in expected.items():
        responses = paths[path][method]["responses"]
        assert status in responses, (path, method)
        if status != "204":
            assert "$ref" in str(responses[status]["content"]["application/json"]["schema"]), (path, method)


def test_the_mounting_answers_say_what_a_save_would_write(settings):
    """The Mounting page's list above Save is built from these two keys, on the dry run's answer and on the state."""
    schemas = create_app(settings).openapi()["components"]["schemas"]
    for name in ("MountingOut", "MountingState"):
        schema = schemas[name]
        assert schema["properties"]["writes"]["items"]["$ref"].endswith("/Write"), name
        assert schema["properties"]["would_write"]["type"] == "boolean", name
        assert {"writes", "would_write"} <= set(schema["required"]), name


def test_the_precision_setting_is_not_in_the_api(settings):
    """The database stores two places or nothing: no path, model, or field of the API sets or reports a precision (a
    row's location_precision is the record of what it was stored at)."""
    document = create_app(settings).openapi()
    assert "/api/v1/surveys/precision" not in document["paths"]
    schemas = document["components"]["schemas"]
    assert "PrecisionIn" not in schemas
    for name in ("PlacesState", "SharingState"):
        assert "precision" not in schemas[name]["properties"], name


def test_no_bearing_in_the_api(settings):
    """A sensor's heading in degrees took the place of its eight-point bearing: no path, model, or field name in the
    API says bearing any more."""
    document = create_app(settings).openapi()

    def names(value):
        if isinstance(value, dict):
            for key, item in value.items():
                yield key
                if key in ("$ref", "title", "operationId", "summary"):
                    yield str(item)
                yield from names(item)
        elif isinstance(value, list):
            for item in value:
                yield from names(item)

    assert [name for name in names(document) if "bearing" in name.lower()] == []


def test_reference_paths_are_declared_with_their_answers(settings):
    """The Cameras page's reference picture: the take answers its model, the pictures and the zip are binary."""
    paths = create_app(settings).openapi()["paths"]
    prefix = "/api/v1/cameras/{name}/reference"
    take = paths[prefix]["post"]["responses"]
    assert "$ref" in str(take["200"]["content"]["application/json"]["schema"])
    binary = {"type": "string", "format": "binary"}
    picture = paths[prefix + "/{ticket}/{picture}"]["get"]["responses"]["200"]["content"]
    assert picture["image/jpeg"]["schema"] == binary
    package = paths[prefix + "/{ticket}/package"]["get"]["responses"]["200"]["content"]
    assert package["application/zip"]["schema"] == binary
    assert "204" in paths[prefix + "/{ticket}"]["delete"]["responses"]


def test_pictures_paths_are_declared_with_their_answers(settings):
    """The pictures an admin keeps: the keep and the list answer their models, the frames and the zip are binary."""
    paths = create_app(settings).openapi()["paths"]
    keep = paths["/api/v1/cameras/{name}/reference/{ticket}/keep"]["post"]["responses"]
    assert "$ref" in str(keep["201"]["content"]["application/json"]["schema"])
    assert "$ref" in str(paths["/api/v1/pictures"]["get"]["responses"]["200"]["content"]["application/json"]["schema"])
    binary = {"type": "string", "format": "binary"}
    frame = paths["/api/v1/pictures/{picture_id}/{picture}"]["get"]["responses"]["200"]["content"]
    assert frame["image/jpeg"]["schema"] == binary
    package = paths["/api/v1/pictures/{picture_id}/package"]["post"]["responses"]["200"]["content"]
    assert package["application/zip"]["schema"] == binary
    assert "204" in paths["/api/v1/pictures/{picture_id}"]["delete"]["responses"]


def test_radars_paths_are_declared_with_their_answers(settings):
    """The radars' settings: the read answers the state, the save takes its body and answers the saved radar."""
    document = create_app(settings).openapi()
    paths = document["paths"]
    read = paths["/api/v1/radars/settings"]
    assert set(read) == {"get"}
    assert read["get"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/RadarSettingsState")
    save = paths["/api/v1/radars/{name}/settings"]
    assert set(save) == {"put"}
    body = save["put"]["requestBody"]["content"]["application/json"]["schema"]
    assert body["$ref"].endswith("/RadarSettingsIn")
    answer = save["put"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert answer["$ref"].endswith("/RadarSettingsSaved")
    schemas = document["components"]["schemas"]
    for name in ("RadarSettingsState", "RadarSettingsIn", "RadarSettingsSaved", "RadarSettings", "RadarUnitChoice",
                 "RadarLimits", "RadarExpected"):
        assert name in schemas, name
    for generic in ("UnitChoice", "Limits", "Expected"):  # names another module could want: never the radars'
        assert generic not in schemas, generic


def test_the_download_body_takes_the_pictures_and_that_they_were_looked_at(settings):
    document = create_app(settings).openapi()
    body = document["components"]["schemas"]["DownloadIn"]["properties"]
    assert body["pictures"]["items"]["pattern"] == "^[0-9a-f]{16}$"
    assert body["looked"]["type"] == "boolean"
    # no default in the description: the typed client keeps both keys optional, as a client from before has them
    assert "default" not in body["pictures"] and "default" not in body["looked"]


def test_the_public_map_models_are_declared(settings):
    """The Location page is typed from them: a place's map and where a deploy's choice starts, the state's limit, and
    the body of PUT /surveys/{id}/map."""
    schemas = create_app(settings).openapi()["components"]["schemas"]
    for name in ("MapChoice", "PlaceMap", "MapStart", "MapLimit", "MapState"):
        assert name in schemas, name
    assert set(schemas["MapChoice"]["required"]) == {"display", "size"}
    assert {"map", "map_start"} <= set(schemas["SurveyOut"]["properties"])
    assert "public_map" in schemas["PlacesState"]["properties"]
    for name in ("map_mode", "map_display", "map_size"):  # the stored record, not the API's answer
        assert name not in schemas["SurveyOut"]["properties"]
