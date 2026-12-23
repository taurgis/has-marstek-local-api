"""Probe and cache Marstek Open API Rev 4.0 method support.

After the first refresh the integration asks each Rev 4.0 *read* method and
stores a final verdict. ``-32601``, ``424`` and ``425`` mean the firmware
does not implement the method. A non-dict result is a final ``malformed``
verdict. Timeouts and other JSON-RPC errors stay unknown, the current round
stops, and a later poll retries one method after exponential backoff.
Three consecutive timeouts or transient errors store a final ``no_reply``
verdict. Reset-prone firmware is never probed.

The setup path does not wait for these reads. They run in a background task
with a short fixed timeout, one at a time, while polling is paused.

Write-only methods are not probed. Their gate is:

* ``Time.Set`` follows the ``Time.Get`` verdict, and the Venus E mini
  chapter-4 table (SYS is only DOD, Ble.Adv and Led.Ctrl) keeps it off.
* ``Sys.Reboot`` follows the ``Sys.GetInfo`` verdict. Only the EMS target
  is sent. The same Venus E mini table keeps that write off.
* ``Set.MaxChargePower`` and ``Set.Ver`` follow ``Sys.GetInfo``, because
  that read reports ``set_ver`` and ``max_charge_power``. The same Venus E
  mini table keeps those writes off.
* Venus C/E, Venus A/D list the full SYS, Energy and ERR chapters, so the
  probe verdict is the gate. Unknown families use the probe only.

``Reset.Factory`` and ``Wifi.SetConfig`` stay out of this Rev 4.0 work.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store

from ..const import DEFAULT_UDP_PORT, DOMAIN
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
PROBE_TIMEOUT_SECONDS: Final = 2.5
RETRY_BACKOFF_INITIAL: Final = 300.0
RETRY_BACKOFF_MAX: Final = 3600.0
NO_REPLY_AFTER: Final = 3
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
_FINAL_VERDICTS: Final = frozenset(
    {
        "supported",
        "unsupported",
        "skipped",
        "no_reply",
        "malformed",
    }
)
_STORE_VERSION: Final = 1


class MethodVerdict(StrEnum):
    """Cached outcome of one Rev 4.0 read probe."""

    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"
    SKIPPED = "skipped"
    NO_REPLY = "no_reply"
    MALFORMED = "malformed"


def rev40_storage_key(entry_id: str) -> str:
    """Return the Store key for one config entry's Rev 4.0 verdicts."""
    return f"{DOMAIN}.rev40.{entry_id}"


def _rev40_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the verdict store for one config entry."""
    return Store(hass, _STORE_VERSION, rev40_storage_key(entry_id))


@dataclass
class Rev40CapabilityCache:
    """Per-entry Rev 4.0 verdicts, keyed by the firmware ``ver`` they belong to."""

    firmware_version: int | None = None
    probed: bool = False
    skip_reason: str | None = None
    methods: dict[str, MethodVerdict] = field(default_factory=dict)
    consecutive_timeouts: int = 0
    retry_backoff: float = RETRY_BACKOFF_INITIAL
    next_retry_at: float = 0.0
    setup_settled: bool = False
    # Last successful Sys.GetInfo reply from the probe. Not persisted: a
    # restored verdict reads the device again instead of reusing this.
    sys_info_reply: dict[str, Any] | None = None
    # Last successful Energy.GetData reply from the probe. Not persisted.
    energy_reply: dict[str, Any] | None = None
    # Last successful Err.Get reply from the probe. Not persisted.
    err_reply: dict[str, Any] | None = None
    # Last successful Time.Get reply from the probe. Not persisted.
    time_reply: dict[str, Any] | None = None
    _logged_unsupported: set[str] = field(default_factory=set)

    def verdict(self, method: str) -> MethodVerdict:
        """Return the cached verdict, or unknown when the method was not probed."""
        return self.methods.get(method, MethodVerdict.UNKNOWN)

    def final_verdicts(self) -> dict[str, MethodVerdict]:
        """Return verdicts that will not change until firmware or a reload."""
        return {
            method: verdict
            for method in REV40_READ_METHODS
            if (verdict := self.verdict(method)).value in _FINAL_VERDICTS
        }

    def needs_retry(self) -> bool:
        """Return True when a read is still unknown and probing is allowed."""
        if self.skip_reason is not None:
            return False
        return any(self.verdict(method) is MethodVerdict.UNKNOWN for method in REV40_READ_METHODS)

    def retry_due(self, now: float) -> bool:
        """Return True when a later poll may send the next single retry."""
        return self.needs_retry() and now >= self.next_retry_at

    def note_unsupported(self, method: str) -> bool:
        """Record the first unsupported log for *method*. Return True once."""
        if method in self._logged_unsupported:
            return False
        self._logged_unsupported.add(method)
        return True

    def copy(self) -> Rev40CapabilityCache:
        """Return an independent snapshot of this cache."""
        clone = Rev40CapabilityCache(
            firmware_version=self.firmware_version,
            probed=self.probed,
            skip_reason=self.skip_reason,
            methods=dict(self.methods),
            consecutive_timeouts=self.consecutive_timeouts,
            retry_backoff=self.retry_backoff,
            next_retry_at=self.next_retry_at,
            setup_settled=self.setup_settled,
        )
        clone._logged_unsupported = set(self._logged_unsupported)
        return clone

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
    """Classify one probe reply as supported, unsupported, malformed, or unknown."""
    if not isinstance(response, dict):
        return MethodVerdict.MALFORMED
    error = response.get("error")
    if isinstance(error, dict):
        if _error_means_unsupported(error):
            return MethodVerdict.UNSUPPORTED
        return MethodVerdict.UNKNOWN
    if "result" not in response:
        return MethodVerdict.MALFORMED
    if isinstance(response.get("result"), dict):
        return MethodVerdict.SUPPORTED
    return MethodVerdict.MALFORMED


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


def _replace_cache(cache: Rev40CapabilityCache, fresh: Rev40CapabilityCache) -> None:
    """Copy *fresh* onto the live cache object the coordinator already holds."""
    settled = cache.setup_settled
    cache.firmware_version = fresh.firmware_version
    cache.probed = fresh.probed
    cache.skip_reason = fresh.skip_reason
    cache.methods = dict(fresh.methods)
    cache.consecutive_timeouts = fresh.consecutive_timeouts
    cache.retry_backoff = fresh.retry_backoff
    cache.next_retry_at = fresh.next_retry_at
    cache.setup_settled = settled
    cache.sys_info_reply = fresh.sys_info_reply
    cache.energy_reply = fresh.energy_reply
    cache.err_reply = fresh.err_reply
    cache.time_reply = fresh.time_reply
    cache._logged_unsupported = set(fresh._logged_unsupported)


def _cache_payload(cache: Rev40CapabilityCache, *, restore: bool) -> dict[str, Any]:
    """Serialize a cache for the Store."""
    return {
        "firmware_version": cache.firmware_version,
        "restore": restore,
        "probed": cache.probed,
        "skip_reason": cache.skip_reason,
        "methods": {method: verdict.value for method, verdict in cache.methods.items()},
        "logged_unsupported": sorted(cache._logged_unsupported),
        "consecutive_timeouts": cache.consecutive_timeouts,
        "retry_backoff": cache.retry_backoff,
    }


def _cache_from_payload(payload: dict[str, Any]) -> Rev40CapabilityCache | None:
    """Rebuild a cache from a Store payload, or None when it is unusable."""
    methods_raw = payload.get("methods")
    if not isinstance(methods_raw, dict):
        return None
    methods: dict[str, MethodVerdict] = {}
    for method in REV40_READ_METHODS:
        raw = methods_raw.get(method, MethodVerdict.UNKNOWN.value)
        try:
            methods[method] = MethodVerdict(str(raw))
        except ValueError:
            methods[method] = MethodVerdict.UNKNOWN
    raw_version = payload.get("firmware_version")
    firmware_version = raw_version if isinstance(raw_version, int) else None
    cache = Rev40CapabilityCache(
        firmware_version=firmware_version,
        probed=bool(payload.get("probed")),
        skip_reason=payload.get("skip_reason")
        if isinstance(payload.get("skip_reason"), str)
        else None,
        methods=methods,
        consecutive_timeouts=int(payload.get("consecutive_timeouts") or 0),
        retry_backoff=float(payload.get("retry_backoff") or RETRY_BACKOFF_INITIAL),
    )
    logged = payload.get("logged_unsupported")
    if isinstance(logged, list):
        cache._logged_unsupported = {item for item in logged if isinstance(item, str)}
    return cache


async def remember_rev40_cache(
    hass: HomeAssistant,
    entry_id: str,
    cache: Rev40CapabilityCache,
    *,
    restore_on_setup: bool,
) -> None:
    """Keep verdicts for this entry and firmware so a capability reload can reuse them."""
    await _rev40_store(hass, entry_id).async_save(_cache_payload(cache, restore=restore_on_setup))


async def restore_rev40_cache(
    hass: HomeAssistant,
    entry_id: str,
    firmware_version: int | None,
    cache: Rev40CapabilityCache,
) -> bool:
    """Restore a saved cache when this setup follows a capability reload."""
    store = _rev40_store(hass, entry_id)
    try:
        payload = await store.async_load()
    except (HomeAssistantError, OSError, TypeError, ValueError):
        return False
    if not isinstance(payload, dict) or payload.get("restore") is not True:
        return False
    if payload.get("firmware_version") != firmware_version:
        return False
    saved = _cache_from_payload(payload)
    if saved is None:
        return False
    _replace_cache(cache, saved)
    await store.async_save(_cache_payload(cache, restore=False))
    return True


async def forget_rev40_cache(hass: HomeAssistant, entry_id: str, *, keep_for_reload: bool) -> None:
    """Drop saved verdicts unless a capability reload is about to restore them."""
    store = _rev40_store(hass, entry_id)
    if keep_for_reload:
        try:
            payload = await store.async_load()
        except (HomeAssistantError, OSError, TypeError, ValueError):
            payload = None
        if isinstance(payload, dict) and payload.get("restore") is True:
            return
    await store.async_remove()


def _mark_no_reply(cache: Rev40CapabilityCache) -> None:
    """Turn remaining unknown reads into a final no-reply verdict."""
    for method in REV40_READ_METHODS:
        if cache.verdict(method) is MethodVerdict.UNKNOWN:
            cache.methods[method] = MethodVerdict.NO_REPLY
    cache.probed = True
    cache.next_retry_at = 0.0


def _schedule_retry(cache: Rev40CapabilityCache, now: float) -> None:
    """Count a timeout or transient error and either back off or store no-reply."""
    cache.consecutive_timeouts += 1
    if cache.consecutive_timeouts >= NO_REPLY_AFTER:
        _mark_no_reply(cache)
        return
    if cache.consecutive_timeouts > 1:
        cache.retry_backoff = min(cache.retry_backoff * 2, RETRY_BACKOFF_MAX)
    cache.next_retry_at = now + cache.retry_backoff
    cache.probed = False


async def async_probe_rev40_capabilities(
    udp_client: MarstekUDPClient,
    entry: ConfigEntry,
    profile: FirmwareProfile,
    cache: Rev40CapabilityCache,
    *,
    limit: int | None = None,
) -> Rev40CapabilityCache:
    """Probe unknown Rev 4.0 reads one at a time and update *cache*.

    Polling stays paused for the round. The round stops after the first
    timeout. *limit* caps how many unknown methods this call may send.
    """
    if profile.openapi_reset_prone:
        _replace_cache(cache, _empty_cache(profile, skip_reason="reset_prone"))
        return cache

    if cache.firmware_version != profile.firmware_version or cache.skip_reason is not None:
        _replace_cache(cache, _empty_cache(profile, skip_reason=None))

    host = entry.data.get(CONF_HOST)
    if not isinstance(host, str) or not host:
        return cache
    port = int(entry.data.get(CONF_PORT, DEFAULT_UDP_PORT))
    sent = 0

    async with polling_paused(udp_client, host):
        for method in REV40_READ_METHODS:
            if cache.verdict(method) is not MethodVerdict.UNKNOWN:
                continue
            if limit is not None and sent >= limit:
                break
            sent += 1
            outcome, response = await _async_probe_one(udp_client, host, port, method)
            if outcome in {"timeout", MethodVerdict.UNKNOWN}:
                _schedule_retry(cache, time.monotonic())
                break
            cache.methods[method] = MethodVerdict(outcome)
            if method == CMD_SYS_GET_INFO and outcome == MethodVerdict.SUPPORTED:
                cache.sys_info_reply = response if isinstance(response, dict) else None
            if method == CMD_ENERGY_GET_DATA and outcome == MethodVerdict.SUPPORTED:
                cache.energy_reply = response if isinstance(response, dict) else None
            if method == CMD_ERR_GET and outcome == MethodVerdict.SUPPORTED:
                cache.err_reply = response if isinstance(response, dict) else None
            if method == CMD_TIME_GET and outcome == MethodVerdict.SUPPORTED:
                cache.time_reply = response if isinstance(response, dict) else None
            if outcome == MethodVerdict.UNSUPPORTED and cache.note_unsupported(method):
                _LOGGER.debug(
                    "Device %s does not support %s; caching unsupported",
                    host,
                    method,
                )
            cache.consecutive_timeouts = 0
            cache.retry_backoff = RETRY_BACKOFF_INITIAL
            cache.next_retry_at = 0.0

    cache.probed = not cache.needs_retry()
    return cache


async def _async_probe_one(
    udp_client: MarstekUDPClient,
    host: str,
    port: int,
    method: str,
) -> tuple[str, dict[str, Any] | None]:
    """Send one read probe and return a verdict value or ``timeout``."""
    try:
        message = _READ_BUILDERS[method]()
        response = await udp_client.send_request(
            message,
            host,
            port,
            timeout=PROBE_TIMEOUT_SECONDS,
            quiet_on_timeout=True,
        )
    except TimeoutError:
        _LOGGER.debug("Rev 4.0 probe %s to %s timed out; will retry", method, host)
        return "timeout", None
    except (OSError, ValueError) as err:
        _LOGGER.debug(
            "Rev 4.0 probe %s to %s failed (%s); will retry",
            method,
            host,
            type(err).__name__,
        )
        return "timeout", None
    verdict = classify_probe_reply(response)
    if verdict is MethodVerdict.UNKNOWN:
        _LOGGER.debug(
            "Rev 4.0 probe %s to %s returned a transient error; will retry",
            method,
            host,
        )
    payload = response if isinstance(response, dict) else None
    return verdict.value, payload


async def _async_notify_sys_info(entry: ConfigEntry) -> None:
    """Ask the coordinator to read supported Rev 4.0 values after a probe."""
    runtime = getattr(entry, "runtime_data", None)
    coordinator = getattr(runtime, "coordinator", None)
    ready = getattr(coordinator, "async_sys_getinfo_ready", None)
    if ready is not None:
        await ready()
    energy_ready = getattr(coordinator, "async_energy_getdata_ready", None)
    if energy_ready is not None:
        await energy_ready()
    err_ready = getattr(coordinator, "async_err_get_ready", None)
    if err_ready is not None:
        await err_ready()
    time_ready = getattr(coordinator, "async_time_get_ready", None)
    if time_ready is not None:
        await time_ready()


def profile_from_entry(entry: ConfigEntry) -> FirmwareProfile:
    """Resolve the firmware profile stored on a config entry."""
    return resolve_firmware_profile(entry.data.get("device_type"), entry.data.get("version"))


def _final_verdict_flipped(previous: dict[str, MethodVerdict], cache: Rev40CapabilityCache) -> bool:
    """Return True when a verdict that was already final has a new final value."""
    return any(
        (new := cache.verdict(method)).value in _FINAL_VERDICTS and new is not old
        for method, old in previous.items()
    )


async def async_reprobe_after_firmware_change(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Re-probe after ``ver`` changes and reload only when a final verdict flips."""
    if entry.state is not ConfigEntryState.LOADED:
        return
    runtime = getattr(entry, "runtime_data", None)
    coordinator = getattr(runtime, "coordinator", None)
    cache = getattr(coordinator, "rev40", None)
    udp_client = getattr(coordinator, "udp_client", None)
    if not isinstance(cache, Rev40CapabilityCache) or udp_client is None:
        return

    previous_final = cache.final_verdicts()
    profile = profile_from_entry(entry)
    await async_probe_rev40_capabilities(udp_client, entry, profile, cache)
    await remember_rev40_cache(hass, entry.entry_id, cache, restore_on_setup=False)
    if not previous_final or not _final_verdict_flipped(previous_final, cache):
        return
    _LOGGER.info(
        "Rev 4.0 capabilities changed for %s after firmware %s; reloading",
        entry.title,
        profile.firmware_version,
    )
    await remember_rev40_cache(hass, entry.entry_id, cache, restore_on_setup=True)
    hass.async_create_task(
        hass.config_entries.async_reload(entry.entry_id),
        f"Marstek Rev 4.0 capability reload {entry.entry_id}",
    )


async def async_run_setup_probe(
    hass: HomeAssistant,
    entry: ConfigEntry,
    udp_client: MarstekUDPClient,
    profile: FirmwareProfile,
    cache: Rev40CapabilityCache,
) -> None:
    """Probe after setup without blocking config-entry startup."""
    try:
        if await restore_rev40_cache(hass, entry.entry_id, profile.firmware_version, cache):
            return
        await async_probe_rev40_capabilities(udp_client, entry, profile, cache)
        await remember_rev40_cache(hass, entry.entry_id, cache, restore_on_setup=False)
    finally:
        await _async_notify_sys_info(entry)
        cache.setup_settled = True


async def async_retry_one_rev40_probe(
    hass: HomeAssistant,
    entry: ConfigEntry,
    udp_client: MarstekUDPClient,
    profile: FirmwareProfile,
    cache: Rev40CapabilityCache,
) -> None:
    """Retry at most one unknown read. Unknown-to-final does not reload."""
    if entry.state is not ConfigEntryState.LOADED or not cache.retry_due(time.monotonic()):
        return
    await async_probe_rev40_capabilities(
        udp_client,
        entry,
        profile,
        cache,
        limit=1,
    )
    await remember_rev40_cache(hass, entry.entry_id, cache, restore_on_setup=False)
    await _async_notify_sys_info(entry)
