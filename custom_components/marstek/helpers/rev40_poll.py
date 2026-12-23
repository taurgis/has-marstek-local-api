"""Rev 4.0 poll methods kept off the coordinator module.

Sys.GetInfo, Energy.GetData, Err.Get and Time.Get follow the same pattern:
poll only while the cached verdict is supported, reuse the probe reply,
back off on a transient failure, and mark the read unsupported on
``-32601``, ``424`` or ``425``.
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback

from ..const import (
    CONF_SYNC_CLOCK_AT_SETUP,
    DEFAULT_SYNC_CLOCK_AT_SETUP,
    ENERGY_DATA_POLL_INTERVAL,
    ENERGY_LIFETIME_STALE_SECONDS,
    ERR_GET_POLL_INTERVAL,
    SYS_INFO_POLL_INTERVAL,
    TIME_GET_POLL_INTERVAL,
)
from ..firmware_profile import FirmwareProfile
from ..pymarstek import MarstekUDPClient
from ..pymarstek.const import CMD_ENERGY_GET_DATA, CMD_ERR_GET, CMD_TIME_GET
from ..pymarstek.rev40 import (
    parse_energy_get_data,
    parse_sys_get_info,
    parse_time_get,
    sys_info_readable,
)
from .device_time import (
    apply_device_time,
    async_fetch_time,
    async_set_device_time,
    clear_device_time,
    time_get_readable,
    time_get_supported,
    time_set_allowed,
)
from .energy_data import (
    apply_energy_data,
    async_fetch_energy_data,
    clear_lifetime_energy,
    clear_period_energy,
    energy_data_readable,
    energy_getdata_supported,
)
from .err_get import (
    apply_err_get,
    async_fetch_err_get,
    clear_err_get,
    err_get_readable,
    err_get_supported,
)
from .polling import polling_paused
from .rev40_capabilities import (
    NO_REPLY_AFTER,
    RETRY_BACKOFF_INITIAL,
    RETRY_BACKOFF_MAX,
    MethodVerdict,
    Rev40CapabilityCache,
    remember_rev40_cache,
)
from .sys_info import (
    apply_sys_info,
    async_fetch_sys_info,
    async_update_device_versions,
    sys_getinfo_supported,
)

_LOGGER = logging.getLogger(__name__)


class Rev40PollMixin:
    """Poll and publish the Rev 4.0 reads the capability probe accepted."""

    hass: HomeAssistant
    rev40: Rev40CapabilityCache
    udp_client: MarstekUDPClient
    _entry: ConfigEntry
    _sys_info_listeners: list[CALLBACK_TYPE]
    _energy_listeners: list[CALLBACK_TYPE]
    _err_listeners: list[CALLBACK_TYPE]
    _time_listeners: list[CALLBACK_TYPE]
    _last_sys_info_fetch: float | None
    _last_energy_fetch: float | None
    _last_energy_success_at: float | None
    _last_err_fetch: float | None
    _last_time_fetch: float | None
    _energy_failures: int
    _energy_backoff: float
    _energy_next_at: float
    _err_failures: int
    _err_backoff: float
    _err_next_at: float
    _time_failures: int
    _time_backoff: float
    _time_next_at: float
    _clock_sync_attempted: bool

    if TYPE_CHECKING:
        data: dict[str, Any] | None

        @property
        def device_ip(self) -> str:
            """Return the current device IP."""

        @property
        def device_port(self) -> int:
            """Return the current device port."""

        @property
        def profile(self) -> FirmwareProfile:
            """Return the current firmware profile."""

        def async_set_updated_data(self, data: dict[str, Any]) -> None:
            """Publish coordinator data."""

        def _get_request_timeout(self) -> float:
            """Return the configured request timeout."""

        def _interval_elapsed(
            self, last_fetch: float | None, current_time: float, interval: float
        ) -> bool:
            """Return True when the interval has elapsed."""

    @callback
    def async_add_sys_info_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call *listener* when Sys.GetInfo becomes supported."""
        self._sys_info_listeners.append(listener)

        def _remove() -> None:
            if listener in self._sys_info_listeners:
                self._sys_info_listeners.remove(listener)

        return _remove

    async def async_sys_getinfo_ready(self) -> None:
        """Fetch Sys.GetInfo once the probe says the read is supported."""
        if not sys_getinfo_supported(self.rev40):
            return
        for listener in list(self._sys_info_listeners):
            listener()
        reply = self.rev40.sys_info_reply
        self.rev40.sys_info_reply = None
        if isinstance(reply, dict):
            info = parse_sys_get_info(reply)
            if sys_info_readable(info):
                data = dict(self.data or {})
                apply_sys_info(data, info)
                async_update_device_versions(self.hass, self._entry, info)
                self._last_sys_info_fetch = time.monotonic()
                self.async_set_updated_data(data)
                return
        await self.async_refresh_sys_info(force=True)

    async def async_refresh_sys_info(self, *, force: bool = False) -> None:
        """Read Sys.GetInfo and publish it. Failures leave other data alone."""
        if not sys_getinfo_supported(self.rev40):
            return
        now = time.monotonic()
        if not force and not self._interval_elapsed(
            self._last_sys_info_fetch, now, float(SYS_INFO_POLL_INTERVAL)
        ):
            return
        data = dict(self.data or {})
        async with polling_paused(self.udp_client, self.device_ip):
            stored = await self._async_store_sys_info(data, self.device_ip, self.device_port)
        if stored:
            self.async_set_updated_data(data)

    async def _async_poll_sys_info(
        self, device_status: dict[str, Any], host: str, port: int
    ) -> None:
        """Include Sys.GetInfo in this poll when the 10 minute interval elapsed."""
        if not sys_getinfo_supported(self.rev40):
            return
        now = time.monotonic()
        if not self._interval_elapsed(
            self._last_sys_info_fetch, now, float(SYS_INFO_POLL_INTERVAL)
        ):
            return
        await self._async_store_sys_info(device_status, host, port)

    async def _async_store_sys_info(self, data: dict[str, Any], host: str, port: int) -> bool:
        """Fetch Sys.GetInfo into *data*. Return False when the read failed."""
        self._last_sys_info_fetch = time.monotonic()
        info = await async_fetch_sys_info(
            self.udp_client,
            host,
            port,
            self._get_request_timeout(),
        )
        if info is None:
            return False
        apply_sys_info(data, info)
        async_update_device_versions(self.hass, self._entry, info)
        return True

    @callback
    def async_add_energy_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call *listener* when Energy.GetData becomes supported."""
        self._energy_listeners.append(listener)

        def _remove() -> None:
            if listener in self._energy_listeners:
                self._energy_listeners.remove(listener)

        return _remove

    async def async_energy_getdata_ready(self) -> None:
        """Fetch Energy.GetData once the probe says the read is supported."""
        if not energy_getdata_supported(self.rev40):
            return
        for listener in list(self._energy_listeners):
            listener()
        reply = self.rev40.energy_reply
        self.rev40.energy_reply = None
        if isinstance(reply, dict):
            info = parse_energy_get_data(reply)
            if energy_data_readable(info):
                data = dict(self.data or {})
                apply_energy_data(data, info)
                self._last_energy_fetch = time.monotonic()
                self._last_energy_success_at = time.time()
                self.async_set_updated_data(data)
                return
        await self.async_refresh_energy_data(force=True)

    async def async_refresh_energy_data(self, *, force: bool = False) -> None:
        """Read Energy.GetData and publish it. Failures leave other data alone."""
        if not self._energy_read_due(time.monotonic(), force=force):
            return
        data = dict(self.data or {})
        async with polling_paused(self.udp_client, self.device_ip):
            stored = await self._async_store_energy_data(data, self.device_ip, self.device_port)
        if stored:
            self.async_set_updated_data(data)

    async def _async_poll_energy_data(
        self, device_status: dict[str, Any], host: str, port: int
    ) -> None:
        """Include Energy.GetData in this poll when the 5 minute interval elapsed."""
        if not self._energy_read_due(time.monotonic(), force=False):
            return
        await self._async_store_energy_data(device_status, host, port)

    def _energy_read_due(self, now: float, *, force: bool) -> bool:
        """Return True when a supported Energy.GetData read may be sent."""
        if not energy_getdata_supported(self.rev40):
            return False
        if force:
            return True
        if self._energy_failures:
            return now >= self._energy_next_at
        return self._interval_elapsed(
            self._last_energy_fetch, now, float(ENERGY_DATA_POLL_INTERVAL)
        )

    async def _async_store_energy_data(self, data: dict[str, Any], host: str, port: int) -> bool:
        """Fetch Energy.GetData into *data*. Return True when *data* changed."""
        self._last_energy_fetch = time.monotonic()
        info, outcome = await async_fetch_energy_data(
            self.udp_client,
            host,
            port,
            self._get_request_timeout(),
        )
        if outcome == "unsupported":
            await self._async_mark_energy_unsupported()
            return True
        if outcome != "ok" or info is None:
            failed = self._note_energy_failure(data)
            return self._expire_stale_lifetime(data) or failed
        self._energy_failures = 0
        self._energy_backoff = RETRY_BACKOFF_INITIAL
        self._energy_next_at = 0.0
        self._last_energy_success_at = time.time()
        apply_energy_data(data, info)
        return True

    def _note_energy_failure(self, data: dict[str, Any]) -> bool:
        """Back off after a transient Energy.GetData error. Return True if data changed."""
        self._energy_failures += 1
        if self._energy_failures > 1:
            self._energy_backoff = min(self._energy_backoff * 2, RETRY_BACKOFF_MAX)
        self._energy_next_at = time.monotonic() + self._energy_backoff
        if self._energy_failures < NO_REPLY_AFTER:
            return False
        clear_period_energy(data)
        return True

    def _expire_stale_lifetime(self, data: dict[str, Any]) -> bool:
        """Clear lifetime totals after 24 hours without a successful read."""
        last_success = self._last_energy_success_at
        if last_success is None:
            return False
        if time.time() - last_success < ENERGY_LIFETIME_STALE_SECONDS:
            return False
        return clear_lifetime_energy(data)

    @callback
    def async_add_err_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call *listener* when Err.Get becomes supported."""
        self._err_listeners.append(listener)

        def _remove() -> None:
            if listener in self._err_listeners:
                self._err_listeners.remove(listener)

        return _remove

    async def async_err_get_ready(self) -> None:
        """Publish Err.Get once the probe says the read is supported."""
        if not err_get_supported(self.rev40):
            return
        for listener in list(self._err_listeners):
            listener()
        reply = self.rev40.err_reply
        self.rev40.err_reply = None
        if isinstance(reply, dict) and err_get_readable(reply):
            data = dict(self.data or {})
            apply_err_get(data, reply)
            self._last_err_fetch = time.monotonic()
            self.async_set_updated_data(data)
            return
        await self.async_refresh_err_get(force=True)

    async def async_refresh_err_get(self, *, force: bool = False) -> None:
        """Read Err.Get and publish it. Failures leave other data alone."""
        if not self._err_read_due(time.monotonic(), force=force):
            return
        data = dict(self.data or {})
        async with polling_paused(self.udp_client, self.device_ip):
            stored = await self._async_store_err_get(data, self.device_ip, self.device_port)
        if stored:
            self.async_set_updated_data(data)

    async def _async_poll_err_get(
        self, device_status: dict[str, Any], host: str, port: int
    ) -> None:
        """Include Err.Get in this poll when the 5 minute interval elapsed."""
        if not self._err_read_due(time.monotonic(), force=False):
            return
        await self._async_store_err_get(device_status, host, port)

    def _err_read_due(self, now: float, *, force: bool) -> bool:
        """Return True when a supported Err.Get read may be sent."""
        if not err_get_supported(self.rev40):
            return False
        if force:
            return True
        if self._err_failures:
            return now >= self._err_next_at
        return self._interval_elapsed(self._last_err_fetch, now, float(ERR_GET_POLL_INTERVAL))

    async def _async_store_err_get(self, data: dict[str, Any], host: str, port: int) -> bool:
        """Fetch Err.Get into *data*. Return True when *data* changed."""
        self._last_err_fetch = time.monotonic()
        response, outcome = await async_fetch_err_get(
            self.udp_client,
            host,
            port,
            self._get_request_timeout(),
        )
        if outcome == "unsupported":
            await self._async_mark_err_unsupported()
            return True
        if outcome != "ok" or response is None:
            return self._note_err_failure(data)
        self._err_failures = 0
        self._err_backoff = RETRY_BACKOFF_INITIAL
        self._err_next_at = 0.0
        apply_err_get(data, response)
        return True

    def _note_err_failure(self, data: dict[str, Any]) -> bool:
        """Back off after a transient Err.Get error. Return True if data changed."""
        self._err_failures += 1
        if self._err_failures > 1:
            self._err_backoff = min(self._err_backoff * 2, RETRY_BACKOFF_MAX)
        self._err_next_at = time.monotonic() + self._err_backoff
        if self._err_failures < NO_REPLY_AFTER:
            return False
        clear_err_get(data)
        return True

    async def _async_mark_err_unsupported(self) -> None:
        """Store an unsupported Err.Get verdict and stop polling that read."""
        self.rev40.methods[CMD_ERR_GET] = MethodVerdict.UNSUPPORTED
        self.rev40.note_unsupported(CMD_ERR_GET)
        await remember_rev40_cache(
            self.hass,
            self._entry.entry_id,
            self.rev40,
            restore_on_setup=False,
        )

    async def _async_mark_energy_unsupported(self) -> None:
        """Store an unsupported Energy.GetData verdict and stop polling that read."""
        self.rev40.methods[CMD_ENERGY_GET_DATA] = MethodVerdict.UNSUPPORTED
        self.rev40.note_unsupported(CMD_ENERGY_GET_DATA)
        await remember_rev40_cache(
            self.hass,
            self._entry.entry_id,
            self.rev40,
            restore_on_setup=False,
        )

    @callback
    def async_add_time_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call *listener* when Time.Get becomes supported."""
        self._time_listeners.append(listener)

        def _remove() -> None:
            if listener in self._time_listeners:
                self._time_listeners.remove(listener)

        return _remove

    async def async_time_get_ready(self) -> None:
        """Publish Time.Get once the probe says the read is supported."""
        if not time_get_supported(self.rev40):
            return
        for listener in list(self._time_listeners):
            listener()
        reply = self.rev40.time_reply
        self.rev40.time_reply = None
        if isinstance(reply, dict):
            info = parse_time_get(reply)
            if time_get_readable(info):
                data = dict(self.data or {})
                apply_device_time(data, info)
                self._last_time_fetch = time.monotonic()
                self.async_set_updated_data(data)
                await self._async_sync_clock_once()
                return
        await self.async_refresh_time(force=True)
        await self._async_sync_clock_once()

    async def async_refresh_time(self, *, force: bool = False) -> None:
        """Read Time.Get and publish the clock offset. Failures leave other data alone."""
        if not self._time_read_due(time.monotonic(), force=force):
            return
        data = dict(self.data or {})
        async with polling_paused(self.udp_client, self.device_ip):
            stored = await self._async_store_time(data, self.device_ip, self.device_port)
        if stored:
            self.async_set_updated_data(data)

    async def async_sync_clock(self) -> bool:
        """Set the device clock to Home Assistant local time, then read it back."""
        if not time_set_allowed(self.rev40, self.profile):
            return False
        async with polling_paused(self.udp_client, self.device_ip):
            written = await async_set_device_time(
                self.udp_client,
                self.device_ip,
                self.device_port,
                self._get_request_timeout(),
            )
            if not written:
                return False
            data = dict(self.data or {})
            stored = await self._async_store_time(data, self.device_ip, self.device_port)
        if stored:
            self.async_set_updated_data(data)
        return True

    async def _async_sync_clock_once(self) -> None:
        """Set the clock once per setup or reload. Errors are only logged."""
        if self._clock_sync_attempted:
            return
        self._clock_sync_attempted = True
        if not self._entry.options.get(CONF_SYNC_CLOCK_AT_SETUP, DEFAULT_SYNC_CLOCK_AT_SETUP):
            return
        if not time_set_allowed(self.rev40, self.profile):
            return
        try:
            synced = await self.async_sync_clock()
        except (TimeoutError, OSError, ValueError) as err:
            _LOGGER.debug("Clock sync for %s failed: %s", self.device_ip, err)
            return
        if not synced:
            _LOGGER.debug("Clock sync for %s did not succeed", self.device_ip)

    async def _async_poll_time(self, device_status: dict[str, Any], host: str, port: int) -> None:
        """Include Time.Get in this poll when the 15 minute interval elapsed."""
        if not self._time_read_due(time.monotonic(), force=False):
            return
        await self._async_store_time(device_status, host, port)

    def _time_read_due(self, now: float, *, force: bool) -> bool:
        """Return True when a supported Time.Get read may be sent."""
        if not time_get_supported(self.rev40):
            return False
        if force:
            return True
        if self._time_failures:
            return now >= self._time_next_at
        return self._interval_elapsed(self._last_time_fetch, now, float(TIME_GET_POLL_INTERVAL))

    async def _async_store_time(self, data: dict[str, Any], host: str, port: int) -> bool:
        """Fetch Time.Get into *data*. Return True when *data* changed."""
        self._last_time_fetch = time.monotonic()
        info, outcome = await async_fetch_time(
            self.udp_client,
            host,
            port,
            self._get_request_timeout(),
        )
        if outcome == "unsupported":
            await self._async_mark_time_unsupported()
            return True
        if outcome != "ok" or info is None:
            return self._note_time_failure(data)
        self._time_failures = 0
        self._time_backoff = RETRY_BACKOFF_INITIAL
        self._time_next_at = 0.0
        apply_device_time(data, info)
        return True

    def _note_time_failure(self, data: dict[str, Any]) -> bool:
        """Back off after a transient Time.Get error. Return True if data changed."""
        self._time_failures += 1
        if self._time_failures > 1:
            self._time_backoff = min(self._time_backoff * 2, RETRY_BACKOFF_MAX)
        self._time_next_at = time.monotonic() + self._time_backoff
        if self._time_failures < NO_REPLY_AFTER:
            return False
        clear_device_time(data)
        return True

    async def _async_mark_time_unsupported(self) -> None:
        """Store an unsupported Time.Get verdict and stop polling that read."""
        self.rev40.methods[CMD_TIME_GET] = MethodVerdict.UNSUPPORTED
        self.rev40.note_unsupported(CMD_TIME_GET)
        await remember_rev40_cache(
            self.hass,
            self._entry.entry_id,
            self.rev40,
            restore_on_setup=False,
        )
