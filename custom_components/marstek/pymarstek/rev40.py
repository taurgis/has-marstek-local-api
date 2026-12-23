"""Typed parsers for Marstek Open API Rev 4.0 read methods.

The Rev 4.0 tables and examples disagree on a few wire types: ``Err.Get``
lists error codes as numbers while the example sends hex strings such as
``"0x800"``, and ``Sys.GetInfo`` reports ``set_ver`` as the integer codes
0-5. These parsers accept either shape and drop values they cannot read,
so a later phase can consume one typed object per method.

Energy.GetData counters stay in the documented 0.01 kWh unit. Callers that
need kilowatt-hours multiply by ``ENERGY_GETDATA_KWH``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

ENERGY_GETDATA_KWH: Final = 0.01
SET_VER_CODES: Final = frozenset(range(6))

_SYS_GETINFO_INT_FIELDS: Final = (
    "dod",
    "ble_state",
    "ble_adv_en",
    "led_state",
    "ems_app_ver",
    "boot_ver",
    "set_ver",
    "bms_ver",
    "inv_ver",
    "max_charge_power",
)
_ENERGY_FIELDS: Final = (
    "day_charge",
    "day_discharge",
    "mon_charge",
    "mon_discharge",
    "total_charge",
    "total_discharge",
)
_ERR_FIELDS: Final = ("EMS_ERR", "BMS_ERR", "INV_ERR", "MPPT_ERR")
_TIME_FIELDS: Final = ("year", "month", "day", "hour", "minute", "second")


def result_fields(response: Any) -> dict[str, Any]:
    """Return the JSON-RPC ``result`` object, or an empty mapping."""
    if not isinstance(response, dict):
        return {}
    result = response.get("result")
    if not isinstance(result, dict):
        return {}
    return result


def parse_int(value: Any) -> int | None:
    """Return an int from a JSON number or a decimal / hex string."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return int(text, 0)
        except ValueError:
            return None
    return None


def parse_error_codes(value: Any) -> tuple[int, ...] | None:
    """Return Err.Get codes from a number, a hex string, or a list of those.

    An empty string, ``0``, and ``0x0`` are a clear code. A missing or
    unreadable value returns None. An empty list is a clear code.
    """
    if isinstance(value, list):
        if not value:
            return (0,)
        codes: list[int] = []
        for item in value:
            parsed = _parse_one_error_code(item)
            if parsed is None:
                return None
            codes.append(parsed)
        return tuple(codes)
    parsed = _parse_one_error_code(value)
    if parsed is None:
        return None
    return (parsed,)


def parse_error_code(value: Any) -> int | None:
    """Return the first Err.Get code from a number, hex string, or list."""
    codes = parse_error_codes(value)
    if codes is None:
        return None
    return codes[0]


def _parse_one_error_code(value: Any) -> int | None:
    """Return one code. An empty string is the clear code 0."""
    if isinstance(value, str) and not value.strip():
        return 0
    return parse_int(value)


@dataclass(frozen=True, slots=True)
class SysGetInfo:
    """Parsed ``Sys.GetInfo`` payload. Missing fields stay ``None``."""

    dod: int | None = None
    ble_state: int | None = None
    ble_adv_en: int | None = None
    led_state: int | None = None
    ems_app_ver: int | None = None
    boot_ver: int | None = None
    set_ver: int | None = None
    bms_ver: int | None = None
    inv_ver: int | None = None
    max_charge_power: int | None = None


@dataclass(frozen=True, slots=True)
class EnergyGetData:
    """Parsed ``Energy.GetData`` counters in 0.01 kWh."""

    day_charge: int | None = None
    day_discharge: int | None = None
    mon_charge: int | None = None
    mon_discharge: int | None = None
    total_charge: int | None = None
    total_discharge: int | None = None

    def as_kwh(self) -> dict[str, float | None]:
        """Return the same counters converted to kWh."""
        converted: dict[str, float | None] = {}
        for field in _ENERGY_FIELDS:
            raw = getattr(self, field)
            converted[field] = None if raw is None else raw * ENERGY_GETDATA_KWH
        return converted


@dataclass(frozen=True, slots=True)
class ErrGet:
    """Parsed ``Err.Get`` codes as integers."""

    ems_err: int | None = None
    bms_err: int | None = None
    inv_err: int | None = None
    mppt_err: int | None = None


@dataclass(frozen=True, slots=True)
class TimeGet:
    """Parsed ``Time.Get`` clock fields."""

    year: int | None = None
    month: int | None = None
    day: int | None = None
    hour: int | None = None
    minute: int | None = None
    second: int | None = None


def sys_info_readable(info: SysGetInfo) -> bool:
    """Return True when the parsed reply contains at least one field."""
    return any(
        getattr(info, field) is not None
        for field in (
            "dod",
            "ble_state",
            "ble_adv_en",
            "led_state",
            "ems_app_ver",
            "boot_ver",
            "set_ver",
            "bms_ver",
            "inv_ver",
            "max_charge_power",
        )
    )


def parse_sys_get_info(response: Any) -> SysGetInfo:
    """Parse a ``Sys.GetInfo`` reply, including the spec example."""
    fields = result_fields(response)
    values = {name: parse_int(fields.get(name)) for name in _SYS_GETINFO_INT_FIELDS}
    set_ver = values["set_ver"]
    if set_ver is not None and set_ver not in SET_VER_CODES:
        values["set_ver"] = None
    return SysGetInfo(**values)


def parse_energy_get_data(response: Any) -> EnergyGetData:
    """Parse an ``Energy.GetData`` reply. Counters stay in 0.01 kWh."""
    fields = result_fields(response)
    return EnergyGetData(**{name: parse_int(fields.get(name)) for name in _ENERGY_FIELDS})


def parse_err_get(response: Any) -> ErrGet:
    """Parse an ``Err.Get`` reply from numbers or hex strings."""
    fields = result_fields(response)
    return ErrGet(
        ems_err=parse_error_code(fields.get("EMS_ERR")),
        bms_err=parse_error_code(fields.get("BMS_ERR")),
        inv_err=parse_error_code(fields.get("INV_ERR")),
        mppt_err=parse_error_code(fields.get("MPPT_ERR")),
    )


def parse_time_get(response: Any) -> TimeGet:
    """Parse a ``Time.Get`` reply."""
    fields = result_fields(response)
    return TimeGet(**{name: parse_int(fields.get(name)) for name in _TIME_FIELDS})
