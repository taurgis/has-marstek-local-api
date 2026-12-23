"""Probe and cache Marstek Open API Rev 4.0 method support.

At setup the integration asks each Rev 4.0 *read* method once and stores a
final verdict. ``-32601``, ``424`` and ``425`` mean the firmware does not
implement the method. Timeouts and other errors stay unknown so a later
poll can retry. Reset-prone firmware is never probed.

Write-only methods are not sent in this phase. Their gate is:

* ``Time.Set`` follows the ``Time.Get`` verdict, and the Venus E mini
  chapter-4 table (SYS is only DOD, Ble.Adv and Led.Ctrl) keeps it off.
* ``Sys.Reboot``, ``Set.MaxChargePower`` and ``Set.Ver`` follow
  ``Sys.GetInfo``, because that read reports ``set_ver`` and
  ``max_charge_power``. The same Venus E mini table keeps those writes off.
* Venus C/E, Venus A/D list the full SYS, Energy and ERR chapters, so the
  probe verdict is the gate. Unknown families use the probe only.

``Reset.Factory`` and ``Wifi.SetConfig`` stay out of this Rev 4.0 work.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant

from ..const import DEFAULT_REQUEST_TIMEOUT, DEFAULT_UDP_PORT
from ..firmware_profile import DeviceFamily, FirmwareProfile, resolve_firmware_profile
from ..pymarstek import MarstekUDPClient
from ..pymarstek.command_builder import get_energy_data, get_err, get_sys_info, get_time
from ..pymarstek.const import (
    CMD_ENERGY_GET_DATA,
    CMD_ERR_GET,
    CMD_SET_MAX_CHARGE_POWER,
    CMD_SET_VER,
    CMD_SYS_GET_INFO,
    CMD_SYS_REBOOT,
    CMD_TIME_GET,
    CMD_TIME_SET,
)
from .polling import polling_paused

_LOGGER = logging.getLogger(__name__)

REV40_READ_METHODS: Final[tuple[str, ...]] = (
    CMD_SYS_GET_INFO,
    CMD_ENERGY_GET_DATA,
    CMD_ERR_GET,
    CMD_TIME_GET,
)
REV40_WRITE_METHODS: Final[tuple[str, ...]] = (
    CMD_SYS_REBOOT,
    CMD_TIME_SET,
    CMD_SET_MAX_CHARGE_POWER,
    CMD_SET_VER,
)
_WRITE_READ_COUNTERPART: Final[dict[str, str]] = {
    CMD_SYS_REBOOT: CMD_SYS_GET_INFO,
    CMD_SET_MAX_CHARGE_POWER: CMD_SYS_GET_INFO,
    CMD_SET_VER: CMD_SYS_GET_INFO,
    CMD_TIME_SET: CMD_TIME_GET,
}
_READ_BUILDERS: Final[dict[str, Callable[..., str]]] = {
    CMD_SYS_GET_INFO: get_sys_info,
    CMD_ENERGY_GET_DATA: get_energy_data,
    CMD_ERR_GET: get_err,
    CMD_TIME_GET: get_time,
}
_UNSUPPORTED_JSONRPC: Final = -32601
_UNSUPPORTED_STATUS: Final = frozenset({424, 425})
_MINI_BLOCKED_WRITES: Final = frozenset(REV40_WRITE_METHODS)


class MethodVerdict(StrEnum):
    """Cached outcome of one Rev 4.0 read probe."""

    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"
    SKIPPED = "skipped"


@dataclass
class Rev40CapabilityCache:
    """Per-entry Rev 4.0 verdicts, keyed by the firmware ``ver`` they belong to."""

    firmware_version: int | None = None
    probed: bool = False
    skip_reason: str | None = None
    methods: dict[str, MethodVerdict] = field(default_factory=dict)
    _logged_unsupported: set[str] = field(default_factory=set)

    def verdict(self, method: str) -> MethodVerdict:
        """Return the cached verdict, or unknown when the method was not probed."""
        return self.methods.get(method, MethodVerdict.UNKNOWN)

    def signature(self) -> tuple[tuple[str, str], ...]:
        """Return a comparable snapshot of the final and pending verdicts."""
        return tuple((method, self.verdict(method).value) for method in REV40_READ_METHODS)

    def needs_retry(self) -> bool:
        """Return True when a read is still unknown and probing is allowed."""
        if self.skip_reason is not None:
            return False
        return any(self.verdict(method) is MethodVerdict.UNKNOWN for method in REV40_READ_METHODS)

    def write_allowed(self, method: str, profile: FirmwareProfile) -> bool:
        """Return whether a later phase may send this write-only method."""
        if method not in _WRITE_READ_COUNTERPART:
            return False
        if profile.family is DeviceFamily.VENUS_E_MINI and method in _MINI_BLOCKED_WRITES:
            return False
        return self.verdict(_WRITE_READ_COUNTERPART[method]) is MethodVerdict.SUPPORTED

    def diagnostics(self, profile: FirmwareProfile) -> dict[str, Any]:
        """Return the diagnostics section for this cache."""
        return {
            "firmware_version": self.firmware_version,
            "probed": self.probed,
            "skip_reason": self.skip_reason,
            "methods": {method: self.verdict(method).value for method in REV40_READ_METHODS},
            "writes": {
                method: self.write_allowed(method, profile) for method in REV40_WRITE_METHODS
            },
        }


def classify_probe_reply(response: Any) -> MethodVerdict:
    """Classify one probe reply as supported, unsupported, or unknown."""
    if not isinstance(response, dict):
        return MethodVerdict.UNKNOWN
    error = response.get("error")
    if isinstance(error, dict):
        if _error_means_unsupported(error):
            return MethodVerdict.UNSUPPORTED
        return MethodVerdict.UNKNOWN
    if isinstance(response.get("result"), dict):
        return MethodVerdict.SUPPORTED
    return MethodVerdict.UNKNOWN


def _error_means_unsupported(error: dict[str, Any]) -> bool:
    """Return True for method-not-found, 424 and 425 in code or data."""
    code = error.get("code")
    data = error.get("data")
    if code == _UNSUPPORTED_JSONRPC or code in _UNSUPPORTED_STATUS:
        return True
    return data in _UNSUPPORTED_STATUS


def _empty_cache(profile: FirmwareProfile, *, skip_reason: str | None) -> Rev40CapabilityCache:
    """Return a cache with every read marked unknown or skipped."""
    verdict = MethodVerdict.SKIPPED if skip_reason else MethodVerdict.UNKNOWN
    return Rev40CapabilityCache(
        firmware_version=profile.firmware_version,
        probed=skip_reason is not None,
        skip_reason=skip_reason,
        methods=dict.fromkeys(REV40_READ_METHODS, verdict),
    )


def _request_timeout(entry: ConfigEntry) -> float:
    """Return the configured request timeout."""
    raw = entry.options.get("request_timeout", DEFAULT_REQUEST_TIMEOUT)
    try:
        return float(raw)
    except (TypeError, ValueError):
        return float(DEFAULT_REQUEST_TIMEOUT)


async def async_probe_rev40_capabilities(
    udp_client: MarstekUDPClient,
    entry: ConfigEntry,
    profile: FirmwareProfile,
    cache: Rev40CapabilityCache,
    *,
    pause: bool,
) -> Rev40CapabilityCache:
    """Probe unknown Rev 4.0 reads one at a time and update *cache*.

    A firmware-version change starts a fresh cache. Reset-prone firmware is
    recorded as skipped and never sent a probe.
    """
    if profile.openapi_reset_prone:
        skipped = _empty_cache(profile, skip_reason="reset_prone")
        cache.firmware_version = skipped.firmware_version
        cache.probed = True
        cache.skip_reason = skipped.skip_reason
        cache.methods = skipped.methods
        return cache

    if cache.firmware_version != profile.firmware_version or cache.skip_reason is not None:
        fresh = _empty_cache(profile, skip_reason=None)
        cache.firmware_version = fresh.firmware_version
        cache.probed = False
        cache.skip_reason = None
        cache.methods = fresh.methods
        cache._logged_unsupported.clear()

    host = entry.data.get(CONF_HOST)
    if not isinstance(host, str) or not host:
        return cache
    port = int(entry.data.get(CONF_PORT, DEFAULT_UDP_PORT))
    timeout = _request_timeout(entry)

    async def _run() -> None:
        for method in REV40_READ_METHODS:
            if cache.verdict(method) is not MethodVerdict.UNKNOWN:
                continue
            verdict = await _async_probe_one(udp_client, host, port, timeout, method)
            cache.methods[method] = verdict
            if verdict is MethodVerdict.UNSUPPORTED and method not in cache._logged_unsupported:
                cache._logged_unsupported.add(method)
                _LOGGER.debug(
                    "Device %s does not support %s; caching unsupported",
                    host,
                    method,
                )

    if pause:
        async with polling_paused(udp_client, host):
            await _run()
    else:
        await _run()

    cache.probed = not cache.needs_retry()
    return cache


async def _async_probe_one(
    udp_client: MarstekUDPClient,
    host: str,
    port: int,
    timeout: float,
    method: str,
) -> MethodVerdict:
    """Send one read probe and classify the outcome."""
    try:
        message = _READ_BUILDERS[method]()
        response = await udp_client.send_request(
            message,
            host,
            port,
            timeout=timeout,
            quiet_on_timeout=True,
        )
    except TimeoutError:
        _LOGGER.debug("Rev 4.0 probe %s to %s timed out; will retry", method, host)
        return MethodVerdict.UNKNOWN
    except (OSError, ValueError) as err:
        _LOGGER.debug(
            "Rev 4.0 probe %s to %s failed (%s); will retry",
            method,
            host,
            type(err).__name__,
        )
        return MethodVerdict.UNKNOWN
    verdict = classify_probe_reply(response)
    if verdict is MethodVerdict.UNKNOWN:
        _LOGGER.debug(
            "Rev 4.0 probe %s to %s returned a transient error; will retry",
            method,
            host,
        )
    return verdict


def profile_from_entry(entry: ConfigEntry) -> FirmwareProfile:
    """Resolve the firmware profile stored on a config entry."""
    return resolve_firmware_profile(entry.data.get("device_type"), entry.data.get("version"))


async def async_reprobe_after_firmware_change(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Re-probe after ``ver`` changes and reload when the verdict set moves."""
    if entry.state is not ConfigEntryState.LOADED:
        return
    runtime = getattr(entry, "runtime_data", None)
    coordinator = getattr(runtime, "coordinator", None)
    cache = getattr(coordinator, "rev40", None)
    udp_client = getattr(coordinator, "udp_client", None)
    if not isinstance(cache, Rev40CapabilityCache) or udp_client is None:
        return

    previous = cache.signature()
    profile = profile_from_entry(entry)
    await async_probe_rev40_capabilities(
        udp_client,
        entry,
        profile,
        cache,
        pause=True,
    )
    if cache.signature() == previous:
        return
    if cache.needs_retry():
        return
    _LOGGER.info(
        "Rev 4.0 capabilities changed for %s after firmware %s; reloading",
        entry.title,
        profile.firmware_version,
    )
    hass.async_create_task(
        hass.config_entries.async_reload(entry.entry_id),
        f"Marstek Rev 4.0 capability reload {entry.entry_id}",
    )
