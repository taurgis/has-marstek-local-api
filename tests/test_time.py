"""Time.Get clock offset, Time.Set sync, and old-firmware behaviour."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock

import pytest
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import format_mac
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.marstek.button import SYNC_CLOCK_BUTTON
from custom_components.marstek.const import CONF_SYNC_CLOCK_AT_SETUP, DOMAIN
from custom_components.marstek.helpers.device_time import (
    apply_device_time,
    async_set_device_time,
    carry_device_time,
    clear_device_time,
    clock_offset_seconds,
    local_time_params,
)
from custom_components.marstek.helpers.rev40_capabilities import MethodVerdict
from custom_components.marstek.helpers.sensor_descriptions import CLOCK_OFFSET_SENSOR
from custom_components.marstek.pymarstek.command_builder import set_time
from custom_components.marstek.pymarstek.const import CMD_TIME_GET, CMD_TIME_SET
from custom_components.marstek.pymarstek.rev40 import TimeGet
from custom_components.marstek.pymarstek.validators import (
    ValidationError,
    validate_command,
    validate_time_set,
)
from tests.conftest import create_mock_client, finish_rev40_probe, patch_marstek_integration

BLE_MAC = "AA:BB:CC:DD:EE:FF"


def _unique_id(key: str) -> str:
    return f"{format_mac(BLE_MAC)}_{key}"


def _entry(
    *,
    version: int = 152,
    device_type: str = "VenusE 3.0",
    options: dict[str, Any] | None = None,
) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=format_mac(BLE_MAC),
        data={
            "host": "1.2.3.4",
            "ble_mac": BLE_MAC,
            "mac": BLE_MAC,
            "device_type": device_type,
            "version": version,
            "wifi_name": "marstek",
            "wifi_mac": "11:22:33:44:55:66",
        },
        options=options or {},
    )


def _clock_result(when: datetime | None = None) -> dict[str, Any]:
    local_now = dt_util.now() if when is None else when
    return {
        "id": 0,
        "year": local_now.year,
        "month": local_now.month,
        "day": local_now.day,
        "hour": local_now.hour,
        "minute": local_now.minute,
        "second": local_now.second,
    }


def _client(
    *,
    supported: bool,
    clock: dict[str, Any] | Exception | None = None,
    set_ok: bool = True,
) -> Any:
    client = create_mock_client(
        status={
            "battery_soc": 55,
            "device_mode": "auto",
            "battery_power": -250,
            "battery_status": "discharging",
        }
    )
    state = {"clock": _clock_result(), "sets": 0}

    async def send_request(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        payload = json.loads(message)
        method = payload.get("method")
        if method in {"Sys.GetInfo", "Energy.GetData", "Err.Get"}:
            return {"id": 1, "error": {"code": -32601, "message": "Method not found"}}
        if method == CMD_TIME_GET:
            if not supported:
                return {"id": 1, "error": {"code": -32601, "message": "Method not found"}}
            if isinstance(clock, Exception):
                raise clock
            if isinstance(clock, dict):
                return clock
            return {"id": 1, "result": dict(state["clock"])}
        if method == CMD_TIME_SET:
            state["sets"] += 1
            if not set_ok:
                return {"id": 1, "result": {"set_result": False}}
            params = payload.get("params") or {}
            state["clock"] = {
                "id": 0,
                "year": params.get("year"),
                "month": params.get("month"),
                "day": params.get("day"),
                "hour": params.get("hour"),
                "minute": params.get("minute"),
                "second": params.get("second"),
            }
            return {"id": 1, "result": {"set_result": True}}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=send_request)
    client.time_state = state
    return client


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, client: Any) -> None:
    entry.add_to_hass(hass)
    with patch_marstek_integration(client=client):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        await finish_rev40_probe(entry)
        await hass.async_block_till_done()


def _time_calls(client: Any, method: str) -> int:
    return sum(
        1
        for call in client.send_request.await_args_list
        if json.loads(call.args[0]).get("method") == method
    )


def test_clock_offset_and_time_set_payload() -> None:
    """Offset is device time minus HA local time, and Time.Set uses local fields."""
    now = datetime(2026, 11, 13, 17, 10, 17, tzinfo=dt_util.now().tzinfo)
    info = TimeGet(year=2026, month=11, day=13, hour=17, minute=10, second=27)
    assert clock_offset_seconds(info, now=now) == 10
    assert clock_offset_seconds(TimeGet(year=2026, month=2, day=30), now=now) is None
    data: dict[str, Any] = {}
    assert apply_device_time(data, info, now=now)
    assert data["clock_offset"] == 10
    carried = carry_device_time(data, {"battery_soc": 50})
    assert carried["clock_offset"] == 10
    clear_device_time(carried)
    assert carried["clock_offset"] is None
    params = local_time_params(now)
    assert params["hour"] == 17
    payload = json.loads(set_time(params))
    assert payload["method"] == CMD_TIME_SET
    validate_time_set(params)
    with pytest.raises(ValidationError):
        validate_time_set({**params, "month": 13})
    assert CLOCK_OFFSET_SENSOR.entity_category == "diagnostic"
    assert CLOCK_OFFSET_SENSOR.entity_registry_enabled_default is True
    assert SYNC_CLOCK_BUTTON.entity_category == "config"
    assert apply_device_time({}, TimeGet(year=2026, month=2, day=30)) is False
    validate_command(
        {
            "id": 1,
            "method": CMD_TIME_SET,
            "params": {**params, "id": 0},
        }
    )


@pytest.mark.asyncio
async def test_clock_offset_normalizes_explicit_now(hass: HomeAssistant) -> None:
    """An explicit now is converted to Home Assistant local time."""
    await hass.config.async_set_time_zone("Europe/Amsterdam")
    utc_now = datetime(2026, 11, 13, 16, 10, 17, tzinfo=dt_util.UTC)
    local_now = dt_util.as_local(utc_now)
    info = TimeGet(
        year=local_now.year,
        month=local_now.month,
        day=local_now.day,
        hour=local_now.hour,
        minute=local_now.minute,
        second=local_now.second + 10,
    )
    assert clock_offset_seconds(info, now=utc_now) == 10


@pytest.mark.asyncio
async def test_time_set_rejects_timeout_and_bad_replies() -> None:
    """Time.Set failures return False and never raise."""
    client = AsyncMock()
    client.send_request = AsyncMock(side_effect=TimeoutError)
    assert await async_set_device_time(client, "1.2.3.4", 30000, 1.0) is False
    client.send_request = AsyncMock(return_value="nope")
    assert await async_set_device_time(client, "1.2.3.4", 30000, 1.0) is False
    client.send_request = AsyncMock(return_value={"result": {"set_result": False}})
    assert await async_set_device_time(client, "1.2.3.4", 30000, 1.0) is False


@pytest.mark.asyncio
async def test_old_firmware_registry_has_no_time_entities(hass: HomeAssistant, snapshot) -> None:
    """Firmware that rejects Time.Get keeps the previous entity set."""
    entry = _entry(version=150)
    await _setup(hass, entry, _client(supported=False))
    registry = er.async_get(hass)
    entries = sorted(
        (
            {
                "disabled_by": None if item.disabled_by is None else str(item.disabled_by),
                "entity_id": item.entity_id,
                "unique_id": item.unique_id,
            }
            for item in er.async_entries_for_config_entry(registry, entry.entry_id)
        ),
        key=lambda item: item["unique_id"],
    )
    assert entries == snapshot
    assert registry.async_get_entity_id("sensor", DOMAIN, _unique_id("clock_offset")) is None
    assert registry.async_get_entity_id("button", DOMAIN, _unique_id("sync_clock")) is None


@pytest.mark.asyncio
async def test_supported_firmware_publishes_offset_and_syncs_once(hass: HomeAssistant) -> None:
    """Supported firmware shows the offset, syncs once, and adds Sync clock."""
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator
    assert coordinator.rev40.verdict(CMD_TIME_GET) is MethodVerdict.SUPPORTED
    registry = er.async_get(hass)
    offset_id = registry.async_get_entity_id("sensor", DOMAIN, _unique_id("clock_offset"))
    button_id = registry.async_get_entity_id("button", DOMAIN, _unique_id("sync_clock"))
    assert offset_id is not None and button_id is not None
    offset_entry = registry.async_get(offset_id)
    assert offset_entry is not None
    assert offset_entry.disabled_by is None
    assert client.time_state["sets"] == 1
    # Setup sync writes HA local time, so the published offset is near zero.
    assert abs(int(hass.states.get(offset_id).state)) <= 2

    await coordinator.async_refresh_time(force=True)
    assert client.time_state["sets"] == 1


@pytest.mark.asyncio
async def test_setup_sync_can_be_turned_off(hass: HomeAssistant) -> None:
    """The setup sync option defaults on and can be turned off."""
    entry = _entry(options={CONF_SYNC_CLOCK_AT_SETUP: False})
    client = _client(supported=True)
    await _setup(hass, entry, client)
    assert client.time_state["sets"] == 0
    offset_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, _unique_id("clock_offset"))
    assert offset_id is not None
    assert hass.states.get(offset_id).state is not None


@pytest.mark.asyncio
async def test_setup_sync_failure_is_only_logged(hass: HomeAssistant) -> None:
    """A failed setup sync does not fail setup and is not retried."""
    entry = _entry()
    client = _client(supported=True, set_ok=False)
    await _setup(hass, entry, client)
    assert entry.state.value == "loaded"
    assert client.time_state["sets"] == 1
    await entry.runtime_data.coordinator.async_time_get_ready()
    assert client.time_state["sets"] == 1


@pytest.mark.asyncio
async def test_sync_clock_button_sets_and_rereads(hass: HomeAssistant) -> None:
    """The button writes local time and reads the clock back."""
    entry = _entry(options={CONF_SYNC_CLOCK_AT_SETUP: False})
    client = _client(supported=True)
    await _setup(hass, entry, client)
    button_id = er.async_get(hass).async_get_entity_id("button", DOMAIN, _unique_id("sync_clock"))
    assert button_id is not None
    await hass.services.async_call("button", "press", {"entity_id": button_id}, blocking=True)
    assert client.time_state["sets"] == 1

    client.time_state["sets"] = 0
    failing = _client(supported=True, set_ok=False)
    entry.runtime_data.coordinator.udp_client.send_request = failing.send_request
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("button", "press", {"entity_id": button_id}, blocking=True)


@pytest.mark.asyncio
async def test_mini_gets_offset_without_sync_button(hass: HomeAssistant) -> None:
    """Venus E mini can read Time.Get and cannot send Time.Set."""
    entry = _entry(device_type="Venus E mini", version=301)
    client = _client(supported=True)
    await _setup(hass, entry, client)
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("sensor", DOMAIN, _unique_id("clock_offset")) is not None
    assert registry.async_get_entity_id("button", DOMAIN, _unique_id("sync_clock")) is None
    assert client.time_state["sets"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [-32601, 424, 425])
async def test_later_unsupported_error_stops_time_polling(hass: HomeAssistant, code: int) -> None:
    """A later method-not-found, 424, or 425 marks Time.Get unsupported."""
    entry = _entry(options={CONF_SYNC_CLOCK_AT_SETUP: False})
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator

    async def unsupported(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method == CMD_TIME_GET:
            return {"id": 1, "error": {"code": code, "message": "unsupported"}}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=unsupported)
    await coordinator.async_refresh_time(force=True)
    await hass.async_block_till_done()
    assert coordinator.rev40.verdict(CMD_TIME_GET) is MethodVerdict.UNSUPPORTED
    calls = _time_calls(client, CMD_TIME_GET)
    await coordinator.async_refresh_time(force=True)
    assert _time_calls(client, CMD_TIME_GET) == calls
    offset_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, _unique_id("clock_offset"))
    button_id = er.async_get(hass).async_get_entity_id("button", DOMAIN, _unique_id("sync_clock"))
    assert offset_id is not None and button_id is not None
    assert hass.states.get(offset_id).state == STATE_UNAVAILABLE
    assert hass.states.get(button_id).state == STATE_UNAVAILABLE


@pytest.mark.asyncio
async def test_transient_time_error_uses_phase1_backoff(hass: HomeAssistant) -> None:
    """A -32602 or timeout waits for the phase-1 backoff before the next read."""
    entry = _entry(options={CONF_SYNC_CLOCK_AT_SETUP: False})
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator

    async def invalid(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method == CMD_TIME_GET:
            return {"id": 1, "error": {"code": -32602, "message": "Invalid params"}}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=invalid)
    await coordinator.async_refresh_time(force=True)
    assert coordinator.rev40.verdict(CMD_TIME_GET) is MethodVerdict.SUPPORTED
    assert coordinator._time_failures == 1
    calls = _time_calls(client, CMD_TIME_GET)
    await coordinator.async_refresh_time(force=False)
    assert _time_calls(client, CMD_TIME_GET) == calls

    async def timeout(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method == CMD_TIME_GET:
            raise TimeoutError
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=timeout)
    coordinator._time_next_at = 0.0
    await coordinator.async_refresh_time(force=False)
    assert coordinator._time_failures == 2
    assert coordinator._time_backoff == 600.0
    assert coordinator.data["clock_offset"] is not None


@pytest.mark.asyncio
async def test_three_time_failures_clear_offset(hass: HomeAssistant) -> None:
    """Three failed reads make the clock offset unknown, then recover."""
    entry = _entry(options={CONF_SYNC_CLOCK_AT_SETUP: False})
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator
    offset_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, _unique_id("clock_offset"))
    battery_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, _unique_id("battery_soc"))
    assert offset_id is not None and battery_id is not None

    async def invalid(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method == CMD_TIME_GET:
            return {"id": 1, "error": {"code": -32602, "message": "Invalid params"}}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=invalid)
    for _ in range(3):
        await coordinator.async_refresh_time(force=True)
    await hass.async_block_till_done()

    assert coordinator.data["clock_offset"] is None
    assert coordinator.rev40.verdict(CMD_TIME_GET) is MethodVerdict.SUPPORTED
    assert hass.states.get(offset_id).state == STATE_UNKNOWN
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(battery_id).state != STATE_UNAVAILABLE

    client.send_request = _client(supported=True).send_request
    coordinator._time_next_at = 0.0
    await coordinator.async_refresh_time(force=False)
    await hass.async_block_till_done()
    assert coordinator.data["clock_offset"] is not None
    assert hass.states.get(offset_id).state != STATE_UNKNOWN
