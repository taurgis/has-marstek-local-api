"""Time.Get polling and Time.Set for firmware that answered the Rev 4.0 probe.

The Rev 4.0 document sends and returns a naive local clock: year, month,
day, hour, minute and second. It has no timezone field. The integration
treats that clock as Home Assistant local time. The clock offset is device
time minus Home Assistant time, in seconds.

The read runs only after the cached verdict says ``Time.Get`` is supported.
``Time.Set`` follows that verdict, and stays off on Venus E mini. A failed
read never raises, so the rest of the coordinator poll stays available.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Final, Literal

from homeassistant.util import dt as dt_util

from ..firmware_profile import FirmwareProfile
from ..pymarstek import MarstekUDPClient, ValidationError
from ..pymarstek.command_builder import get_time, set_time
from ..pymarstek.const import CMD_TIME_GET, CMD_TIME_SET
from ..pymarstek.rev40 import TimeGet, parse_time_get
from .rev40_capabilities import (
    MethodVerdict,
    Rev40CapabilityCache,
    classify_probe_reply,
)

_LOGGER = logging.getLogger(__name__)

TimeFetchOutcome = Literal["ok", "unsupported", "transient"]

TIME_KEYS: Final[frozenset[str]] = frozenset({"clock_offset"})


def time_get_supported(cache: Rev40CapabilityCache) -> bool:
    """Return True when the cached Time.Get verdict is supported."""
    return cache.verdict(CMD_TIME_GET) is MethodVerdict.SUPPORTED


def time_set_allowed(cache: Rev40CapabilityCache, profile: FirmwareProfile) -> bool:
    """Return True when Time.Set may be sent for this firmware."""
    return cache.write_allowed(CMD_TIME_SET, profile)


def time_get_readable(info: TimeGet) -> bool:
    """Return True when every clock field is present and forms a real time."""
    return clock_datetime(info) is not None


def clock_datetime(info: TimeGet) -> datetime | None:
    """Return the device clock as a naive datetime, or None when it is invalid."""
    values = (info.year, info.month, info.day, info.hour, info.minute, info.second)
    if any(value is None for value in values):
        return None
    year, month, day, hour, minute, second = values
    assert year is not None and month is not None and day is not None
    assert hour is not None and minute is not None and second is not None
    try:
        return datetime(year, month, day, hour, minute, second)
    except ValueError:
        return None


def clock_offset_seconds(info: TimeGet, *, now: datetime | None = None) -> int | None:
    """Return device time minus Home Assistant local time, in whole seconds."""
    device = clock_datetime(info)
    if device is None:
        return None
    local_now = dt_util.as_local(dt_util.now() if now is None else now)
    device_local = device.replace(tzinfo=local_now.tzinfo)
    return int((device_local - local_now).total_seconds())


def carry_device_time(previous: dict[str, Any] | None, current: dict[str, Any]) -> dict[str, Any]:
    """Copy the last clock offset into a fresh status poll."""
    if not previous:
        return current
    for key in TIME_KEYS:
        if key in previous and key not in current:
            current[key] = previous[key]
    return current


def apply_device_time(data: dict[str, Any], info: TimeGet, *, now: datetime | None = None) -> bool:
    """Store the clock offset. Return False when the reply is not a real time."""
    offset = clock_offset_seconds(info, now=now)
    if offset is None:
        return False
    data["clock_offset"] = offset
    return True


def clear_device_time(data: dict[str, Any]) -> None:
    """Drop the clock offset after repeated Time.Get failures."""
    data["clock_offset"] = None


def local_time_params(now: datetime | None = None) -> dict[str, int]:
    """Return Time.Set fields for Home Assistant local time."""
    local_now = dt_util.now() if now is None else dt_util.as_local(now)
    return {
        "year": local_now.year,
        "month": local_now.month,
        "day": local_now.day,
        "hour": local_now.hour,
        "minute": local_now.minute,
        "second": local_now.second,
    }


async def async_fetch_time(
    udp_client: MarstekUDPClient,
    host: str,
    port: int,
    timeout: float,
) -> tuple[TimeGet | None, TimeFetchOutcome]:
    """Send Time.Get and classify the reply.

    ``unsupported`` is method-not-found, 424, or 425. Timeouts, ``-32602``,
    and unreadable replies are ``transient``.
    """
    try:
        response = await udp_client.send_request(
            get_time(),
            host,
            port,
            timeout=timeout,
            quiet_on_timeout=True,
        )
    except (TimeoutError, OSError, ValueError, ValidationError) as err:
        _LOGGER.debug("Time.Get to %s failed: %s", host, err)
        return None, "transient"
    verdict = classify_probe_reply(response)
    if verdict is MethodVerdict.UNSUPPORTED:
        _LOGGER.debug("Time.Get to %s is no longer supported", host)
        return None, "unsupported"
    if verdict is not MethodVerdict.SUPPORTED or not isinstance(response, dict):
        _LOGGER.debug("Time.Get to %s returned no result", host)
        return None, "transient"
    info = parse_time_get(response)
    if not time_get_readable(info):
        _LOGGER.debug("Time.Get to %s had no readable clock", host)
        return None, "transient"
    return info, "ok"


async def async_set_device_time(
    udp_client: MarstekUDPClient,
    host: str,
    port: int,
    timeout: float,
    *,
    now: datetime | None = None,
) -> bool:
    """Send Time.Set with Home Assistant local time. Return True on set_result."""
    try:
        response = await udp_client.send_request(
            set_time(local_time_params(now)),
            host,
            port,
            timeout=timeout,
            quiet_on_timeout=True,
        )
    except (TimeoutError, OSError, ValueError, ValidationError) as err:
        _LOGGER.debug("Time.Set to %s failed: %s", host, err)
        return False
    if not isinstance(response, dict):
        return False
    result = response.get("result")
    return isinstance(result, dict) and result.get("set_result") is True
