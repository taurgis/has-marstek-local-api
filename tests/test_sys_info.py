"""Sys.GetInfo read-back, diagnostic sensors, and failure handling."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock

import pytest
from homeassistant.const import ATTR_ASSUMED_STATE, STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import format_mac
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.marstek.const import DOMAIN
from custom_components.marstek.helpers.entry_metadata import apply_entry_metadata_update
from custom_components.marstek.helpers.rev40_capabilities import MethodVerdict
from custom_components.marstek.pymarstek.const import CMD_SYS_GET_INFO
from tests.conftest import create_mock_client, finish_rev40_probe, patch_marstek_integration

BLE_MAC = "AA:BB:CC:DD:EE:FF"
DISABLED_SYS_INFO_KEYS = (
    "ems_app_version",
    "bms_version",
    "inverter_version",
    "boot_version",
    "ble_connected",
)

SYS_INFO_RESULT = {
    "id": 0,
    "dod": 60,
    "ble_state": 1,
    "ble_adv_en": 0,
    "led_state": 1,
    "ems_app_ver": 1516,
    "boot_ver": 18,
    "set_ver": 2,
    "bms_ver": 115,
    "inv_ver": 2111,
    "max_charge_power": 800,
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


def _client(*, supported: bool, sys_info: dict[str, Any] | Exception | None = None) -> Any:
    client = create_mock_client(
        status={
            "battery_soc": 55,
            "device_mode": "auto",
            "battery_power": -250,
            "battery_status": "discharging",
        }
    )
    state = {"info": dict(SYS_INFO_RESULT)}

    async def send_request(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        params = json.loads(message).get("params") or {}
        if method in {"Energy.GetData", "Err.Get", "Time.Get"}:
            if not supported:
                return {"id": 1, "error": {"code": -32601, "message": "Method not found"}}
            return {"id": 1, "result": {"id": 0}}
        if method == CMD_SYS_GET_INFO:
            if not supported:
                return {"id": 1, "error": {"code": -32601, "message": "Method not found"}}
            if isinstance(sys_info, Exception):
                raise sys_info
            if isinstance(sys_info, dict):
                return sys_info
            return {"id": 1, "result": dict(state["info"])}
        if method == "DOD.SET":
            state["info"]["dod"] = params["value"]
            return {"result": {"set_result": True}}
        if method == "Led.Ctrl":
            state["info"]["led_state"] = params["state"]
            return {"result": {"set_result": True}}
        if method == "Ble.Adv":
            state["info"]["ble_adv_en"] = params["enable"]
            return {"result": {"set_result": True}}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=send_request)
    client.sys_info_state = state
    return client


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, client: Any) -> None:
    entry.add_to_hass(hass)
    with patch_marstek_integration(client=client):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        await finish_rev40_probe(entry)
        await hass.async_block_till_done()


@pytest.mark.asyncio
async def test_old_firmware_registry_has_no_sys_info_sensors(hass: HomeAssistant, snapshot) -> None:
    """Firmware that rejects Sys.GetInfo keeps the previous entity set."""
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
    number_id = registry.async_get_entity_id("number", DOMAIN, _unique_id("depth_of_discharge"))
    assert number_id is not None
    state = hass.states.get(number_id)
    assert state is not None
    assert state.attributes.get(ATTR_ASSUMED_STATE) is True
    led_id = registry.async_get_entity_id("switch", DOMAIN, _unique_id("panel_led"))
    assert led_id is not None
    led = hass.states.get(led_id)
    assert led is not None
    assert led.attributes.get(ATTR_ASSUMED_STATE) is True


@pytest.mark.asyncio
async def test_supported_firmware_reads_sys_info_into_controls_and_sensors(
    hass: HomeAssistant,
) -> None:
    """A supported Sys.GetInfo fills the controls and the diagnostic sensors."""
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    assert entry.runtime_data.coordinator.rev40.verdict(CMD_SYS_GET_INFO) is MethodVerdict.SUPPORTED

    registry = er.async_get(hass)
    number_id = registry.async_get_entity_id("number", DOMAIN, _unique_id("depth_of_discharge"))
    assert number_id is not None
    number = hass.states.get(number_id)
    assert number is not None
    assert float(number.state) == 60
    assert number.attributes.get(ATTR_ASSUMED_STATE) is not True

    led_id = registry.async_get_entity_id("switch", DOMAIN, _unique_id("panel_led"))
    ble_id = registry.async_get_entity_id("switch", DOMAIN, _unique_id("bluetooth_advertising"))
    assert led_id is not None and ble_id is not None
    assert hass.states.get(led_id).state == STATE_ON
    assert hass.states.get(ble_id).state == STATE_OFF
    assert hass.states.get(led_id).attributes.get(ATTR_ASSUMED_STATE) is not True

    for key in DISABLED_SYS_INFO_KEYS:
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, _unique_id(key))
        assert entity_id is not None
        registered = registry.async_get(entity_id)
        assert registered is not None
        assert registered.disabled_by is not None

    power_id = registry.async_get_entity_id("sensor", DOMAIN, _unique_id("max_charge_power"))
    assert power_id is not None
    power_entry = registry.async_get(power_id)
    assert power_entry is not None
    assert power_entry.disabled_by is None
    power = hass.states.get(power_id)
    assert power is not None
    assert float(power.state) == 800

    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, format_mac(BLE_MAC)), entry.entry_id
    )
    assert device is not None
    assert device.sw_version == "152"
    assert device.hw_version == "18"


@pytest.mark.asyncio
async def test_software_version_stays_the_discovery_firmware(hass: HomeAssistant) -> None:
    """Setup, a firmware metadata write, and a reload keep sw_version stable."""
    entry = _entry()
    client = _client(supported=True)
    entry.add_to_hass(hass)
    with patch_marstek_integration(client=client):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        await finish_rev40_probe(entry)
        await hass.async_block_till_done()

        device = dr.async_get(hass).async_get_device_by_identifier(
            (DOMAIN, format_mac(BLE_MAC)), entry.entry_id
        )
        assert device is not None
        assert device.sw_version == "152"
        assert device.hw_version == "18"

        apply_entry_metadata_update(
            hass,
            entry,
            {
                "ble_mac": BLE_MAC,
                "mac": BLE_MAC,
                "device_type": "VenusE 3.0",
                "version": 153,
                "wifi_name": "marstek",
                "wifi_mac": "11:22:33:44:55:66",
            },
        )
        await hass.async_block_till_done()
        await finish_rev40_probe(entry)
        await entry.runtime_data.coordinator.async_refresh_sys_info(force=True)
        await hass.async_block_till_done()
        device = dr.async_get(hass).async_get_device_by_identifier(
            (DOMAIN, format_mac(BLE_MAC)), entry.entry_id
        )
        assert device is not None
        assert device.sw_version == "153"

        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        await finish_rev40_probe(entry)
        await hass.async_block_till_done()

    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, format_mac(BLE_MAC)), entry.entry_id
    )
    assert device is not None
    assert device.sw_version == "153"
    assert device.hw_version == "18"


@pytest.mark.asyncio
async def test_write_reads_sys_info_back(hass: HomeAssistant) -> None:
    """A DOD, LED, or Bluetooth write is followed by a Sys.GetInfo read."""
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    registry = er.async_get(hass)
    number_id = registry.async_get_entity_id("number", DOMAIN, _unique_id("depth_of_discharge"))
    led_id = registry.async_get_entity_id("switch", DOMAIN, _unique_id("panel_led"))
    ble_id = registry.async_get_entity_id("switch", DOMAIN, _unique_id("bluetooth_advertising"))
    assert number_id and led_id and ble_id

    before = client.send_request.call_count
    await hass.services.async_call(
        "number", "set_value", {"entity_id": number_id, "value": 45}, blocking=True
    )
    await hass.services.async_call("switch", "turn_off", {"entity_id": led_id}, blocking=True)
    await hass.services.async_call("switch", "turn_on", {"entity_id": ble_id}, blocking=True)
    methods = [
        json.loads(call.args[0])["method"] for call in client.send_request.call_args_list[before:]
    ]
    assert methods == [
        "DOD.SET",
        CMD_SYS_GET_INFO,
        "Led.Ctrl",
        CMD_SYS_GET_INFO,
        "Ble.Adv",
        CMD_SYS_GET_INFO,
    ]
    assert float(hass.states.get(number_id).state) == 45
    assert hass.states.get(led_id).state == STATE_OFF
    assert hass.states.get(ble_id).state == STATE_ON


@pytest.mark.asyncio
async def test_sys_info_failure_keeps_existing_entities_available(hass: HomeAssistant) -> None:
    """A failed Sys.GetInfo read does not mark the battery unavailable."""
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator
    battery_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, _unique_id("battery_soc"))
    assert battery_id is not None
    assert hass.states.get(battery_id).state != STATE_UNAVAILABLE

    async def fail_sys_info(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method == CMD_SYS_GET_INFO:
            raise TimeoutError
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=fail_sys_info)
    await coordinator.async_refresh_sys_info(force=True)
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert coordinator.last_update_success is True
    assert hass.states.get(battery_id).state != STATE_UNAVAILABLE
    number_id = er.async_get(hass).async_get_entity_id(
        "number", DOMAIN, _unique_id("depth_of_discharge")
    )
    assert number_id is not None
    assert float(hass.states.get(number_id).state) == 60
