"""script/devpi/factory_insert.py and insert-template.html: the printed card for a unit's box.

XDG_RUNTIME_DIR points at a temporary folder, and the file system check is replaced where a test needs that folder to
count as memory-backed. The card's values are made-up markers; nothing here reads a real card or opens a browser.
"""

import importlib.machinery
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

DEVPI = Path(__file__).resolve().parents[1] / "devpi"
sys.path.insert(0, str(DEVPI))  # for factory_insert's own `import devlog`


def load(path, name):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    was, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = was
    return module


factory_insert = load(DEVPI / "factory_insert.py", "factory_insert_for_tests")
DevPiError = factory_insert.DevPiError

CARD = {"hostname": "tm-4f2a", "local_url": "http://tm-4f2a.local/", "hotspot": {"name": "TM-4F2A",
        "password": "HOTSPOT-MARKER", "url": "http://10.42.0.1/"}, "claimed": False, "setup_code": "CODE-MARKER",
        "system_user": "owner", "system_password": "SYSTEM-MARKER", "device_id": "tm-0123456789abcdef",
        "tm_version": "0.8.0", "token_set": True}
LINES = ["Plug the unit in and wait two minutes.",
         "On a phone or laptop, join the Wi-Fi network <strong>TM-4F2A</strong> with the password on this card. A "
         "sign-in window opens. If it doesn't, open <code>http://10.42.0.1/</code> in a browser.",
         "Enter the setup code and follow the steps.",
         "Keep this card. Nobody else has a copy, and its system password is the way back in if you are ever locked "
         "out."]


@pytest.fixture(autouse=True)
def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    (tmp_path / "run").mkdir(mode=0o700)
    monkeypatch.delenv("TM_FACTORY_INSERT", raising=False)
    monkeypatch.delenv("TM_FACTORY_OPEN", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(factory_insert, "filesystem_type", lambda path: "tmpfs")
    monkeypatch.setattr(factory_insert, "opener_snap", lambda: None)  # the real one is tried below
    return tmp_path / "run"


def page(card=CARD, rehearsal=False, template=None):
    template = template or factory_insert.load_template(factory_insert.DEFAULT_TEMPLATE)
    return factory_insert.render(template, factory_insert.fields(card, rehearsal))


def text_of(html):
    """The page's words, tags joined by single spaces."""
    return re.sub(r"\s+", " ", html)


def test_the_default_template_shows_every_required_value_and_the_four_lines():
    html = page()
    for value in ("HOTSPOT-MARKER", "CODE-MARKER", "SYSTEM-MARKER", "TM-4F2A", "owner", "http://tm-4f2a.local/",
                  "tm-0123456789abcdef", "0.8.0"):
        assert value in html
    flat = text_of(html)
    for line in LINES:
        assert line in flat
    for label in ("Your Traffic Monitor", "Wi-Fi network", "Wi-Fi password", "Setup code", "System account",
                  "System password", "Device ID tm-0123456789abcdef · version 0.8.0"):
        assert label in flat
    assert factory_insert.REHEARSAL not in html


def test_the_default_template_loads_nothing_from_anywhere():
    html = page()
    assert "<script" not in html.lower()
    assert not re.search(r"""(?:src|href)\s*=\s*["']?\s*(?:https?:)?//""", html, re.I)
    assert "url(" not in html and "@import" not in html
    assert ('<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">'
            in html)


def test_the_default_template_names_where_a_copy_to_edit_goes():
    text = factory_insert.DEFAULT_TEMPLATE.read_text()
    assert "~/.config/traffic-monitor/insert-template.html" in text.split("-->")[0]


@pytest.mark.parametrize("required", factory_insert.REQUIRED)
def test_a_template_without_a_required_value_is_refused(tmp_path, required):
    path = tmp_path / "insert.html"
    path.write_text(factory_insert.DEFAULT_TEMPLATE.read_text().replace(f"${required}", required))
    with pytest.raises(DevPiError, match=re.escape(f"doesn't show ${required}. A page without it is a lost card.")):
        factory_insert.load_template(path)


@pytest.mark.parametrize("hidden", ["<!-- $setup_code -->", "<!--\n  $setup_code\n-->", "<!-- $setup_code"])
def test_a_required_value_only_in_a_comment_isnt_shown(tmp_path, hidden):
    path = tmp_path / "insert.html"
    text = factory_insert.DEFAULT_TEMPLATE.read_text()
    path.write_text(text.replace("$setup_code", hidden) if "-->" in hidden
                    else text.replace("$setup_code", "setup code") + hidden)
    with pytest.raises(DevPiError, match=re.escape("doesn't show $setup_code. A page without it is a lost card.")):
        factory_insert.load_template(path)


def test_an_unknown_placeholder_in_a_comment_is_still_refused(tmp_path):
    path = tmp_path / "insert.html"
    path.write_text(factory_insert.DEFAULT_TEMPLATE.read_text().replace("-->", "$colour -->", 1))
    with pytest.raises(DevPiError, match=re.escape("names $colour")):
        factory_insert.load_template(path)


def test_an_unknown_placeholder_is_refused(tmp_path):
    path = tmp_path / "insert.html"
    path.write_text(factory_insert.DEFAULT_TEMPLATE.read_text().replace("$setup_code", "$setup_cod", 1))
    with pytest.raises(DevPiError, match=re.escape(f"the insert template ({path}) names $setup_cod, which isn't one of "
                                                   "the page's values: hostname, local_url")):
        factory_insert.load_template(path)


def test_a_dollar_that_isnt_a_placeholder_is_refused(tmp_path):
    path = tmp_path / "insert.html"
    path.write_text(factory_insert.DEFAULT_TEMPLATE.read_text() + "<p>$ 5</p>")
    with pytest.raises(DevPiError, match=r"\$\$"):
        factory_insert.load_template(path)


def test_the_template_is_the_environments_then_the_users_then_the_default(tmp_path, monkeypatch):
    assert factory_insert.template_path() == factory_insert.DEFAULT_TEMPLATE
    user = tmp_path / "home" / ".config" / "traffic-monitor" / "insert-template.html"
    user.parent.mkdir(parents=True)
    user.write_text("x")
    assert factory_insert.template_path() == user
    monkeypatch.setenv("TM_FACTORY_INSERT", str(tmp_path / "mine.html"))
    assert factory_insert.template_path() == tmp_path / "mine.html"


def test_a_value_is_escaped():
    html = page({**CARD, "system_user": "<b>"})
    assert "&lt;b&gt;" in html and "<b>" not in html


@pytest.mark.parametrize("line", [
    "not json CODE-MARKER",
    json.dumps({key: value for key, value in CARD.items() if key != "system_password"}),
    json.dumps({**CARD, "claimed": True}),
    json.dumps({**CARD, "setup_code": ""}),
    json.dumps({**CARD, "setup_code": None}),
    json.dumps({**CARD, "hotspot": None}),
    json.dumps({**CARD, "hotspot": {"name": "TM-4F2A", "password": "", "url": "http://10.42.0.1/"}}),
    json.dumps([CARD]),
])
def test_a_card_that_isnt_the_seals_line_is_refused_and_not_quoted(line):
    with pytest.raises(DevPiError) as error:
        factory_insert.read_card(line)
    assert "MARKER" not in str(error.value) and "card" in str(error.value)


def test_the_seals_line_is_read():
    assert factory_insert.read_card(json.dumps(CARD) + "\n") == CARD


def test_a_rehearsal_says_so_and_a_unit_that_ships_doesnt():
    assert factory_insert.REHEARSAL in page(rehearsal=True)
    assert factory_insert.fields(CARD, False)["rehearsal"] == ""
    assert factory_insert.REHEARSAL == "Rehearsal unit: not for shipping"


def test_the_page_is_written_for_the_user_alone(runtime):
    path = factory_insert.write_page("<p>CODE-MARKER</p>", "tm-4f2a")
    assert path == runtime / "tm-factory" / "insert-tm-4f2a.html"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert path.read_text() == "<p>CODE-MARKER</p>"


def test_a_page_of_the_same_name_is_not_overwritten(runtime):
    factory_insert.write_page("first", "tm-4f2a")
    with pytest.raises(DevPiError, match="already"):
        factory_insert.write_page("second", "tm-4f2a")
    assert factory_insert.remove_pages() == 1
    assert factory_insert.write_page("second", "tm-4f2a").read_text() == "second"


def test_a_page_is_never_written_through_a_link(runtime, tmp_path):
    folder = factory_insert.page_dir()
    (folder / "insert-tm-4f2a.html").symlink_to(tmp_path / "elsewhere.html")
    with pytest.raises(DevPiError):
        factory_insert.write_page("CODE-MARKER", "tm-4f2a")
    assert not (tmp_path / "elsewhere.html").exists()


def test_a_name_that_isnt_a_units_is_refused(runtime):
    with pytest.raises(DevPiError):
        factory_insert.write_page("x", "../tm-4f2a")


def test_a_folder_on_a_disk_is_refused(monkeypatch):
    monkeypatch.setattr(factory_insert, "filesystem_type", lambda path: "ext4")
    with pytest.raises(DevPiError, match="no memory-backed folder for the page"):
        factory_insert.page_dir()
    monkeypatch.delenv("XDG_RUNTIME_DIR")
    with pytest.raises(DevPiError, match="no memory-backed folder for the page"):
        factory_insert.page_dir()


def test_the_file_system_type_comes_from_the_mount_table():
    assert factory_insert.filesystem_type.__module__  # replaced by the fixture; the real one is tried below
    real = load(DEVPI / "factory_insert.py", "factory_insert_real").filesystem_type
    assert real(Path("/proc/self")) == "proc"
    assert isinstance(real(Path("/")), str)


def test_remove_pages_takes_every_file(runtime):
    folder = factory_insert.page_dir()
    for name in ("insert-tm-4f2a.html", "insert-tm-9k3p.html", "stray"):
        (folder / name).write_text("x")
    assert factory_insert.remove_pages() == 3 and list(folder.iterdir()) == []


def test_remove_pages_with_no_folder_is_nothing(monkeypatch):
    assert factory_insert.remove_pages() == 0
    monkeypatch.delenv("XDG_RUNTIME_DIR")
    assert factory_insert.remove_pages() == 0


def test_the_opener_is_the_environments_or_xdg_open_and_takes_no_shell(monkeypatch, tmp_path):
    monkeypatch.setattr(factory_insert.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert factory_insert.opener() == ["xdg-open"]
    monkeypatch.setenv("TM_FACTORY_OPEN", "firefox --private-window")
    assert factory_insert.opener() == ["firefox", "--private-window"]
    started = []

    class Process:
        def __init__(self, argv, **kwargs):
            started.append((argv, kwargs))

        def wait(self, timeout):
            return 0

    factory_insert.open_page(tmp_path / "insert-tm-4f2a.html", popen=Process)
    argv, kwargs = started[0]
    assert argv == ["firefox", "--private-window", str(tmp_path / "insert-tm-4f2a.html")]
    assert not kwargs.get("shell")


def test_an_opener_that_fails_or_keeps_running(monkeypatch, tmp_path):
    monkeypatch.setattr(factory_insert.shutil, "which", lambda name: f"/usr/bin/{name}")

    class Fails:
        def __init__(self, argv, **kwargs):
            pass

        def wait(self, timeout):
            return 3

    class Runs(Fails):
        def wait(self, timeout):
            raise subprocess.TimeoutExpired("x", timeout)

    with pytest.raises(DevPiError, match="exit 3"):
        factory_insert.open_page(tmp_path / "p.html", popen=Fails)
    factory_insert.open_page(tmp_path / "p.html", popen=Runs)  # a browser that stays is the page open


def test_an_opener_that_isnt_installed_is_refused(monkeypatch):
    monkeypatch.setattr(factory_insert.shutil, "which", lambda name: None)
    with pytest.raises(DevPiError, match="xdg-open"):
        factory_insert.opener()
    monkeypatch.setenv("TM_FACTORY_OPEN", "")
    with pytest.raises(DevPiError):
        factory_insert.opener()


def test_a_snap_opener_gets_the_page_in_the_snaps_own_folder(runtime, monkeypatch):
    # A browser installed as a snap may read its own runtime folder and not the rest of XDG_RUNTIME_DIR.
    monkeypatch.setattr(factory_insert, "opener_snap", lambda: "firefox")
    path = factory_insert.write_page("<p>CODE-MARKER</p>", "tm-4f2a")
    assert path == runtime / "snap.firefox" / "tm-factory" / "insert-tm-4f2a.html"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.parent.parent.stat().st_mode) == 0o700
    assert not (runtime / "tm-factory").exists()


def test_a_snaps_folder_that_isnt_the_users_own_is_refused(runtime, monkeypatch, tmp_path):
    monkeypatch.setattr(factory_insert, "opener_snap", lambda: "firefox")
    (tmp_path / "elsewhere").mkdir()
    (runtime / "snap.firefox").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(DevPiError, match="isn't a folder of yours"):
        factory_insert.write_page("CODE-MARKER", "tm-4f2a")
    assert list((tmp_path / "elsewhere").iterdir()) == []


def test_remove_pages_also_clears_a_snaps_folder(runtime, monkeypatch):
    plain = factory_insert.page_dir()
    (plain / "insert-tm-4f2a.html").write_text("x")
    monkeypatch.setattr(factory_insert, "opener_snap", lambda: "firefox")
    snapped = factory_insert.page_dir()
    (snapped / "insert-tm-9k3p.html").write_text("x")
    monkeypatch.setattr(factory_insert, "opener_snap", lambda: None)  # however the opener is set now
    assert factory_insert.remove_pages() == 2
    assert list(plain.iterdir()) == [] and not snapped.exists() and (runtime / "snap.firefox").is_dir()


real_opener_snap = load(DEVPI / "factory_insert.py", "factory_insert_snap").opener_snap


def snap_module(monkeypatch, tmp_path, which):
    module = load(DEVPI / "factory_insert.py", "factory_insert_snap_case")
    monkeypatch.setattr(module.shutil, "which", which)
    monkeypatch.setattr(module, "SNAP_DESKTOP", tmp_path / "desktop")
    (tmp_path / "desktop").mkdir(exist_ok=True)
    return module


def test_a_program_in_the_snap_folder_is_that_snap(monkeypatch, tmp_path):
    module = snap_module(monkeypatch, tmp_path, lambda name: f"/snap/bin/{name}")
    monkeypatch.setenv("TM_FACTORY_OPEN", "firefox --private-window")
    assert module.opener_snap() == "firefox"
    monkeypatch.setenv("TM_FACTORY_OPEN", "chromium.chromedriver")
    assert module.opener_snap() == "chromium"


def test_a_script_that_runs_a_snap_is_that_snap(monkeypatch, tmp_path):
    # Ubuntu's /usr/bin/firefox is a short script that runs /snap/bin/firefox.
    wrapper = tmp_path / "firefox"
    wrapper.write_text('#!/bin/sh\nif ! [ -x /snap/bin/firefox ]; then exit 1; fi\nexec /snap/bin/firefox "$@"\n')
    plain = tmp_path / "other"
    plain.write_bytes(b"\x7fELF" + b"\0" * 60)
    module = snap_module(monkeypatch, tmp_path, lambda name: str(tmp_path / name))
    monkeypatch.setenv("TM_FACTORY_OPEN", "firefox")
    assert module.opener_snap() == "firefox"
    monkeypatch.setenv("TM_FACTORY_OPEN", "other")
    assert module.opener_snap() is None


def test_xdg_open_is_the_snap_of_the_default_browser(monkeypatch, tmp_path):
    module = snap_module(monkeypatch, tmp_path, lambda name: f"/usr/bin/{name}")
    answers = []

    def run(argv, **kwargs):
        assert argv == ["xdg-mime", "query", "default", "text/html"] and not kwargs.get("shell")
        return subprocess.CompletedProcess(argv, answers[0][0], answers[0][1], "")

    monkeypatch.setattr(module.subprocess, "run", run)
    (tmp_path / "desktop" / "firefox_firefox.desktop").write_text("")
    answers[:] = [(0, "firefox_firefox.desktop\n")]
    assert module.opener_snap() == "firefox"
    answers[:] = [(0, "org.gnome.Epiphany.desktop\n")]  # not a snap's desktop file
    assert module.opener_snap() is None
    answers[:] = [(1, "")]
    assert module.opener_snap() is None


@pytest.mark.parametrize("name", ["../x", "x/y", "Firefox", ""])
def test_a_snap_name_that_isnt_one_is_no_snap(monkeypatch, tmp_path, name):
    module = snap_module(monkeypatch, tmp_path, lambda program: f"/snap/bin/{name}")
    monkeypatch.setenv("TM_FACTORY_OPEN", "browser")
    assert module.opener_snap() is None


def test_an_opener_that_isnt_installed_is_no_snap(monkeypatch, tmp_path):
    module = snap_module(monkeypatch, tmp_path, lambda name: None)
    assert module.opener_snap() is None
