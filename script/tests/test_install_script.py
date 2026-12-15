"""install.sh, the one-line install: curl -fsSL <address> | bash.

It runs here as a reader would run it, piped into bash on a terminal of its own, with made-up commands first on the
PATH, so nothing is installed or downloaded: git "clones" a folder whose tmsetup.sh prints what it was given and the
answer it reads.
"""

import os
import pty
import re
import select
import shutil
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "script" / "install.sh"
ADDRESS = "https://raw.githubusercontent.com/glossyio/traffic-monitor/main/script/install.sh"
ONE_LINE = f"curl -fsSL {ADDRESS} | bash"
PAGES = ("README.md", "docs/software-installation.md")

TMSETUP = """#!/bin/bash
read -r -p "continue? " answer
echo "tmsetup ran: args=[$*] answer=[${answer}]"
exit 7
"""

pytestmark = pytest.mark.skipif(os.geteuid() == 0, reason="runs as a normal user")


def command(folder, name, body):
    path = folder / name
    path.write_text(f"#!/bin/bash\n{body}\n")
    path.chmod(0o755)


@pytest.fixture
def device(tmp_path):
    """A home folder, made-up commands, and install.sh reading a made-up model file."""
    home, bin_dir = tmp_path / "home", tmp_path / "bin"
    home.mkdir()
    bin_dir.mkdir()
    calls = tmp_path / "calls"
    calls.touch()
    (tmp_path / "tmsetup.sh").write_text(TMSETUP)
    (tmp_path / "model").write_bytes(b"Raspberry Pi 5 Model B Rev 1.0\0")
    command(bin_dir, "dpkg", "echo arm64")
    command(bin_dir, "sudo", f'echo "sudo $*" >> "{calls}"')
    command(bin_dir, "git", f'echo "git $*" >> "{calls}"\n'
                            f'mkdir -p "${{@: -1}}/script" && cp "{tmp_path}/tmsetup.sh" "${{@: -1}}/script/"')
    text = SCRIPT.read_text()
    assert text.count("MODEL_FILE=/proc/device-tree/model\n") == 1
    script = tmp_path / "install.sh"
    script.write_text(text.replace("MODEL_FILE=/proc/device-tree/model\n", f"MODEL_FILE={tmp_path}/model\n"))
    return tmp_path


def environment(device, path=None):
    return {"HOME": str(device / "home"), "PATH": path or f"{device}/bin:{os.environ['PATH']}", "TERM": "dumb"}


def on_a_terminal(device, after="", answer="y\n", path=None):
    """cat install.sh | bash on a new terminal: what it printed, and its exit status."""
    pid, fd = pty.fork()
    if pid == 0:
        os.execve("/bin/bash", ["bash", "-c", f'cat "{device}/install.sh" | bash{after}'], environment(device, path))
    out, answered, end = b"", False, time.monotonic() + 30
    while time.monotonic() < end and select.select([fd], [], [], 30)[0]:
        try:
            data = os.read(fd, 4096)
        except OSError:  # the terminal closes when the last process on it ends
            break
        if not data:
            break
        out += data
        if not answered and b"continue? " in out:
            os.write(fd, answer.encode())
            answered = True
    return out.decode(), os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])


def calls(device):
    return (device / "calls").read_text().splitlines()


def test_it_downloads_the_release_and_hands_the_terminal_to_the_installer(device):
    out, status = on_a_terminal(device)
    folder = device / "home" / "traffic-monitor"
    assert calls(device) == [f"git clone --branch main https://github.com/glossyio/traffic-monitor {folder}"]
    assert "tmsetup ran: args=[] answer=[y]" in out  # the answer came from the terminal, not from the pipe
    assert status == 7  # the installer's own status


def test_options_reach_the_installer(device):
    out, _ = on_a_terminal(device, after=" -s -- -C no_clock_battery_charging -w GB")
    assert "args=[-C no_clock_battery_charging -w GB]" in out


def test_git_is_installed_only_when_it_is_missing(device):
    # A PATH of only what the script needs, so this machine's own git isn't found. sudo "installs" the made-up one.
    tools = device / "tools"
    tools.mkdir()
    for name in ("bash", "cat", "tr", "mkdir", "cp"):
        (tools / name).symlink_to(shutil.which(name))
    git = device / "bin" / "git"
    git.rename(device / "git")
    command(device / "bin", "sudo", f'echo "sudo $*" >> "{device}/calls"\n'
                                    f'[[ "$*" == *"install -y git" ]] && cp "{device}/git" "{git}"\nexit 0')
    out, _ = on_a_terminal(device, path=f"{device}/bin:{tools}")
    assert calls(device)[:2] == ["sudo apt-get update", "sudo apt-get install -y git"]
    assert "tmsetup ran" in out


def test_a_second_run_downloads_nothing_and_says_what_to_run(device):
    folder = device / "home" / "traffic-monitor"
    folder.mkdir()
    out, status = on_a_terminal(device)
    assert status == 1 and calls(device) == []
    assert f"bash {folder}/script/tmsetup.sh" in out
    assert "https://docs.trafficmonitor.ai/latest/build-your-own-device-diy/update/" in out


@pytest.mark.parametrize("model", [None, b"", b"Some Other Board\0"])
def test_another_computer_is_refused(device, model):
    (device / "model").unlink()
    if model is not None:
        (device / "model").write_bytes(model)
    out, status = on_a_terminal(device)
    assert status == 1 and calls(device) == []
    assert "isn't a Raspberry Pi" in out


def test_a_32_bit_system_is_refused(device):
    command(device / "bin", "dpkg", "echo armhf")  # uname says aarch64 here too: the kernel is 64-bit, the rest isn't
    out, status = on_a_terminal(device)
    assert status == 1 and calls(device) == []
    assert "64-bit" in out


def test_without_a_terminal_it_stops_before_anything(device):
    result = subprocess.run(["bash"], input=(device / "install.sh").read_text(), env=environment(device), text=True,
                            capture_output=True, timeout=30, check=False, start_new_session=True)
    assert result.returncode == 1 and calls(device) == []
    assert "needs a terminal" in result.stderr


def test_root_is_refused(device):
    if shutil.which("unshare") is None:
        pytest.skip("can't run as root here (no user namespaces)")
    argv = ["unshare", "--user", "--map-root-user", "bash"]
    if subprocess.run([*argv, "-c", "true"], capture_output=True, check=False).returncode:
        pytest.skip("can't run as root here (no user namespaces)")
    result = subprocess.run([*argv, str(device / "install.sh")], env=environment(device), capture_output=True,
                            text=True, timeout=30, check=False)
    assert result.returncode == 1 and calls(device) == []
    assert "your normal user" in result.stderr


def test_a_download_cut_short_runs_nothing(device):
    text = (device / "install.sh").read_text()
    last = '_main "$@"\n'
    assert text.endswith(last)
    for end in (len(text) // 2, len(text) - len(last) - 2, len(text) - len(last)):
        (device / "install.sh").write_text(text[:end])
        on_a_terminal(device)
        assert calls(device) == []


@pytest.mark.parametrize("page", PAGES)
def test_the_pages_give_the_same_line(page):
    text = (ROOT / page).read_text()
    assert ONE_LINE in text
    assert set(re.findall(r"https://raw\.githubusercontent\.com/\S+?install\.sh", text)) == {ADDRESS}


def test_the_script_names_its_own_address():
    assert ONE_LINE in SCRIPT.read_text()
