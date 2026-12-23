"""Rev 4.0 Open API replies for the firmware 152 mock profile.

Existing Control profiles keep answering ``-32601`` for these methods.
Firmware generation 152 and newer answers the Rev 4.0 reads and writes
with the field names and units in the Rev 4.0 spec.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from custom_components.marstek.firmware_profile import FirmwareProfile

from .handlers import handle_invalid_params, handle_sys_write

REV40_MIN_GENERATION = 152
REV40_METHODS = frozenset(
    {
        "Sys.GetInfo",
        "Energy.GetData",
        "Err.Get",
        "Time.Get",
        "Time.Set",
        "Sys.Reboot",
        "Set.MaxChargePower",
    }
)
_SET_VER_CODES = frozenset(range(6))
_SET_VER_WATTS = {2500: 0, 800: 1, 600: 2, 2200: 3, 1200: 4, 1500: 5}
_REBOOT_TYPES = frozenset({1, 2, 3})


def supports_rev40(profile: FirmwareProfile) -> bool:
    """Return whether this mock image serves the Rev 4.0 methods."""
    generation = profile.control_generation
    return generation is not None and generation >= REV40_MIN_GENERATION


def _wh_to_centi_kwh(watt_hours: Any) -> int:
    """Convert a watt-hour total to the Energy.GetData 0.01 kWh unit."""
    try:
        value = float(watt_hours)
    except (TypeError, ValueError):
        return 0
    return max(0, int(value / 10.0))


class Rev40State:
    """Mutable Rev 4.0 settings remembered by one mock device."""

    def __init__(self, clock_offset_seconds: float = 0) -> None:
        self.set_ver = 0
        self.max_charge_power = 2500
        self.clock_offset = timedelta(seconds=clock_offset_seconds)
        self.reboot_type: int | None = None
        self._err_ticks = 0
        # None keeps the alternating spec example. A set value is returned as-is.
        self.ems_err: Any = None
        self.bms_err: Any = "0x0"
        self.inv_err: Any = "0x0"
        self.mppt_err: Any = "0x0"
        self._energy_day: str | None = None
        self._energy_month: str | None = None
        self._day_charge_base = 0
        self._day_discharge_base = 0
        self._mon_charge_base = 0
        self._mon_discharge_base = 0

    def now(self) -> datetime:
        """Return the mock device clock."""
        return datetime.now() + self.clock_offset

    def set_clock(self, params: dict[str, Any]) -> bool:
        """Apply a Time.Set payload. Return False when a field is invalid."""
        try:
            target = datetime(
                int(params["year"]),
                int(params["month"]),
                int(params["day"]),
                int(params["hour"]),
                int(params["minute"]),
                int(params["second"]),
            )
        except (KeyError, TypeError, ValueError):
            return False
        self.clock_offset = target - datetime.now()
        return True

    def next_ems_error(self) -> str:
        """Return a changing EMS error code in the spec's hex-string form."""
        self._err_ticks += 1
        return "0x800" if self._err_ticks % 2 else "0x0"


def handle_rev40(
    method: str,
    request_id: int,
    src: str,
    params: dict[str, Any],
    state: dict[str, Any],
    rev40: Rev40State,
    *,
    dod: int | None,
    ble_advertising: int | None,
    led_state: int | None,
    firmware_ver: int,
) -> dict[str, Any]:
    """Dispatch one Rev 4.0 method."""
    if method == "Sys.GetInfo":
        return _sys_get_info(
            request_id,
            src,
            rev40,
            dod=dod,
            ble_advertising=ble_advertising,
            led_state=led_state,
            firmware_ver=firmware_ver,
        )
    if method == "Energy.GetData":
        return _energy_get_data(request_id, src, state, rev40)
    if method == "Err.Get":
        return {
            "id": request_id,
            "src": src,
            "result": {
                "id": 0,
                "EMS_ERR": rev40.ems_err if rev40.ems_err is not None else rev40.next_ems_error(),
                "BMS_ERR": rev40.bms_err,
                "INV_ERR": rev40.inv_err,
                "MPPT_ERR": rev40.mppt_err,
            },
        }
    if method == "Time.Get":
        clock = rev40.now()
        return {
            "id": request_id,
            "src": src,
            "result": {
                "id": 0,
                "year": clock.year,
                "month": clock.month,
                "day": clock.day,
                "hour": clock.hour,
                "minute": clock.minute,
                "second": clock.second,
            },
        }
    if method == "Time.Set":
        if not rev40.set_clock(params):
            return handle_invalid_params(request_id, src)
        return handle_sys_write(request_id, src)
    if method == "Sys.Reboot":
        reboot_type = params.get("type")
        if reboot_type not in _REBOOT_TYPES:
            return handle_invalid_params(request_id, src)
        rev40.reboot_type = int(reboot_type)
        return handle_sys_write(request_id, src)
    if method == "Set.MaxChargePower":
        power = params.get("power")
        if isinstance(power, bool) or not isinstance(power, int) or power < 0:
            return handle_invalid_params(request_id, src)
        rev40.max_charge_power = power
        return handle_sys_write(request_id, src)
    return handle_invalid_params(request_id, src)


def remember_set_ver(rev40: Rev40State, params: dict[str, Any]) -> bool:
    """Store a Set.Ver code when the mock accepts that write."""
    version = params.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        return False
    if version in _SET_VER_CODES:
        rev40.set_ver = version
        return True
    mapped = _SET_VER_WATTS.get(version)
    if mapped is None:
        return False
    rev40.set_ver = mapped
    return True


def _sys_get_info(
    request_id: int,
    src: str,
    rev40: Rev40State,
    *,
    dod: int | None,
    ble_advertising: int | None,
    led_state: int | None,
    firmware_ver: int,
) -> dict[str, Any]:
    """Return the Sys.GetInfo field table."""
    return {
        "id": request_id,
        "src": src,
        "result": {
            "id": 0,
            "dod": 88 if dod is None else dod,
            "ble_state": 0,
            "ble_adv_en": 0 if ble_advertising is None else ble_advertising,
            "led_state": 1 if led_state is None else led_state,
            "ems_app_ver": firmware_ver,
            "boot_ver": 18,
            "set_ver": rev40.set_ver,
            "bms_ver": 115,
            "inv_ver": 2111,
            "max_charge_power": rev40.max_charge_power,
        },
    }


def _energy_get_data(
    request_id: int,
    src: str,
    state: dict[str, Any],
    rev40: Rev40State,
) -> dict[str, Any]:
    """Return Energy.GetData counters in 0.01 kWh from live simulator totals.

    Day and month counters follow the mock clock and reset when that period
    rolls over. Lifetime totals only increase.
    """
    charged = _wh_to_centi_kwh(state.get("total_grid_input_energy", 0))
    discharged = _wh_to_centi_kwh(state.get("total_grid_output_energy", 0))
    clock = rev40.now()
    day = clock.date().isoformat()
    month = f"{clock.year:04d}-{clock.month:02d}"
    if rev40._energy_day != day:
        rev40._energy_day = day
        rev40._day_charge_base = charged
        rev40._day_discharge_base = discharged
    if rev40._energy_month != month:
        rev40._energy_month = month
        rev40._mon_charge_base = charged
        rev40._mon_discharge_base = discharged
    return {
        "id": request_id,
        "src": src,
        "result": {
            "id": 0,
            "day_charge": max(0, charged - rev40._day_charge_base),
            "day_discharge": max(0, discharged - rev40._day_discharge_base),
            "mon_charge": max(0, charged - rev40._mon_charge_base),
            "mon_discharge": max(0, discharged - rev40._mon_discharge_base),
            "total_charge": charged,
            "total_discharge": discharged,
        },
    }
