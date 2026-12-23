"""Constants for the Marstek integration."""

from __future__ import annotations

from typing import Final

from homeassistant.const import Platform

from .firmware_profile import DeviceFamily, FirmwareProfile, resolve_firmware_profile

DOMAIN: Final = "marstek"

PLATFORMS: Final[list[Platform]] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SELECT,
    Platform.NUMBER,
    Platform.SWITCH,
    Platform.BUTTON,
]

# Entity keys backed by Wifi.GetStatus. The coordinator only sends the
# request while at least one of these entities is enabled.
WIFI_STATUS_KEYS: Final[frozenset[str]] = frozenset(
    {
        "wifi_rssi",
        "wifi_sta_ip",
        "wifi_sta_gate",
        "wifi_sta_mask",
        "wifi_sta_dns",
    }
)

# Entity keys backed by Bat.GetStatus. The coordinator only sends the
# request while at least one of these entities is enabled, because the
# call is suspected to trigger device resets on some firmwares (issue #14).
BAT_STATUS_KEYS: Final[frozenset[str]] = frozenset(
    {
        "bat_temp",
        "bat_capacity",
        "bat_rated_capacity",
        "bat_charg_flag",
        "bat_dischrg_flag",
    }
)

# Entity keys backed by EM.GetStatus. Firmware that is not an Open API meter
# client never answers the call, so these entities would sit at "unknown" for
# the life of the entry; the sensor platform skips them on such a profile.
EM_STATUS_KEYS: Final[frozenset[str]] = frozenset(
    {
        "em_total_power",
        "em_a_power",
        "em_b_power",
        "em_c_power",
    }
)

# UDP Configuration
DEFAULT_UDP_PORT: Final = 30000  # Default UDP port for Marstek devices
DISCOVERY_TIMEOUT: Final = 10.0  # Wait 10s for each broadcast

# Commands
CMD_ES_SET_MODE: Final = "ES.SetMode"
CMD_ES_GET_MODE: Final = "ES.GetMode"

# Operating modes (lowercase for translation key compatibility)
MODE_AUTO: Final = "auto"
MODE_AI: Final = "ai"
MODE_MANUAL: Final = "manual"
MODE_PASSIVE: Final = "passive"
MODE_UPS: Final = "ups"

SELECTABLE_BASE_MODES: Final[list[str]] = [
    MODE_AUTO,
    MODE_AI,
    MODE_MANUAL,
    MODE_PASSIVE,
]

# Complete recognized operating-mode vocabulary (parsing and enum translation)
OPERATING_MODES: Final[list[str]] = [
    *SELECTABLE_BASE_MODES,
    MODE_UPS,
]

# API mode values (as expected by Marstek device)
API_MODE_AUTO: Final = "Auto"
API_MODE_AI: Final = "AI"
API_MODE_MANUAL: Final = "Manual"
API_MODE_PASSIVE: Final = "Passive"
API_MODE_UPS: Final = "UPS"

# Mapping from HA modes to API modes
MODE_TO_API: Final[dict[str, str]] = {
    MODE_AUTO: API_MODE_AUTO,
    MODE_AI: API_MODE_AI,
    MODE_MANUAL: API_MODE_MANUAL,
    MODE_PASSIVE: API_MODE_PASSIVE,
    MODE_UPS: API_MODE_UPS,
}

# Mapping from API modes to HA modes
API_TO_MODE: Final[dict[str, str]] = {
    API_MODE_AUTO: MODE_AUTO,
    API_MODE_AI: MODE_AI,
    API_MODE_MANUAL: MODE_MANUAL,
    API_MODE_PASSIVE: MODE_PASSIVE,
    API_MODE_UPS: MODE_UPS,
}

# Integer ES.GetMode values used by some Rev 3.1 firmwares / vendor libraries
WIRE_INT_MODE_TO_HA: Final[dict[int, str]] = {
    0: MODE_AUTO,
    1: MODE_AI,
    2: MODE_MANUAL,
    3: MODE_PASSIVE,
    4: MODE_UPS,
}


def normalize_operating_mode(raw: object) -> str | None:
    """Map an ES.GetMode wire value to a Home Assistant operating-mode key.

    The Open API documents string names and this integration still *sends*
    those strings on ``ES.SetMode``. Integer codes ``0-4`` are accepted on
    *read* only so firmwares that speak the vendor library encoding still
    show a mode. Unknown strings keep being lowercased instead of rejected.
    Booleans are ignored because ``bool`` is a subclass of ``int``.
    """
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, int):
        return WIRE_INT_MODE_TO_HA.get(raw)
    if isinstance(raw, str) and raw:
        folded = raw.casefold()
        for api_name, ha_name in API_TO_MODE.items():
            if api_name.casefold() == folded:
                return ha_name
        if folded in MODE_TO_API:
            return folded
        if raw.isascii() and raw.isdecimal():
            return WIRE_INT_MODE_TO_HA.get(int(raw, 10))
        return raw.lower()
    return None


def ha_operating_mode(raw: object) -> str | None:
    """Return a Core enum option for a device-reported mode, or None.

    Open API wire values use PascalCase (``Auto``). Home Assistant 2026.9
    rejects enum sensor and select states that are not in ``options``, so map
    known names onto ``OPERATING_MODES`` and drop unknown values. Older Core
    still accepts the same lowercase options.
    """
    mode = normalize_operating_mode(raw)
    if mode is None or mode not in OPERATING_MODES:
        return None
    return mode


# Weekday bitmask mapping for manual schedules
# mon=1, tue=2, wed=4, thu=8, fri=16, sat=32, sun=64
WEEKDAY_MAP: Final[dict[str, int]] = {
    "mon": 1,
    "tue": 2,
    "wed": 4,
    "thu": 8,
    "fri": 16,
    "sat": 32,
    "sun": 64,
}
WEEKDAYS_ALL: Final = 127  # All days enabled

# Power limits (in watts)
MAX_CHARGE_POWER: Final = -5000  # Negative for charging
MAX_DISCHARGE_POWER: Final = 5000  # Positive for discharging
SOCKET_LIMIT_POWER: Final = 800  # Plug socket limit (typical NL/BE)

# Polling interval configuration (in seconds)
# Options keys
CONF_POLL_INTERVAL_FAST: Final = "poll_interval_fast"
CONF_POLL_INTERVAL_MEDIUM: Final = "poll_interval_medium"
CONF_POLL_INTERVAL_SLOW: Final = "poll_interval_slow"
CONF_PARALLEL_API_REQUESTS: Final = "parallel_api_requests"
CONF_REQUEST_DELAY: Final = "request_delay"
CONF_REQUEST_TIMEOUT: Final = "request_timeout"
CONF_FAILURE_THRESHOLD: Final = "failure_threshold"
CONF_ACTION_CHARGE_POWER: Final = "action_charge_power"
CONF_ACTION_DISCHARGE_POWER: Final = "action_discharge_power"
CONF_SOCKET_LIMIT: Final = "socket_limit"
CONF_CLAMP_NEGATIVE_OFFGRID_POWER: Final = "clamp_negative_offgrid_power"
CONF_SHOW_CAPACITY_DASHBOARD: Final = "show_capacity_dashboard"
CONF_PLUG_ENERGY_IN: Final = "plug_energy_in"
CONF_PLUG_ENERGY_OUT: Final = "plug_energy_out"
CONF_BATTERY_LOW_FOLLOW_CUTOFF: Final = "battery_low_follow_cutoff"
CONF_BATTERY_LOW_SOC: Final = "battery_low_soc"
CONF_SYNC_CLOCK_AT_SETUP: Final = "sync_clock_at_setup"

# Default polling intervals
# Real-time power data (ES.GetMode, ES.GetStatus, EM.GetStatus).
# Every polling interval the options form exposes can be set as low as
# 5 seconds. The defaults below stay 30, 60 and 300. The floor is the
# field minimum only. It does not change the delay between requests.
MIN_POLL_INTERVAL: Final = 5
DEFAULT_POLL_INTERVAL_FAST: Final = 30
DEFAULT_POLL_INTERVAL_MEDIUM: Final = 60  # PV data - changes with sun
DEFAULT_POLL_INTERVAL_SLOW: Final = 300  # WiFi and battery details - rarely change
# Sys.GetInfo changes only when a setting or a firmware version changes.
# Ten minutes keeps the extra UDP off the fast poll, including on HMG-50
# firmware that answers the read.
SYS_INFO_POLL_INTERVAL: Final = 600
# Energy.GetData counters move slowly. Five minutes is enough for the
# Energy dashboard and keeps the extra UDP off the fast poll.
ENERGY_DATA_POLL_INTERVAL: Final = 300
ENERGY_LIFETIME_STALE_SECONDS: Final = 24 * 60 * 60
# Err.Get codes change only when a fault appears or clears. Five minutes
# matches Energy.GetData and keeps the extra UDP off the fast poll.
ERR_GET_POLL_INTERVAL: Final = 300
# Time.Get is a clock check, not a live reading. Fifteen minutes keeps the
# extra UDP off the fast poll, including on HMG-50 firmware that answers it.
TIME_GET_POLL_INTERVAL: Final = 900
DEFAULT_PARALLEL_API_REQUESTS: Final = False
DEFAULT_REQUEST_DELAY: Final = 5.0  # Delay between API requests during polling
DEFAULT_REQUEST_TIMEOUT: Final = 10.0  # Timeout for each API request
DEFAULT_FAILURE_THRESHOLD: Final = 3  # Failures before entities become unavailable
DEFAULT_ACTION_CHARGE_POWER: Final = -1300  # W (negative for charging)
DEFAULT_ACTION_DISCHARGE_POWER: Final = 800  # W (positive for discharging)
DEFAULT_SOCKET_LIMIT: Final = False
DEFAULT_CLAMP_NEGATIVE_OFFGRID_POWER: Final = False
# Off until a user asks for the sidebar. Existing dashboards stay untouched.
DEFAULT_SHOW_CAPACITY_DASHBOARD: Final = False
# Battery-low binary sensor. Follow the discharge cutoff when the device has one.
DEFAULT_BATTERY_LOW_FOLLOW_CUTOFF: Final = True
# Set the device clock once on setup and reload when Time.Set is allowed.
DEFAULT_SYNC_CLOCK_AT_SETUP: Final = True
# Used when the device has no depth-of-discharge setting, and as the manual level.
DEFAULT_BATTERY_LOW_SOC: Final = 15

INITIAL_SETUP_REQUEST_DELAY: Final = 2.0  # Faster delay during first data fetch

# Device power limits (AC charge/discharge) in watts per family.
# Values are maximum absolute power in either direction unless socket limit is enabled.
# Use DeviceFamily so "VenusE" / "Venus E2.0" cannot inherit Venus E 3.x limits
# via substring match (``venuse`` in ``venuse20``).
_FAMILY_POWER_LIMITS: Final[dict[DeviceFamily, int]] = {
    DeviceFamily.VENUS_A: 1500,
    DeviceFamily.VENUS_C: 2500,
    DeviceFamily.VENUS_D: 2200,
    DeviceFamily.VENUS_E: 2500,
    DeviceFamily.VENUS_E2: 2500,
    DeviceFamily.VENUS_E_MINI: 2500,
}

_FAMILY_SOCKET_LIMIT_DEFAULTS: Final[frozenset[DeviceFamily]] = frozenset(
    {
        DeviceFamily.VENUS_C,
        DeviceFamily.VENUS_D,
        DeviceFamily.VENUS_E,
        DeviceFamily.VENUS_E2,
        DeviceFamily.VENUS_E_MINI,
    }
)


def device_default_socket_limit(device_type: str | None) -> bool:
    """Get default socket limit setting for a device type."""
    family = resolve_firmware_profile(device_type, None).family
    return family in _FAMILY_SOCKET_LIMIT_DEFAULTS


def device_supports_pv(device_type: str | None) -> bool:
    """Return PV support through the canonical firmware profile."""
    return resolve_firmware_profile(device_type, None).supports_pv


def selectable_operating_modes(profile: FirmwareProfile) -> list[str]:
    """Return operating-mode select options authorized by the firmware profile."""
    modes = list(OPERATING_MODES) if profile.supports_ups else list(SELECTABLE_BASE_MODES)
    if not profile.supports_passive:
        modes.remove(MODE_PASSIVE)
    return modes


def get_device_power_limits(
    device_type: str | None,
    *,
    socket_limit: bool = False,
) -> tuple[int, int]:
    """Get per-device power limits for charge/discharge.

    Returns:
        (min_charge_power, max_discharge_power)
    """
    family = resolve_firmware_profile(device_type, None).family
    max_abs = _FAMILY_POWER_LIMITS.get(family, MAX_DISCHARGE_POWER)

    min_charge_power = -max_abs
    max_discharge_power = SOCKET_LIMIT_POWER if socket_limit else max_abs
    return min_charge_power, max_discharge_power
