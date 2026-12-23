"""Energy.GetData polling for firmware that answered the Rev 4.0 probe.

The read runs only after the cached verdict says ``Energy.GetData`` is
supported. Counters arrive in 0.01 kWh and are stored as kWh. A failed
read keeps the previous values and never raises, so the rest of the
coordinator poll stays available.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Final

from homeassistant.util import dt as dt_util

from ..pymarstek import MarstekUDPClient
from ..pymarstek.command_builder import get_energy_data
from ..pymarstek.const import CMD_ENERGY_GET_DATA
from ..pymarstek.rev40 import EnergyGetData, parse_energy_get_data
from .rev40_capabilities import MethodVerdict, Rev40CapabilityCache

_LOGGER = logging.getLogger(__name__)

ENERGY_DATA_KEYS: Final[frozenset[str]] = frozenset(
    {
        "energy_day_charge",
        "energy_day_discharge",
        "energy_mon_charge",
        "energy_mon_discharge",
        "energy_total_charge",
        "energy_total_discharge",
        "energy_day_reset",
        "energy_month_reset",
        "energy_day_period",
        "energy_month_period",
        "energy_day_reset_values",
        "energy_month_reset_values",
    }
)

_FIELD_TO_KEY: Final[tuple[tuple[str, str], ...]] = (
    ("day_charge", "energy_day_charge"),
    ("day_discharge", "energy_day_discharge"),
    ("mon_charge", "energy_mon_charge"),
    ("mon_discharge", "energy_mon_discharge"),
    ("total_charge", "energy_total_charge"),
    ("total_discharge", "energy_total_discharge"),
)

_LIFETIME_KEYS: Final[frozenset[str]] = frozenset({"energy_total_charge", "energy_total_discharge"})
_DAY_KEYS: Final[tuple[str, ...]] = ("energy_day_charge", "energy_day_discharge")
_MONTH_KEYS: Final[tuple[str, ...]] = ("energy_mon_charge", "energy_mon_discharge")


def energy_getdata_supported(cache: Rev40CapabilityCache) -> bool:
    """Return True when the cached Energy.GetData verdict is supported."""
    return cache.verdict(CMD_ENERGY_GET_DATA) is MethodVerdict.SUPPORTED


def energy_data_readable(info: EnergyGetData) -> bool:
    """Return True when the parsed reply contains at least one counter."""
    return any(getattr(info, field) is not None for field, _key in _FIELD_TO_KEY)


def carry_energy_data(previous: dict[str, Any] | None, current: dict[str, Any]) -> dict[str, Any]:
    """Copy the last Energy.GetData values into a fresh status poll."""
    if not previous:
        return current
    for key in ENERGY_DATA_KEYS:
        if key in previous and key not in current:
            current[key] = previous[key]
    return current


def apply_energy_data(
    data: dict[str, Any],
    info: EnergyGetData,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Write Energy.GetData counters into coordinator data as kWh.

    Lifetime totals stay monotonic: a lower reading keeps the previous
    value. Day and month totals may fall when the period rolls over, and
    that drop updates ``last_reset``.
    """
    moment = now or dt_util.now()
    converted = info.as_kwh()
    for field, key in _FIELD_TO_KEY:
        value = converted[field]
        if value is None or value < 0:
            continue
        previous = data.get(key)
        if key in _LIFETIME_KEYS and isinstance(previous, (int, float)) and value < previous:
            continue
        data[key] = value
    _update_period_reset(data, moment, period="day", keys=_DAY_KEYS, reset_key="energy_day_reset")
    _update_period_reset(
        data,
        moment,
        period="month",
        keys=_MONTH_KEYS,
        reset_key="energy_month_reset",
    )
    return data


def _update_period_reset(
    data: dict[str, Any],
    moment: datetime,
    *,
    period: str,
    keys: tuple[str, ...],
    reset_key: str,
) -> None:
    """Record when the current day or month meter cycle started."""
    marker_key = "energy_day_period" if period == "day" else "energy_month_period"
    marker = _period_marker(moment, period)
    previous_marker = data.get(marker_key)
    dropped = previous_marker == marker and _period_dropped(data, keys)
    if previous_marker != marker or reset_key not in data:
        data[marker_key] = marker
        data[reset_key] = _period_start(moment, period)
    elif dropped:
        data[reset_key] = moment
    data[f"{reset_key}_values"] = {key: data.get(key) for key in keys}


def _period_dropped(data: dict[str, Any], keys: tuple[str, ...]) -> bool:
    """Return True when a period counter fell inside the same period."""
    values_key = "energy_day_reset_values" if keys == _DAY_KEYS else "energy_month_reset_values"
    stored = data.get(values_key)
    if not isinstance(stored, dict):
        return False
    for key in keys:
        previous = stored.get(key)
        current = data.get(key)
        if (
            isinstance(previous, (int, float))
            and isinstance(current, (int, float))
            and current < previous
        ):
            return True
    return False


def _period_marker(moment: datetime, period: str) -> str:
    """Return the local day or month this reading belongs to."""
    local = dt_util.as_local(moment)
    if period == "month":
        return f"{local.year:04d}-{local.month:02d}"
    return local.date().isoformat()


def _period_start(moment: datetime, period: str) -> datetime:
    """Return local midnight at the start of the day or month."""
    local = dt_util.as_local(moment)
    if period == "month":
        return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


async def async_fetch_energy_data(
    udp_client: MarstekUDPClient,
    host: str,
    port: int,
    timeout: float,
) -> EnergyGetData | None:
    """Send Energy.GetData and parse it. Return None when the read fails."""
    try:
        response = await udp_client.send_request(
            get_energy_data(),
            host,
            port,
            timeout=timeout,
            quiet_on_timeout=True,
        )
    except (TimeoutError, OSError, ValueError) as err:
        _LOGGER.debug("Energy.GetData to %s failed: %s", host, err)
        return None
    if not isinstance(response, dict) or "error" in response:
        _LOGGER.debug("Energy.GetData to %s returned no result", host)
        return None
    info = parse_energy_get_data(response)
    if not energy_data_readable(info):
        _LOGGER.debug("Energy.GetData to %s had no readable counters", host)
        return None
    return info
