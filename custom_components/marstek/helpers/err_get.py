"""Err.Get polling for firmware that answered the Rev 4.0 probe.

The read runs only after the cached verdict says ``Err.Get`` is supported.
Codes arrive as numbers or hex strings, sometimes as a list. The Rev 4.0
document points at an error-code table that it does not include, so the
stored state is the raw hex code. A failed read never raises, so the rest
of the coordinator poll stays available.
"""

from __future__ import annotations

import logging
from typing import Any, Final, Literal

from ..pymarstek import MarstekUDPClient
from ..pymarstek.command_builder import get_err
from ..pymarstek.const import CMD_ERR_GET
from ..pymarstek.rev40 import parse_error_codes, result_fields
from .rev40_capabilities import (
    MethodVerdict,
    Rev40CapabilityCache,
    classify_probe_reply,
)

_LOGGER = logging.getLogger(__name__)

ErrFetchOutcome = Literal["ok", "unsupported", "transient"]

_FIELD_TO_KEY: Final[tuple[tuple[str, str], ...]] = (
    ("EMS_ERR", "err_ems"),
    ("BMS_ERR", "err_bms"),
    ("INV_ERR", "err_inv"),
    ("MPPT_ERR", "err_mppt"),
)
ERR_CODE_KEYS: Final[tuple[str, ...]] = tuple(key for _field, key in _FIELD_TO_KEY)
# EMS bit 11 is the Ethernet chip (CH395) self-test. It wants chip version 0x4B
# and fails for good on 0x4A, with a working LAN, so it can't count as a fault.
_IGNORED_BITS: Final[dict[str, int]] = {"err_ems": 1 << 11}
ERR_GET_KEYS: Final[frozenset[str]] = frozenset({*ERR_CODE_KEYS, "err_active_count", "err_fault"})


def err_get_supported(cache: Rev40CapabilityCache) -> bool:
    """Return True when the cached Err.Get verdict is supported."""
    return cache.verdict(CMD_ERR_GET) is MethodVerdict.SUPPORTED


def format_error_codes(codes: tuple[int, ...]) -> str:
    """Return codes as lowercase hex, joined when the reply sent a list."""
    return ",".join(f"0x{code:x}" for code in codes)


def err_get_readable(response: Any) -> bool:
    """Return True when the reply contains at least one readable code."""
    fields = result_fields(response)
    return any(parse_error_codes(fields.get(field)) is not None for field, _key in _FIELD_TO_KEY)


def carry_err_get(previous: dict[str, Any] | None, current: dict[str, Any]) -> dict[str, Any]:
    """Copy the last Err.Get values into a fresh status poll."""
    if not previous:
        return current
    for key in ERR_GET_KEYS:
        if key in previous and key not in current:
            current[key] = previous[key]
    return current


def apply_err_get(data: dict[str, Any], response: Any) -> bool:
    """Write raw hex codes, the active count, and the fault flag.

    A field the reply omits keeps its previous value. A field that is
    present but unreadable becomes unknown and is left out of the active
    count, so an old fault cannot keep Fault on. ``_IGNORED_BITS`` stay in the
    raw code but are left out of the count and Fault. Return False, and leave
    the stored values alone, when every present field is unreadable.
    """
    fields = result_fields(response)
    pending: list[tuple[str, str | None]] = []
    readable = False
    for field, key in _FIELD_TO_KEY:
        if field not in fields:
            continue
        codes = parse_error_codes(fields.get(field))
        if codes is None:
            pending.append((key, None))
            continue
        pending.append((key, format_error_codes(codes)))
        readable = True
    if not readable:
        return False
    for key, value in pending:
        data[key] = value
    active = 0
    for key in ERR_CODE_KEYS:
        active += _active_codes(data.get(key), _IGNORED_BITS.get(key, 0))
    data["err_active_count"] = active
    data["err_fault"] = active > 0
    return True


def clear_err_get(data: dict[str, Any]) -> None:
    """Drop Err.Get values after repeated failures."""
    for key in ERR_GET_KEYS:
        data[key] = None


def _active_codes(value: Any, ignored: int = 0) -> int:
    """Count codes with a bit set outside ``ignored``. A negative code is not a fault."""
    if not isinstance(value, str) or not value:
        return 0
    count = 0
    for part in value.split(","):
        codes = parse_error_codes(part)
        if codes is None:
            continue
        count += sum(1 for code in codes if code > 0 and code & ~ignored)
    return count


async def async_fetch_err_get(
    udp_client: MarstekUDPClient,
    host: str,
    port: int,
    timeout: float,
) -> tuple[dict[str, Any] | None, ErrFetchOutcome]:
    """Send Err.Get and classify the reply.

    ``unsupported`` is method-not-found, 424, or 425. Timeouts, ``-32602``,
    and unreadable replies are ``transient``.
    """
    try:
        response = await udp_client.send_request(
            get_err(),
            host,
            port,
            timeout=timeout,
            quiet_on_timeout=True,
        )
    except (TimeoutError, OSError, ValueError) as err:
        _LOGGER.debug("Err.Get to %s failed: %s", host, err)
        return None, "transient"
    verdict = classify_probe_reply(response)
    if verdict is MethodVerdict.UNSUPPORTED:
        _LOGGER.debug("Err.Get to %s is no longer supported", host)
        return None, "unsupported"
    if verdict is not MethodVerdict.SUPPORTED or not isinstance(response, dict):
        _LOGGER.debug("Err.Get to %s returned no result", host)
        return None, "transient"
    if not err_get_readable(response):
        _LOGGER.debug("Err.Get to %s had no readable codes", host)
        return None, "transient"
    return response, "ok"
