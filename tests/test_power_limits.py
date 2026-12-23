"""Max charge power and power-version controls."""

from __future__ import annotations

import json
import logging
from typing import Any
from unittest.mock import AsyncMock

import pytest
from homeassistant.components.number import NumberDeviceClass, NumberMode
from homeassistant.const import STATE_UNAVAILABLE, EntityCategory, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import format_mac
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.marstek.const import DOMAIN
from custom_components.marstek.firmware_profile import resolve_firmware_profile
from custom_components.marstek.helpers.power_limits import (
    async_send_power_write,
    log_unknown_top_tier,
    model_top_tier_w,
    power_option_watts,
    power_version_options,
    read_back_int,
    set_ver_watts,
)
from custom_components.marstek.helpers.rev40_capabilities import MethodVerdict
from custom_components.marstek.number import MAX_CHARGE_POWER_NUMBER
from custom_components.marstek.pymarstek.command_builder import (
    set_max_charge_power,
    set_power_version,
)
from custom_components.marstek.pymarstek.const import (
    CMD_SET_MAX_CHARGE_POWER,
    CMD_SET_VER,
    CMD_SYS_GET_INFO,
)
from custom_components.marstek.pymarstek.validators import ValidationError
from custom_components.marstek.select import POWER_VERSION_SELECT
from tests.conftest import create_mock_client, finish_rev40_probe, patch_marstek_integration
from tests.test_sys_info import SYS_INFO_RESULT

BLE_MAC = "AA:BB:CC:DD:EE:FF"


def _unique_id(key: str) -> str:
    return f"{format_mac(BLE_MAC)}_{key}"


def _entry(*, version: int = 152, device_type: str = "VenusE 3.0") -> MockConfigEntry:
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
    )


def _client(*, supported: bool, write_ok: bool = True) -> Any:
    client = create_mock_client(
        status={
            "battery_soc": 55,
            "device_mode": "auto",
            "battery_power": -250,
            "battery_status": "discharging",
        }
    )
    state = {"info": dict(SYS_INFO_RESULT), "writes": []}

    async def send_request(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        payload = json.loads(message)
        method = payload.get("method")
        params = payload.get("params") or {}
        if method in {"Energy.GetData", "Err.Get", "Time.Get"}:
            return {"id": 1, "error": {"code": -32601, "message": "Method not found"}}
        if method == CMD_SYS_GET_INFO:
            if not supported:
                return {"id": 1, "error": {"code": -32601, "message": "Method not found"}}
            return {"id": 1, "result": dict(state["info"])}
        if method in {CMD_SET_MAX_CHARGE_POWER, CMD_SET_VER}:
            state["writes"].append((method, dict(params)))
            if not write_ok:
                return {"id": 1, "result": {"set_result": False}}
            if method == CMD_SET_MAX_CHARGE_POWER:
                state["info"]["max_charge_power"] = params["power"]
            else:
                watts = params["version"]
                state["info"]["set_ver"] = {2500: 0, 800: 1, 1500: 5}.get(watts, watts)
            return {"id": 1, "result": {"set_result": True}}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=send_request)
    client.power_state = state
    return client


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, client: Any) -> None:
    entry.add_to_hass(hass)
    with patch_marstek_integration(client=client):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        await finish_rev40_probe(entry)
        await hass.async_block_till_done()


def test_power_payloads_and_model_tiers() -> None:
    """Writes send watts, and each known family has a two-position option list."""
    charge = json.loads(set_max_charge_power(800))
    version = json.loads(set_power_version(2500))
    assert charge["method"] == CMD_SET_MAX_CHARGE_POWER
    assert charge["params"]["power"] == 800
    assert version["method"] == CMD_SET_VER
    assert version["params"]["version"] == 2500
    assert MAX_CHARGE_POWER_NUMBER.entity_category == EntityCategory.CONFIG
    assert POWER_VERSION_SELECT.entity_category == EntityCategory.CONFIG
    assert power_version_options(resolve_firmware_profile("VenusA", 152)) == ["800 W", "1500 W"]
    assert power_version_options(resolve_firmware_profile("VenusD", 152)) == ["800 W", "2500 W"]
    assert power_version_options(resolve_firmware_profile("VenusE 3.0", 152)) == [
        "800 W",
        "2500 W",
    ]
    assert model_top_tier_w(resolve_firmware_profile("UnknownBox", 152)) is None
    assert set_ver_watts(1) == 800
    assert set_ver_watts(2) == 600
    assert set_ver_watts(True) is None
    assert power_option_watts("800 W") == 800
    assert power_option_watts("800") is None
    assert power_option_watts("8a W") is None
    assert read_back_int(None, "sys_set_ver") is None
    assert read_back_int({"sys_set_ver": True}, "sys_set_ver") is None
    assert read_back_int({"sys_set_ver": 1}, "sys_set_ver") == 1


def test_unknown_top_tier_is_logged_once_per_coordinator(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An unknown family logs once per coordinator, and again after a reload."""

    class _Coordinator:
        def __init__(self) -> None:
            self.profile = resolve_firmware_profile("UnknownBox", 152)
            self.unknown_top_tier_logged = False

    first = _Coordinator()
    second = _Coordinator()
    with caplog.at_level(logging.INFO):
        log_unknown_top_tier(first)
        log_unknown_top_tier(first)
        log_unknown_top_tier(second)
    assert caplog.text.count("No power-version select") == 2


@pytest.mark.asyncio
async def test_old_firmware_registry_has_no_power_controls(hass: HomeAssistant, snapshot) -> None:
    """Firmware that rejects Sys.GetInfo does not add the power controls."""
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
    assert (
        registry.async_get_entity_id("number", DOMAIN, _unique_id("max_charge_power_limit")) is None
    )
    assert registry.async_get_entity_id("select", DOMAIN, _unique_id("power_version")) is None


@pytest.mark.asyncio
async def test_supported_firmware_writes_and_reads_back(hass: HomeAssistant) -> None:
    """Supported firmware adds both controls and follows the Sys.GetInfo read-back."""
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    registry = er.async_get(hass)
    number_id = registry.async_get_entity_id("number", DOMAIN, _unique_id("max_charge_power_limit"))
    select_id = registry.async_get_entity_id("select", DOMAIN, _unique_id("power_version"))
    assert number_id is not None
    assert select_id is not None
    number = hass.states.get(number_id)
    select = hass.states.get(select_id)
    assert number is not None
    assert select is not None
    assert number.state == "800.0"
    assert number.attributes["unit_of_measurement"] == UnitOfPower.WATT
    assert number.attributes["device_class"] == NumberDeviceClass.POWER
    assert number.attributes["mode"] == NumberMode.BOX
    assert number.attributes["max"] == 2500
    assert select.state == "unknown"
    assert select.attributes["options"] == ["800 W", "2500 W"]

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": number_id, "value": 1200},
        blocking=True,
    )
    assert client.power_state["writes"][-1] == (CMD_SET_MAX_CHARGE_POWER, {"id": 0, "power": 1200})
    assert hass.states.get(number_id).state == "1200.0"

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": select_id, "option": "2500 W"},
        blocking=True,
    )
    assert client.power_state["writes"][-1] == (CMD_SET_VER, {"id": 0, "version": 2500})
    assert hass.states.get(select_id).state == "2500 W"

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": select_id, "option": "800 W"},
        blocking=True,
    )
    assert hass.states.get(select_id).state == "800 W"


@pytest.mark.asyncio
async def test_failed_power_writes_are_not_retried(hass: HomeAssistant) -> None:
    """A rejected write raises once and is not sent again."""
    entry = _entry()
    client = _client(supported=True, write_ok=False)
    await _setup(hass, entry, client)
    registry = er.async_get(hass)
    number_id = registry.async_get_entity_id("number", DOMAIN, _unique_id("max_charge_power_limit"))
    select_id = registry.async_get_entity_id("select", DOMAIN, _unique_id("power_version"))
    assert number_id is not None
    assert select_id is not None
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": number_id, "value": 1000},
            blocking=True,
        )
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": select_id, "option": "800 W"},
            blocking=True,
        )
    assert [method for method, _params in client.power_state["writes"]] == [
        CMD_SET_MAX_CHARGE_POWER,
        CMD_SET_VER,
    ]


@pytest.mark.asyncio
async def test_mini_has_no_power_controls(hass: HomeAssistant) -> None:
    """Venus E mini can answer Sys.GetInfo and cannot send the power writes."""
    entry = _entry(device_type="Venus E mini", version=301)
    await _setup(hass, entry, _client(supported=True))
    registry = er.async_get(hass)
    assert (
        registry.async_get_entity_id("number", DOMAIN, _unique_id("max_charge_power_limit")) is None
    )
    assert registry.async_get_entity_id("select", DOMAIN, _unique_id("power_version")) is None


@pytest.mark.asyncio
async def test_unsupported_verdict_makes_power_controls_unavailable(
    hass: HomeAssistant,
) -> None:
    """Both controls are unavailable once the Sys.GetInfo verdict is unsupported."""
    entry = _entry()
    await _setup(hass, entry, _client(supported=True))
    coordinator = entry.runtime_data.coordinator
    registry = er.async_get(hass)
    number_id = registry.async_get_entity_id("number", DOMAIN, _unique_id("max_charge_power_limit"))
    select_id = registry.async_get_entity_id("select", DOMAIN, _unique_id("power_version"))
    assert number_id is not None
    assert select_id is not None
    coordinator.rev40.methods[CMD_SYS_GET_INFO] = MethodVerdict.UNSUPPORTED
    coordinator.async_update_listeners()
    await hass.async_block_till_done()
    assert hass.states.get(number_id).state == STATE_UNAVAILABLE
    assert hass.states.get(select_id).state == STATE_UNAVAILABLE


@pytest.mark.asyncio
async def test_power_writes_are_refused_when_no_longer_allowed(
    hass: HomeAssistant,
) -> None:
    """A write is refused and not sent once the Sys.GetInfo verdict disallows it."""
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator
    registry = er.async_get(hass)
    number_id = registry.async_get_entity_id("number", DOMAIN, _unique_id("max_charge_power_limit"))
    select_id = registry.async_get_entity_id("select", DOMAIN, _unique_id("power_version"))
    assert number_id is not None
    assert select_id is not None
    number = hass.data["number"].get_entity(number_id)
    select = hass.data["select"].get_entity(select_id)
    assert number is not None
    assert select is not None
    coordinator.rev40.methods[CMD_SYS_GET_INFO] = MethodVerdict.UNSUPPORTED
    with pytest.raises(HomeAssistantError) as number_error:
        await number.async_set_native_value(1000)
    with pytest.raises(HomeAssistantError) as select_error:
        await select.async_select_option("800 W")
    assert number_error.value.translation_key == "power_write_not_allowed"
    assert select_error.value.translation_key == "power_write_not_allowed"
    assert client.power_state["writes"] == []


@pytest.mark.asyncio
async def test_out_of_range_charge_power_is_rejected(hass: HomeAssistant) -> None:
    """A charge limit above the model top tier is rejected before the write."""
    entry = _entry(device_type="VenusA")
    client = _client(supported=True)
    await _setup(hass, entry, client)
    number_id = er.async_get(hass).async_get_entity_id(
        "number", DOMAIN, _unique_id("max_charge_power_limit")
    )
    assert number_id is not None
    assert hass.states.get(number_id).attributes["max"] == 1500
    with pytest.raises((HomeAssistantError, ServiceValidationError)):
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": number_id, "value": 1600},
            blocking=True,
        )
    assert client.power_state["writes"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "key"),
    [
        (TimeoutError(), "sys_write_timeout"),
        (ValidationError("bad power", "power"), "sys_write_invalid"),
        (OSError("socket closed"), "sys_write_failed"),
    ],
)
async def test_power_write_maps_transport_errors(error: Exception, key: str) -> None:
    """A power write reports the transport failure and does not retry."""
    entry = _entry()
    client = AsyncMock()
    client.send_request = AsyncMock(side_effect=error)
    client.pause_polling = AsyncMock()
    client.resume_polling = AsyncMock()
    refreshed = {"count": 0}

    async def refresh() -> None:
        refreshed["count"] += 1

    with pytest.raises(HomeAssistantError) as exc_info:
        await async_send_power_write(client, set_max_charge_power(800), entry, refresh)
    assert exc_info.value.translation_key == key
    assert client.send_request.await_count == 1
    assert refreshed["count"] == 0
