#!/bin/bash
# Install Traffic Monitor on this Raspberry Pi, in one line:
#
#   curl -fsSL https://raw.githubusercontent.com/glossyio/traffic-monitor/main/script/install.sh | bash
#
# It installs git if it's missing, downloads the latest release to ~/traffic-monitor, and starts script/tmsetup.sh
# there, which asks before it installs anything. Options for tmsetup.sh go after "bash -s --".

set -euo pipefail

REPO=https://github.com/glossyio/traffic-monitor
BRANCH=main # the latest stable release
MODEL_FILE=/proc/device-tree/model
UPDATE_DOCS=https://docs.trafficmonitor.ai/latest/build-your-own-device-diy/update/

_stop() { # Say why nothing was installed, and end
  printf "%s\n" "$@" >&2
  exit 1
}

_main() {
  local folder="${HOME}/traffic-monitor"
  local model=''

  [[ "${EUID}" -ne 0 ]] || _stop "Run this as your normal user (the one you log in with), not as root or with sudo."
  [[ ! -r "${MODEL_FILE}" ]] || model=$(tr -d '\0' < "${MODEL_FILE}")
  [[ "${model}" == *"Raspberry Pi"* ]] || _stop \
    "This computer isn't a Raspberry Pi, so nothing was installed." \
    "Connect to your Raspberry Pi over SSH and run the same line there."
  # Not uname: a 32-bit Raspberry Pi OS runs on a 64-bit kernel
  [[ "$(dpkg --print-architecture)" == arm64 ]] || _stop \
    "Traffic Monitor needs the 64-bit Raspberry Pi OS, and this is the 32-bit one, so nothing was installed."
  # In "curl | bash" the standard input is this script, so the installer gets the terminal to ask its questions on
  ( : < /dev/tty ) 2>/dev/null || _stop "The installer asks questions, so it needs a terminal. Log in over SSH and run it there."
  [[ ! -e "${folder}" ]] || _stop \
    "${folder} is already there, so nothing was downloaded." \
    "To run the installer again: bash ${folder}/script/tmsetup.sh" \
    "To update the device:       ${UPDATE_DOCS}"

  if ! command -v git > /dev/null; then
    printf "Installing git\n"
    sudo apt-get update
    sudo apt-get install -y git
  fi
  git clone --branch "${BRANCH}" "${REPO}" "${folder}"
  exec bash "${folder}/script/tmsetup.sh" "$@" < /dev/tty
}

# The last line starts everything, so a download that is cut short does nothing
_main "$@"
