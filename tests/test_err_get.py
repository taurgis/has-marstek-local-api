"""Err.Get hex codes, Fault sensor, and old-firmware behaviour."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock

import pytest
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import format_mac
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.marstek.const import DOMAIN
from custom_components.marstek.helpers.binary_sensor_descriptions import FAULT_BINARY_SENSOR
from custom_components.marstek.helpers.err_get import apply_err_get, format_error_codes
from custom_components.marstek.helpers.rev40_capabilities import MethodVerdict
from custom_components.marstek.helpers.sensor_descriptions import ERR_GET_SENSORS
from custom_components.marstek.pymarstek.const import CMD_ERR_GET
from tests.conftest import create_mock_client, finish_rev40_probe, patch_marstek_integration

BLE_MAC = "AA:BB:CC:DD:EE:FF"
CODE_KEYS = ("err_ems", "err_bms", "err_inv", "err_mppt", "err_active_count")

CLEAR_RESULT = {
    "id": 0,
    "EMS_ERR": "0x0",
    "BMS_ERR": "0",
    "INV_ERR": "",
    "MPPT_ERR": "0x0",
}
FAULT_RESULT = {
    "id": 0,
    "EMS_ERR": "0x1000",
    "BMS_ERR": ["0x0", "0x1"],
    "INV_ERR": "0",
    "MPPT_ERR": "0x0",
}


def _unique_id(key: str) -> str:
    return f"{format_mac(BLE_MAC)}_{key}"


def _entry(*, version: int = 152) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=format_mac(BLE_MAC),
        data={
            "host": "1.2.3.4",
            "ble_mac": BLE_MAC,
            "mac": BLE_MAC,
            "device_type": "VenusE 3.0",
            "version": version,
            "wifi_name": "marstek",
            "wifi_mac": "11:22:33:44:55:66",
        },
    )


def _client(*, supported: bool, err: dict[str, Any] | Exception | None = None) -> Any:
    client = create_mock_client(
        status={
            "battery_soc": 55,
            "device_mode": "auto",
            "battery_power": -250,
            "battery_status": "discharging",
        }
    )
    state = {"err": dict(CLEAR_RESULT)}

    async def send_request(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method in {"Sys.GetInfo", "Energy.GetData", "Time.Get"}:
            if not supported:
                return {"id": 1, "error": {"code": -32601, "message": "Method not found"}}
            return {"id": 1, "result": {"id": 0}}
        if method == CMD_ERR_GET:
            if not supported:
                return {"id": 1, "error": {"code": -32601, "message": "Method not found"}}
            if isinstance(err, Exception):
                raise err
            if isinstance(err, dict):
                return err
            return {"id": 1, "result": dict(state["err"])}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=send_request)
    client.err_state = state
    return client


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, client: Any) -> None:
    entry.add_to_hass(hass)
    with patch_marstek_integration(client=client):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        await finish_rev40_probe(entry)
        await hass.async_block_till_done()


def _enable_code_sensors(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    registry = er.async_get(hass)
    for key in CODE_KEYS:
        registry.async_get_or_create(
            domain="sensor",
            platform=DOMAIN,
            unique_id=_unique_id(key),
            config_entry=entry,
            disabled_by=None,
        )


def test_apply_err_get_formats_hex_and_counts_active_codes() -> None:
    """Clear codes stay 0x0, and a list contributes each non-zero code."""
    data: dict[str, Any] = {}
    assert apply_err_get(data, {"result": CLEAR_RESULT})
    assert data["err_ems"] == "0x0"
    assert data["err_bms"] == "0x0"
    assert data["err_inv"] == "0x0"
    assert data["err_fault"] is False
    assert data["err_active_count"] == 0

    assert apply_err_get(data, {"result": FAULT_RESULT})
    assert data["err_ems"] == "0x1000"
    assert data["err_bms"] == "0x0,0x1"
    assert data["err_active_count"] == 2
    assert data["err_fault"] is True
    assert format_error_codes((0x800,)) == "0x800"
    assert apply_err_get({}, {"result": {"id": 0}}) is False
    data["err_inv"] = "nope"
    assert apply_err_get(data, {"result": CLEAR_RESULT})
    assert data["err_active_count"] == 0


def test_apply_err_get_clears_unreadable_present_field() -> None:
    """A present but unreadable field becomes unknown and cannot keep Fault on."""
    data: dict[str, Any] = {}
    assert apply_err_get(data, {"result": FAULT_RESULT})
    assert data["err_fault"] is True
    assert apply_err_get(
        data,
        {
            "result": {
                "id": 0,
                "EMS_ERR": "nope",
                "BMS_ERR": "0x0",
                "INV_ERR": "0x0",
                "MPPT_ERR": "0x0",
            }
        },
    )
    assert data["err_ems"] is None
    assert data["err_active_count"] == 0
    assert data["err_fault"] is False


def test_apply_err_get_ignores_reply_when_every_present_field_is_unreadable() -> None:
    """All present fields unreadable leaves the last codes and Fault unchanged."""
    data: dict[str, Any] = {}
    assert apply_err_get(data, {"result": FAULT_RESULT})
    before = dict(data)
    assert (
        apply_err_get(
            data,
            {
                "result": {
                    "id": 0,
                    "EMS_ERR": "nope",
                    "BMS_ERR": "bad",
                    "INV_ERR": {},
                    "MPPT_ERR": True,
                }
            },
        )
        is False
    )
    assert data == before
    assert data["err_fault"] is True


def test_apply_err_get_ignores_negative_codes() -> None:
    """A negative code is stored and is not counted as an active fault."""
    data: dict[str, Any] = {}
    assert apply_err_get(
        data,
        {"result": {"id": 0, "EMS_ERR": -1, "BMS_ERR": 0, "INV_ERR": 0, "MPPT_ERR": 0}},
    )
    assert data["err_ems"] == "0x-1"
    assert data["err_active_count"] == 0
    assert data["err_fault"] is False


@pytest.mark.parametrize(
    ("ems", "bms", "raw", "active"),
    [
        ("0x800", "0x0", "0x800", 0),
        (0x800, 0, "0x800", 0),
        (["0x800", "0x0"], "0x0", "0x800,0x0", 0),
        ("0x801", "0x0", "0x801", 1),
        (["0x800", "0x1000"], "0x0", "0x800,0x1000", 1),
        ("0x800", "0x1", "0x800", 1),
        # The mask is for the EMS code only.
        ("0x0", "0x800", "0x0", 1),
    ],
)
def test_apply_err_get_ignores_ethernet_self_test_bit(
    ems: Any, bms: Any, raw: str, active: int
) -> None:
    """EMS bit 11 stays in the raw code but does not turn Fault on."""
    data: dict[str, Any] = {}
    assert apply_err_get(
        data, {"result": {"id": 0, "EMS_ERR": ems, "BMS_ERR": bms, "INV_ERR": 0, "MPPT_ERR": 0}}
    )
    assert data["err_ems"] == raw
    assert data["err_active_count"] == active
    assert data["err_fault"] is (active > 0)


def test_raw_code_sensors_start_disabled_and_fault_starts_enabled() -> None:
    """Fault is the default signal. Raw codes stay off the device page."""
    assert FAULT_BINARY_SENSOR.entity_registry_enabled_default is True
    assert FAULT_BINARY_SENSOR.device_class == "problem"
    # Fault stays on the device page as the automation signal, like Battery low.
    assert FAULT_BINARY_SENSOR.entity_category is None
    for description in ERR_GET_SENSORS:
        assert description.entity_registry_enabled_default is False
        assert description.entity_category == "diagnostic"


@pytest.mark.asyncio
async def test_old_firmware_registry_has_no_err_entities(hass: HomeAssistant, snapshot) -> None:
    """Firmware that rejects Err.Get keeps the previous entity set."""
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
    assert registry.async_get_entity_id("binary_sensor", DOMAIN, _unique_id("fault")) is None
    for key in CODE_KEYS:
        assert registry.async_get_entity_id("sensor", DOMAIN, _unique_id(key)) is None


@pytest.mark.asyncio
async def test_supported_firmware_publishes_fault_and_raw_codes(hass: HomeAssistant) -> None:
    """Supported firmware turns Fault on and keeps raw code sensors disabled."""
    entry = _entry()
    entry.add_to_hass(hass)
    _enable_code_sensors(hass, entry)
    client = _client(supported=True)
    client.err_state["err"] = dict(FAULT_RESULT)
    await _setup(hass, entry, client)
    assert entry.runtime_data.coordinator.rev40.verdict(CMD_ERR_GET) is MethodVerdict.SUPPORTED
    registry = er.async_get(hass)
    fault_id = registry.async_get_entity_id("binary_sensor", DOMAIN, _unique_id("fault"))
    ems_id = registry.async_get_entity_id("sensor", DOMAIN, _unique_id("err_ems"))
    count_id = registry.async_get_entity_id("sensor", DOMAIN, _unique_id("err_active_count"))
    assert fault_id is not None and ems_id is not None and count_id is not None
    fault = hass.states.get(fault_id)
    assert fault is not None
    assert fault.state == STATE_ON
    assert fault.attributes.get("device_class") == "problem"
    assert hass.states.get(ems_id).state == "0x1000"
    assert hass.states.get(count_id).state == "2"
    fault_entry = registry.async_get(fault_id)
    assert fault_entry is not None
    assert fault_entry.disabled_by is None


@pytest.mark.asyncio
async def test_clear_codes_leave_fault_off(hass: HomeAssistant) -> None:
    """Empty, 0, and 0x0 leave the Fault sensor off."""
    entry = _entry()
    await _setup(hass, entry, _client(supported=True))
    fault_id = er.async_get(hass).async_get_entity_id("binary_sensor", DOMAIN, _unique_id("fault"))
    assert fault_id is not None
    assert hass.states.get(fault_id).state == STATE_OFF
    ems_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, _unique_id("err_ems"))
    assert ems_id is not None
    registered = er.async_get(hass).async_get(ems_id)
    assert registered is not None
    assert registered.disabled_by is not None


def _err_calls(client: Any) -> int:
    return sum(
        1
        for call in client.send_request.await_args_list
        if json.loads(call.args[0]).get("method") == CMD_ERR_GET
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [-32601, 424, 425])
async def test_later_unsupported_error_stops_err_polling(hass: HomeAssistant, code: int) -> None:
    """A later method-not-found, 424, or 425 marks Err.Get unsupported."""
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator

    async def unsupported(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method == CMD_ERR_GET:
            return {"id": 1, "error": {"code": code, "message": "unsupported"}}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=unsupported)
    await coordinator.async_refresh_err_get(force=True)
    await hass.async_block_till_done()
    assert coordinator.rev40.verdict(CMD_ERR_GET) is MethodVerdict.UNSUPPORTED
    calls = _err_calls(client)
    coordinator._last_err_fetch = None
    await coordinator.async_refresh_err_get(force=True)
    assert _err_calls(client) == calls
    fault_id = er.async_get(hass).async_get_entity_id("binary_sensor", DOMAIN, _unique_id("fault"))
    assert fault_id is not None
    assert hass.states.get(fault_id).state == STATE_UNAVAILABLE


@pytest.mark.asyncio
async def test_transient_err_error_uses_phase1_backoff(hass: HomeAssistant) -> None:
    """A -32602 or timeout waits for the phase-1 backoff before the next read."""
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator

    async def invalid(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method == CMD_ERR_GET:
            return {"id": 1, "error": {"code": -32602, "message": "Invalid params"}}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=invalid)
    await coordinator.async_refresh_err_get(force=True)
    assert coordinator.rev40.verdict(CMD_ERR_GET) is MethodVerdict.SUPPORTED
    assert coordinator._err_failures == 1
    calls = _err_calls(client)
    await coordinator.async_refresh_err_get(force=False)
    assert _err_calls(client) == calls

    async def timeout(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method == CMD_ERR_GET:
            raise TimeoutError
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=timeout)
    coordinator._err_next_at = 0.0
    await coordinator.async_refresh_err_get(force=False)
    assert coordinator._err_failures == 2
    assert coordinator._err_backoff == 600.0
    assert coordinator.data["err_fault"] is False


@pytest.mark.asyncio
async def test_three_err_failures_clear_values(hass: HomeAssistant) -> None:
    """Three failed reads make Fault and the raw codes unknown, then recover."""
    entry = _entry()
    entry.add_to_hass(hass)
    _enable_code_sensors(hass, entry)
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator
    fault_id = er.async_get(hass).async_get_entity_id("binary_sensor", DOMAIN, _unique_id("fault"))
    ems_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, _unique_id("err_ems"))
    battery_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, _unique_id("battery_soc"))
    assert fault_id is not None and ems_id is not None and battery_id is not None

    async def invalid(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method == CMD_ERR_GET:
            return {"id": 1, "error": {"code": -32602, "message": "Invalid params"}}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=invalid)
    for _ in range(3):
        await coordinator.async_refresh_err_get(force=True)
    await hass.async_block_till_done()

    assert coordinator.data["err_ems"] is None
    assert coordinator.data["err_fault"] is None
    assert coordinator.rev40.verdict(CMD_ERR_GET) is MethodVerdict.SUPPORTED
    assert hass.states.get(ems_id).state == STATE_UNKNOWN
    assert hass.states.get(fault_id).state == STATE_UNKNOWN
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(battery_id).state != STATE_UNAVAILABLE
    assert coordinator.last_update_success is True

    client.send_request = _client(supported=True).send_request
    coordinator._err_next_at = 0.0
    await coordinator.async_refresh_err_get(force=False)
    await hass.async_block_till_done()
    assert coordinator.data["err_ems"] == "0x0"
    assert hass.states.get(fault_id).state == STATE_OFF
    assert coordinator.rev40.verdict(CMD_ERR_GET) is MethodVerdict.SUPPORTED


@pytest.mark.asyncio
async def test_err_failure_keeps_existing_entities_available(hass: HomeAssistant) -> None:
    """A failed Err.Get read does not mark the battery unavailable."""
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator
    battery_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, _unique_id("battery_soc"))
    fault_id = er.async_get(hass).async_get_entity_id("binary_sensor", DOMAIN, _unique_id("fault"))
    assert battery_id is not None and fault_id is not None

    async def fail_err(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method == CMD_ERR_GET:
            return {"id": 1, "error": {"code": -32602, "message": "Invalid params"}}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=fail_err)
    await coordinator.async_refresh_err_get(force=True)
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert coordinator.last_update_success is True
    assert hass.states.get(battery_id).state != STATE_UNAVAILABLE
    assert hass.states.get(fault_id).state == STATE_OFF
