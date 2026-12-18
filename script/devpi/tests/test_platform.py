"""The Pi itself: model, OS, power, storage, and temperature."""

MIN_FREE_BYTES = 2 * 1024**3
MAX_SOC_MILLIDEGREES = 80_000
CLOCK_BATTERY_MICROVOLTS = 3_000_000
NO_CLOCK_BATTERY_CHARGING = "/etc/traffic-monitor/no-clock-battery-charging"


def test_raspberry_pi_5(host):
    model = host.file("/proc/device-tree/model").content_string.rstrip("\x00")
    assert "Raspberry Pi 5" in model, f"model is {model!r}"


def test_64_bit_os(host):
    architecture = host.check_output("dpkg --print-architecture")
    assert architecture == "arm64", f"architecture is {architecture}"


def test_not_throttled(host):
    with host.sudo():
        throttled = host.check_output("vcgencmd get_throttled")
    # Bits 0-3: under-voltage, frequency capped, throttled, soft temperature limit, now;
    # bits 16-19: the same, at some point since boot.
    assert throttled == "throttled=0x0", f"{throttled}; check the power supply and cooling"


def test_root_free_space(host):
    free = int(host.check_output("df --output=avail -B1 / | tail -n 1"))
    assert free >= MIN_FREE_BYTES, f"{free / 1024**3:.1f} GiB free on /"


def test_soc_temperature(host):
    temperature = int(host.file("/sys/class/thermal/thermal_zone0/temp").content_string)
    assert temperature < MAX_SOC_MILLIDEGREES, f"SoC at {temperature / 1000:.1f} °C"


def test_the_clock_battery_is_charged_unless_the_unit_left_it_off(host):
    """The installer sets the charging voltage in the boot configuration, which takes effect at a restart. A unit
    that holds the installer's file (tmsetup.sh -C no_clock_battery_charging) has charging off instead."""
    with host.sudo():
        left_off = host.file(NO_CLOCK_BATTERY_CHARGING).exists
    voltage = int(host.file("/sys/class/rtc/rtc0/charging_voltage").content_string)
    expected = 0 if left_off else CLOCK_BATTERY_MICROVOLTS
    assert voltage == expected, (
        f"charging_voltage is {voltage}, expected {expected}; "
        "restart the device if the installer has just changed the boot configuration; a unit installed before "
        "the installer set the voltage needs the detectors tag run first, then the restart"
    )


def test_the_old_backup_script_is_gone(host, codedir):
    assert not host.file(f"{codedir}/utils/backup").exists


def test_backports_is_configured_once(host):
    """The installer writes backports.sources and removes the backports.list of installers before it. With both, apt
    warns on every refresh."""
    assert host.file("/etc/apt/sources.list.d/backports.sources").exists
    assert not host.file("/etc/apt/sources.list.d/backports.list").exists
    with host.sudo():
        refresh = host.run("LC_ALL=C apt-get update")
    assert refresh.rc == 0, refresh.stderr
    assert "configured multiple times" not in refresh.stdout + refresh.stderr
