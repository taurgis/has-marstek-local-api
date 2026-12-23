"""Energy.GetData polling for firmware that answered the Rev 4.0 probe.

The read runs only after the cached verdict says ``Energy.GetData`` is
supported. Counters arrive in 0.01 kWh and are stored as kWh. A failed
read never raises, so the rest of the coordinator poll stays available.
"""

from __future__ import annotations

import logging
from typing import Any, Final, Literal

from ..pymarstek import MarstekUDPClient
from ..pymarstek.command_builder import get_energy_data
from ..pymarstek.const import CMD_ENERGY_GET_DATA
from ..pymarstek.rev40 import EnergyGetData, parse_energy_get_data
from .rev40_capabilities import (
    MethodVerdict,
    Rev40CapabilityCache,
    classify_probe_reply,
)

_LOGGER = logging.getLogger(__name__)

EnergyFetchOutcome = Literal["ok", "unsupported", "transient"]

_LIFETIME_KEYS: Final[tuple[str, ...]] = ("energy_total_charge", "energy_total_discharge")
PERIOD_ENERGY_KEYS: Final[tuple[str, ...]] = (
    "energy_day_charge",
    "energy_day_discharge",
    "energy_mon_charge",
    "energy_mon_discharge",
)
_GLITCH_KEYS: Final[tuple[str, ...]] = tuple(f"{key}_glitch" for key in _LIFETIME_KEYS)

ENERGY_DATA_KEYS: Final[frozenset[str]] = frozenset(
    {*_LIFETIME_KEYS, *PERIOD_ENERGY_KEYS, *_GLITCH_KEYS}
)

_FIELD_TO_KEY: Final[tuple[tuple[str, str], ...]] = (
    ("day_charge", "energy_day_charge"),
    ("day_discharge", "energy_day_discharge"),
    ("mon_charge", "energy_mon_charge"),
    ("mon_discharge", "energy_mon_discharge"),
    ("total_charge", "energy_total_charge"),
    ("total_discharge", "energy_total_discharge"),
)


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


def apply_energy_data(data: dict[str, Any], info: EnergyGetData) -> dict[str, Any]:
    """Write Energy.GetData counters into coordinator data as kWh.

    Day and month counters are stored as reported, including a drop, so
    Home Assistant can treat that drop as a ``total_increasing`` reset.
    A lifetime counter ignores one implausible 0 or missing reading when
    the previous value was above 0, and accepts that reading when the
    next read repeats it.
    """
    converted = info.as_kwh()
    for field, key in _FIELD_TO_KEY:
        value = converted[field]
        if key in _LIFETIME_KEYS:
            _apply_lifetime(data, key, value)
            continue
        if value is None or value < 0:
            continue
        data[key] = value
    return data


def clear_period_energy(data: dict[str, Any]) -> None:
    """Drop day and month counters after repeated Energy.GetData failures."""
    for key in PERIOD_ENERGY_KEYS:
        data[key] = None


def clear_lifetime_energy(data: dict[str, Any]) -> bool:
    """Drop lifetime counters after a day without a successful read.

    Return True when a stored total was cleared.
    """
    changed = False
    for key in _LIFETIME_KEYS:
        if data.get(key) is not None:
            data[key] = None
            changed = True
    return changed


def _apply_lifetime(data: dict[str, Any], key: str, value: float | None) -> None:
    """Store one lifetime counter, holding a single implausible reading."""
    previous = data.get(key)
    glitch_key = f"{key}_glitch"
    implausible = (
        isinstance(previous, (int, float))
        and not isinstance(previous, bool)
        and previous > 0
        and (value is None or value <= 0)
    )
    if implausible:
        if data.get(glitch_key):
            data[key] = 0.0 if value == 0 else None
            data.pop(glitch_key, None)
            return
        data[glitch_key] = True
        return
    data.pop(glitch_key, None)
    if value is None or value < 0:
        return
    data[key] = value


async def async_fetch_energy_data(
    udp_client: MarstekUDPClient,
    host: str,
    port: int,
    timeout: float,
) -> tuple[EnergyGetData | None, EnergyFetchOutcome]:
    """Send Energy.GetData and classify the reply.

    ``unsupported`` is method-not-found, 424, or 425. Timeouts, ``-32602``,
    and unreadable replies are ``transient``.
    """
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
        return None, "transient"
    verdict = classify_probe_reply(response)
    if verdict is MethodVerdict.UNSUPPORTED:
        _LOGGER.debug("Energy.GetData to %s is no longer supported", host)
        return None, "unsupported"
    if verdict is not MethodVerdict.SUPPORTED or not isinstance(response, dict):
        _LOGGER.debug("Energy.GetData to %s returned no result", host)
        return None, "transient"
    info = parse_energy_get_data(response)
    if not energy_data_readable(info):
        _LOGGER.debug("Energy.GetData to %s had no readable counters", host)
        return None, "transient"
    return info, "ok"
