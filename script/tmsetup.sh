#!/bin/bash
# Setup ansible for install

set -e

# NAMING: _lowercase for functions, UPPERCASE for user-editable variables,
# _UPPERCASE for internal-only variables, and plain lowercase for local variables inside functions

# TUNEABLE VARIABLES
TM_TMP_DIR=~/.tmsetup
VENV_DIR="${TM_TMP_DIR}/tm_venv"
REBOOT_TOUCH_FILE="${TM_TMP_DIR}/reboot-required"
TMP_INVENTORY_PATH="${TM_TMP_DIR}/inventory"

# INTERNAL VARIABLES
_THIS_SCRIPT=$0
_ARGS=("$@")
_SCRIPT_DIR=$(dirname "$_THIS_SCRIPT")
_START_DIR=$(pwd)
_ANSIBLE_CMD=""
_APT_UPGRADE=false
_BIN_PATH=${VENV_DIR}/bin
_EXIT_STATUS=0
_EXTRA_ARGS=""
_FORCE=false
_CONFIRM=false
_LOGFILE=~/tmsetup-$(date +%Y%m%d-%H%M).log
_REMOTE_HOSTS=''
_RUN_LOCK=/var/lib/traffic-monitor/update/lock
_WIFI_COUNTRY=''
declare _VALID_TAGS=("base" "full_upgrade" "wifi" "go2rtc" "detectors" "podman" "frigate" "node-red-tm" "plate-recognizer" "revproxy" "tm-control")
declare -a _VALID_CUSTOM_VARS=("plate_recognizer" "mqtt_lan" "no_clock_battery_charging")
declare -a _CUSTOM_VARS=()

## FUNCTIONS
_pline() { # Print line function
  printf '============================================================\n'
}

_usage() { # Print usage function
printf "%s [-d PATH][-o USER][-z TIMEZONE][-f|h|y] \n" "${_THIS_SCRIPT}"
printf "Install Traffic Monitor software for Raspberry Pi\n\n"
printf "  %-20s%s\n" \
  "-a ARG" "Add a customer argument to the ansible-playbook run (do not include opening hyphen '-')" \
  "-d PATH" "Set PATH for traffic-monitor installation (default /opt/traffic-monitor)" \
  "-f" "FORCE to overwrite any existing configs with fresh copies from template" \
  "-g GROUP" "Set the GROUP owner of traffic-monitor files an processes (default tmadmin)" \
  "-h" "Show this usage output" \
  "-H HOSTNAME" "HOSTNAME for remote host execution.  Can be comma-seperated list of mulitiple" \
  "-l USERNAME" "LOGIN to for remote host execution" \
  "-L PATH" "PATH to LOGFILE file for output of installer (default ${_LOGFILE})" \
  "-k" "Prompt for password for remote host execution." \
  "-K" "Prompt for password for privilege escalation (sudo)." \
  "-o USER" "Set the OWNER of traffic-monitor files and processes (default tmadmin)" \
  "-t TAG" "TAG the ansible-playbook command to only run a subset of plays" \
  "-T" "Get a list of available tags and exit" \
  "-u" "Perform system UPGRADE (apt full-upgrade) as part of installation" \
  "-v" "Verbose ansible-playbook output. Call multiple times for increased verbosity" \
  "-w CODE" "Set the Wi-Fi COUNTRY, a two-letter code (asked for when the device has none; default US)" \
  "-x" "Install from this folder even when it isn't the version the device runs" \
  "-y" "Assume YES to all prompts including reboot" \
  "-z TIMEZONE" "Set the device's time zone (left as it is unless given)" \
  "-C BOOL1[,BOOL2]" "Set custom boolean variables (comma‑separated) prefixed with tmsetup_bool_"
# "-R" "REMOVE Traffic Monitor software" # Future addition
}

_add_arg(){ # add an arg to ansible-playbook command
  local arg=$1
  _EXTRA_ARGS="${_EXTRA_ARGS} $arg"
  return 0
}

_add_var(){ # add a extra-var to ansible-playbook command
  local key=$1
  local val=$2
  _add_arg "--extra-vars $key=$val"
  return 0
}

_apt_upgrade(){ # perform full upgrade on local installs
  sudo apt update || return 1
  sudo apt full-upgrade || return 1
  return 0
}

_install_ansible_local() { # check and install python3-venv and setup venv
  local venvd=$1
  local script_dir=$2
  dpkg -s python3-venv >/dev/null 2>&1 || {
      sudo apt update && sudo apt install -y python3-venv
  }  
  if [[ ! -f "${venvd}/bin/activate" ]]; then
      echo "Virtual Environment does not exist and will be created at the following location:"
      echo "    ${venvd}"
      python3 -m venv "${venvd}" || return 1
  fi
  . "${venvd}/bin/activate" || return 1
  pip3 install --require-hashes -r "${script_dir}/requirements.lock" || return 1
  return 0
}

_install_ansible_remote() { # check and install python3-venv and setup venv
  local venvd=$1
  local script_dir=$2
  local found major minor
  # The installer's Ansible (script/requirements.lock) needs Python 3.12 or later
  found=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null) || found=''
  if [[ "${found}" =~ ^([0-9]+)\.([0-9]+)$ ]]; then
    major=${BASH_REMATCH[1]}
    minor=${BASH_REMATCH[2]}
    if (( major < 3 || (major == 3 && minor < 12) )); then
      printf "ERROR: The installer's Ansible needs Python 3.12 or later on this computer; this one has Python %s.\n" "${found}"
      exit 1
    fi
  fi
  if python3 -m venv ${venvd} ; then
    . "${venvd}/bin/activate" || return 1
    pip3 install --require-hashes -r "${script_dir}/requirements.lock" || return 1
  else
    cat << EOF
ERROR: Unable to create python3 venv to install ansible. Possbly python3 or venv module are not installed.
  For Debian based systems:       sudo apt update && sudo apt install python3-venv
  For RHEL/Fedora/CentOS systems: sudo dnf install python3-libs
  For Arch based systems:         sudo pacman -Sy python-virutalenv
  for MacOS X:                    python3 -m pip install --user virtualenv
  For Windows:                    python3 -m pip install --user virtualenv
To install python you an follow the appropriate instructions for your operating system from:
  https://www.python.org/
EOF
    exit 1
  fi
  return 0
}

_log_check() { # Check if Log Path exists and create if not or exit
local logfil=$1
[[ -d "$(dirname "${logfil}")" ]] || mkdir -p "$(dirname "${logfil}")" || return 1

# Create log file or exit
touch "${logfil}" || ( printf "Unable to write to log file: %s\n" "${logfil}" && return 1 )
}

_confirm_cont() { # Request to confirm continuation
local cnftxt=$1
local contin=''
if [[ "${_CONFIRM}" == false ]]
then
  while ! [[ "${contin}" =~ ^[YyNn]$ ]] ;do
    read -p "${cnftxt}" -n 1 -r contin
    printf '\n'
    [[ "${contin}" =~ ^[Nn]$ ]] && return 2
  done
fi
return 0
}

_init_reboot_touchfile() { # Initialize the reboot touchfile 
  local tchfil=$1
  if [[ -n ${tchfil} ]] ;then
    _add_var tmsetup_reboot_touch_file "${tchfil}"
    printf '0' > ${tchfil} || return 1
  fi
  return 0
}

_set_tmp_ansible_inv() { # Setup ansible inventory for remote hosts
  local rhosts=$1
  local tmpinv=$2
  local -a hosts_array
  if [[ -n "${rhosts}" ]];then
    IFS=',' read -r -a hosts_array <<< ${rhosts}
    printf "[all]\n" > "${tmpinv}"
    printf "%s\n" ${hosts_array[@]} >> "${tmpinv}"
  fi
}

_print_result(){
  local exitst=$1
  _pline
  if [[ "${exitst}" -eq 0 ]]
  then
    printf "Setup completed SUCCESFULLY!\n"
  else
    printf "Setup completed with ERRORS!!\n"
  fi
  printf "Full output logged to: %s\n" "${_LOGFILE}"
  _pline
}

_run_ansible() { # Run _ANSIBLE_CMD; if sudo wanted a password Ansible didn't have, suggest -K
  local output status
  output=$(mktemp "${TM_TMP_DIR}/ansible-output.XXXXXX")
  # Copy the output to check for the sudo error; PIPESTATUS keeps the playbook's exit status
  ${_ANSIBLE_CMD} 2>&1 | tee -i "${output}"
  status=${PIPESTATUS[0]}
  if [[ ${status} -ne 0 ]] && grep -q -E 'a password is required|Missing sudo password' "${output}"; then
    printf "\n"
    _pline
    printf "Ansible stopped because sudo asked for a password.\n"
    printf "Run tmsetup.sh again with -K, and enter your sudo password when Ansible asks for it:\n\n"
    printf "    bash %q -K" "${_THIS_SCRIPT}"
    if [[ ${#_ARGS[@]} -gt 0 ]]; then
      printf " %q" "${_ARGS[@]}"
    fi
    printf "\n"
    _pline
  fi
  rm -f "${output}"
  return "${status}"
}

_refuse_root() { # Stop if run as root: the install records who ran it, and the control app sets that user's password
  if [[ "${EUID}" -eq 0 ]]; then
    printf "Run tmsetup.sh as your normal user (the one you log in with), not as root or with sudo. It asks for sudo itself.\n"
    exit 1
  fi
}

_check_option_tags() { # Stop when -t would drop a -C choice without a word
  # The task that records "leave the clock battery uncharged" runs only under the detectors tag
  if [[ " ${_EXTRA_ARGS} " == *" tmsetup_bool_no_clock_battery_charging=true "* \
     && " ${_EXTRA_ARGS} " == *" --tags "* && " ${_EXTRA_ARGS} " != *" --tags detectors "* ]]; then
    printf "Error: -C no_clock_battery_charging takes effect only with the detectors tag.\n"
    printf "Add -t detectors, or run without -t.\n"
    return 1
  fi
  return 0
}

_ask_wifi_country() { # Ask for the Wi-Fi country when this device has none and the run touches Wi-Fi
  local answer
  [[ -n "${_WIFI_COUNTRY}" || "${_CONFIRM}" == true ]] && return 0
  [[ " ${_EXTRA_ARGS} " == *" --tags "* && " ${_EXTRA_ARGS} " != *" --tags wifi "* ]] && return 0
  iw reg get 2>/dev/null | grep -Eq '^country [A-Z]{2}:' && return 0
  printf "A Wi-Fi hotspot needs to know which country it is in.\n"
  while true; do
    read -r -p "Wi-Fi country code [US]: " answer
    if [[ -z "${answer}" ]]; then
      return 0
    elif [[ "${answer}" =~ ^[A-Za-z]{2}$ ]]; then
      _WIFI_COUNTRY="${answer^^}"
      _add_var tmsetup_wifi_country "${_WIFI_COUNTRY}"
      return 0
    fi
    printf "Enter a two-letter code such as US or GB, or press Enter for US.\n"
  done
}

_show_card() { # Show the device's card on the terminal only: it has the hotspot password and the setup code
  [[ -x /usr/local/bin/tm-control ]] || return 0
  # Everything this script prints is copied to the log (exec > >(tee ...) above). The card goes straight to the
  # terminal and is never held in a variable or a file, so it can't get into the log. The redirect is made inside
  # sudo: sudo runs the command in its own pty and puts the user's terminal in raw mode, so a write that goes
  # straight to the terminal from out here loses the \n to \r\n translation and prints as a staircase, while
  # /dev/tty inside sudo is sudo's pty, which it relays to the terminal.
  if ( : > /dev/tty ) 2>/dev/null; then
    if sudo sh -c 'exec /usr/local/bin/tm-control card --unclaimed-only > /dev/tty'; then
      printf "The device's card (hotspot password and setup code) was shown on the terminal and is not in this log.\n"
    fi
  fi
  printf "Show the card any time with: sudo tm-control card\n"
  return 0
}

_take_run_lock() { # Take the lock that lets one install or update run on this device; the kernel drops it when the script ends
  local lock=$1
  # Root's file, opened here read-only (enough for flock). Appending creates it without ever replacing it:
  # a replaced file would be a different lock.
  if [[ ! -e "${lock}" ]]; then
    if ! sudo sh -c 'umask 022; mkdir -p "$1" && : >> "$2"' sh "$(dirname "${lock}")" "${lock}"; then
      printf "Could not create the installer's lock file %s.\n" "${lock}"
      return 1
    fi
  fi
  # The descriptor stays open for the rest of the script, so the Ansible run inherits it
  if ! exec {_RUN_LOCK_FD}< "${lock}"; then
    printf "Could not open the installer's lock file %s.\n" "${lock}"
    return 1
  fi
  if ! flock -n "${_RUN_LOCK_FD}"; then
    printf "Another install or update is running on this device. Wait for it to finish, then run tmsetup.sh again.\n"
    return 1
  fi
}

_tmsetup_local(){ # Installation on localhost only
  printf "This will install the traffic monitor software on this device: %s\n" "$(hostname)"
  # -k: ignore a password sudo already holds, such as from installing git a moment ago. Ansible can't use it.
  # Without a terminal Ansible can't ask, so skip the check and let a failed run print the -K hint.
  if [[ -t 0 && " ${_EXTRA_ARGS} " != *" -K "* ]] && ! sudo -k -n true 2>/dev/null; then
    printf "sudo needs a password here, so Ansible will ask for it (BECOME password).\n"
    _add_arg "-K"
  fi
  # Before "continue?" and any install: a second run is stopped here (with -f, after the overwrite question)
  _take_run_lock "${_RUN_LOCK}" || return 1
  _confirm_cont "Are you sure you wish to continue? [y|N] " || exit 2
  _ask_wifi_country
  [[ -n "${TM_TMP_DIR}" ]] && _add_var tmsetup_tmp_dir "${TM_TMP_DIR}"
  _install_ansible_local "${VENV_DIR}" "${_SCRIPT_DIR}"
  _init_reboot_touchfile "${REBOOT_TOUCH_FILE}" || return 1
  . "${VENV_DIR}/bin/activate"
  cd "${_SCRIPT_DIR}/ansible"
  [[ "${_APT_UPGRADE}" == "true" ]] && ( _apt_upgrade || return 1 )
  printf "\n\n"
  _pline
  printf "Running Ansible playbook to setup Traffic Monitor\n"
  _pline
  _ANSIBLE_CMD="ansible-playbook -i localhost setup.yml ${_EXTRA_ARGS}"
  printf "\n\n%s\n\n" "${_ANSIBLE_CMD}"
  # || keeps set -e from exiting before the result and reboot prompt are printed
  _run_ansible || _EXIT_STATUS="$?"
  cd "${_START_DIR}"
  printf "\n\n"
  _print_result "${_EXIT_STATUS}"
  # Before the reboot question, so answering yes doesn't skip it
  if [[ "${_EXIT_STATUS}" -eq 0 ]]; then
    _show_card
  fi
  if [[ "$(<"${REBOOT_TOUCH_FILE}")" -ne 0 ]] ;then
    _pline
    printf "Reboot is required to complete the installation.\n"
    if _confirm_cont "Would you like to reboot now? [y|N] " ;then
      printf "Rebooting system now.\n"
      sudo shutdown -r +1 "System is rebooting to finalize tmsetup.sh"
      printf "\n"
    else
      printf "Reboot skipped. You will need to manually reboot this device to finalize tmsetup.\nExitting...\n"
    fi
  fi
  return ${_EXIT_STATUS}
}

_tmsetup_remote(){ # Installation on Remote hosts
  local rhosts=$1
  printf "This will install the traffic monitor software on these devices:\n\t%s\n" "${rhosts}"
  _confirm_cont "Are you sure you wish to continue? [y|N] " || exit 2
  [[ -n "${TM_TMP_DIR}" ]] && _add_var tmsetup_tmp_dir "${TM_TMP_DIR}"
  _install_ansible_remote "${VENV_DIR}" "${_SCRIPT_DIR}"
  . "${VENV_DIR}/bin/activate"
  cd "${_SCRIPT_DIR}/ansible"
  _set_tmp_ansible_inv "${rhosts}" "${TMP_INVENTORY_PATH}"
  [[ "${_APT_UPGRADE}" == "true" ]] && _add_var tmsetup_perform_apt_upgrade true
  printf "\n\n"
  _pline
  printf "Running Ansible playbook to setup Traffic Monitor on the following remote hosts:\n"
  printf "\t%s\n" "${rhosts}"
  _pline
  _ANSIBLE_CMD="ansible-playbook -i ${TMP_INVENTORY_PATH} setup_remote_hosts.yml ${_EXTRA_ARGS}"
  printf "\n\n%s\n\n" "${_ANSIBLE_CMD}"
  _run_ansible || _EXIT_STATUS="$?"
  cd "${_START_DIR}"
  printf "\n\n"
  _print_result "${_EXIT_STATUS}"
  # Only a pointer: a remote run never reads the card, so no secret passes through this log
  if [[ "${_EXIT_STATUS}" -eq 0 ]]; then
    printf "Show the card any time with: sudo tm-control card on the device.\n"
  fi
  return ${_EXIT_STATUS}
}

### Start of MAIN

_refuse_root

# Collect command-line options
while getopts ":fhkKTuvxya:d:g:H:l:L:o:t:w:z:C:" opt;
do
  case ${opt} in
    a) # Add customer argumnet to ansible-playbook
      _add_arg "-${OPTARG}"
      ;;
    d) # Set PATH for install
      _add_var tmsetup_codedir "${OPTARG}"
      ;;
    f) # Force config overwrite
      _FORCE=true
      ;;
    g) # Set code GROUP
      _add_var tmsetup_codegroup "${OPTARG}"
      ;;
    H) # Set remote HOST execution
      if [[ -z "${_REMOTE_HOSTS}" ]];then
        _REMOTE_HOSTS="${OPTARG}"
      else
        _REMOTE_HOSTS="${_REMOTE_HOSTS},${OPTARG}"
      fi
      ;;
    l) # LOGIN for remote host execution
      _add_arg "-u ${OPTARG}"
      ;;
    L) # Log output to file
      _LOGFILE="${OPTARG}"
      ;;
    k) # Prompt for password for login for remote host execution
      _add_arg "-k"
      ;;
    K) # Prompt for password for privilege escalation (sudo)
      _add_arg "-K"
      ;;
    o) # Set Code OWNER
      _add_var tmsetup_codeowner "${OPTARG}"
      ;;
    t) # Set playbook TAG
      if [[ \ ${_VALID_TAGS[*]}\  =~ [[:space:]]${OPTARG}[[:space:]] ]] ;then
        _add_arg "--tags ${OPTARG}"
      else
        printf "Invalid Tag: %s\nExitting.\n\n" "${OPTARG}"
        exit 1
      fi
      ;;
    T) # Get TAG list
      printf "Valid Tags:\n"
      printf "  %s\n" ${_VALID_TAGS[@]}
      exit 2  
      ;;
    u) # Perform system upgrade as part of install
      _APT_UPGRADE=true
      ;;
    v) # Verbose output from ansible
      _add_arg "-v" 
      ;;
    x) # Install from this folder whatever version the device runs
      _add_var tmsetup_allow_other_version true
      ;;
    y) # Ignore confirmation requests
      _CONFIRM=true
      ;;
    w) # Set the Wi-Fi COUNTRY
      if [[ ! "${OPTARG}" =~ ^[A-Za-z]{2}$ ]]; then
        printf "Invalid Wi-Fi country: %s. Use a two-letter code such as US or GB.\n" "${OPTARG}"
        exit 1
      fi
      _WIFI_COUNTRY="${OPTARG^^}"
      _add_var tmsetup_wifi_country "${_WIFI_COUNTRY}"
      ;;
    z) # Set Time Zone
      _add_var tmsetup_timezone "${OPTARG}"
      ;;
    h) # Show Usage
      _usage
      exit 2
      ;;
    C) # Custom boolean variables (comma‑separated)
      IFS=',' read -r -a _CUSTOM_VARS <<< "${OPTARG}"
      for v in "${_CUSTOM_VARS[@]}"; do
        # Trim any surrounding whitespace just to be safe
        v="${v#"${v%%[![:space:]]*}"}"   # ltrim
        v="${v%"${v##*[![:space:]]}"}"   # rtrim

        # Validate the variable name against the allowed list.
        if [[ ! " ${_VALID_CUSTOM_VARS[*]} " =~ " ${v} " ]]; then
          printf "Error: Custom variable '%s' is not permitted.\n" "$v"
          printf "Valid values are:\n"
          printf "  %s\n" "${_VALID_CUSTOM_VARS[@]}"
          _usage
          exit 1
        fi

        # If it passes validation, add it as a true boolean.
        _add_var "tmsetup_bool_${v}" "true"
      done
      ;;
    :) #Catch Missing arguments
      printf "Error: Option -%s requires a PATH argument. \n" "${OPTARG}"
      _usage
      exit 1
      ;;
    ?) #Invalid option
      printf "Error: Invalid Option: -%s\n\n" "${OPTARG}"
      _usage
      exit 1
      ;;
  esac
done

_check_option_tags || exit 1

mkdir -p "${TM_TMP_DIR}"
printf "This directory %s is just a tmp directory for traffic-monitor tmsetup.sh script.\n Everything in here can be safely deleted but future tmsetup.sh runs will take a bit longer.\n\nThank you,\n-The TM Team\n" "${TM_TMP_DIR}" > "${TM_TMP_DIR}/README.txt"

_log_check "${_LOGFILE}"
# Log all further output to logfile
exec > >(tee -i "${_LOGFILE}")
_LOG_TEE_PID=$!
exec 2>&1

_finish_log() { # Let the log's tee write the last lines before the script ends, or a hung-up terminal kills it first
  local status=$?
  exec >&- 2>&-
  wait "${_LOG_TEE_PID}" 2>/dev/null || true
  exit "${status}"
}
trap _finish_log EXIT

if [ "${_FORCE}" = true ]
then
  printf "\n"
  _pline
  printf "Force argument passed.  Existing configurations will be overwritten with defaults.\n"
  _pline
  if ! _confirm_cont "Are you sure you wish to continue? [y|N] " ;then
    printf "\nTMSetup cancelled.  Exitting.\n"
    exit 2
  fi
  _add_var tmsetup_force_configs "true" 
fi

if [[ -z "${_REMOTE_HOSTS}" ]] || [[ "${_REMOTE_HOSTS}" =~ ^,?localhost$ ]] ;then
  _tmsetup_local
else
  _tmsetup_remote "${_REMOTE_HOSTS}"
fi

exit ${_EXIT_STATUS}
