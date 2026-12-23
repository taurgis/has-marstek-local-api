"""EMS reboot button, reboot window, and old-firmware behaviour."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock

import pytest
from homeassistant.components.button import ButtonDeviceClass
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import format_mac
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.marstek.button import RESTART_EMS_BUTTON
from custom_components.marstek.const import DOMAIN
from custom_components.marstek.helpers.ems_reboot import (
    async_reboot_ems,
    reboot_acknowledged,
    sys_reboot_allowed,
)
from custom_components.marstek.helpers.rev40_capabilities import MethodVerdict
from custom_components.marstek.pymarstek.command_builder import reboot_ems
from custom_components.marstek.pymarstek.const import CMD_SYS_GET_INFO, CMD_SYS_REBOOT
from custom_components.marstek.pymarstek.validators import (
    VALID_METHODS,
    ValidationError,
    validate_command,
    validate_ems_reboot,
)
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


def _client(*, supported: bool, reboot_ok: bool = True) -> Any:
    client = create_mock_client(
        status={
            "battery_soc": 55,
            "device_mode": "auto",
            "battery_power": -250,
            "battery_status": "discharging",
        }
    )
    state = {"reboots": 0, "types": []}

    async def send_request(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        payload = json.loads(message)
        method = payload.get("method")
        if method in {"Energy.GetData", "Err.Get", "Time.Get"}:
            return {"id": 1, "error": {"code": -32601, "message": "Method not found"}}
        if method == CMD_SYS_GET_INFO:
            if not supported:
                return {"id": 1, "error": {"code": -32601, "message": "Method not found"}}
            return {"id": 1, "result": dict(SYS_INFO_RESULT)}
        if method == CMD_SYS_REBOOT:
            state["reboots"] += 1
            state["types"].append((payload.get("params") or {}).get("type"))
            if not reboot_ok:
                return {"id": 1, "result": {"set_result": False}}
            return {"id": 1, "result": {"set_result": True}}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=send_request)
    client.reboot_state = state
    return client


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, client: Any) -> None:
    entry.add_to_hass(hass)
    with patch_marstek_integration(client=client):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        await finish_rev40_probe(entry)
        await hass.async_block_till_done()


def test_reboot_payload_and_ems_only_validation() -> None:
    """Only the EMS target is built, and INV or BMS types are rejected."""
    payload = json.loads(reboot_ems())
    assert payload["method"] == CMD_SYS_REBOOT
    assert payload["params"]["type"] == 1
    validate_command(payload)
    validate_ems_reboot({"type": 1})
    with pytest.raises(ValidationError):
        validate_ems_reboot({"type": 2})
    with pytest.raises(ValidationError):
        validate_ems_reboot({"type": 3})
    with pytest.raises(ValidationError):
        validate_command({"id": 1, "method": CMD_SYS_REBOOT, "params": {"id": 0, "type": 2}})
    assert VALID_METHODS[CMD_SYS_REBOOT].is_write_command is True
    assert RESTART_EMS_BUTTON.device_class == ButtonDeviceClass.RESTART
    assert RESTART_EMS_BUTTON.entity_category == "config"
    assert reboot_acknowledged({"result": {"set_result": True}})
    assert not reboot_acknowledged({"result": {"set_result": False}})
    assert not reboot_acknowledged("nope")


@pytest.mark.asyncio
async def test_reboot_send_is_not_retried() -> None:
    """A timeout or a rejected reply fails once and is not sent again."""
    client = AsyncMock()
    client.send_request = AsyncMock(side_effect=TimeoutError)
    assert await async_reboot_ems(client, "1.2.3.4", 30000, 1.0) is False
    assert client.send_request.await_count == 1
    client.send_request = AsyncMock(return_value={"result": {"set_result": False}})
    assert await async_reboot_ems(client, "1.2.3.4", 30000, 1.0) is False
    assert client.send_request.await_count == 1


@pytest.mark.asyncio
async def test_old_firmware_registry_has_no_restart_ems(hass: HomeAssistant, snapshot) -> None:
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
    assert registry.async_get_entity_id("button", DOMAIN, _unique_id("restart_ems")) is None


@pytest.mark.asyncio
async def test_supported_firmware_adds_restart_ems(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Supported firmware adds Restart EMS and sends the EMS target once."""
    monkeypatch.setattr("custom_components.marstek.coordinator.REBOOT_SETTLE_SECONDS", 0)
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator
    assert coordinator.rev40.verdict(CMD_SYS_GET_INFO) is MethodVerdict.SUPPORTED
    assert sys_reboot_allowed(coordinator.rev40, coordinator.profile)
    registry = er.async_get(hass)
    button_id = registry.async_get_entity_id("button", DOMAIN, _unique_id("restart_ems"))
    assert button_id is not None
    button_entry = registry.async_get(button_id)
    assert button_entry is not None
    assert button_entry.disabled_by is None
    await hass.services.async_call("button", "press", {"entity_id": button_id}, blocking=True)
    assert client.reboot_state["reboots"] == 1
    assert client.reboot_state["types"] == [1]
    assert coordinator._reboot_recover is True

    client.reboot_state["reboots"] = 0
    failing = _client(supported=True, reboot_ok=False)
    coordinator.udp_client.send_request = failing.send_request
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("button", "press", {"entity_id": button_id}, blocking=True)
    assert failing.reboot_state["reboots"] == 1


@pytest.mark.asyncio
async def test_mini_has_no_restart_ems(hass: HomeAssistant) -> None:
    """Venus E mini can answer Sys.GetInfo and cannot send Sys.Reboot."""
    entry = _entry(device_type="Venus E mini", version=301)
    await _setup(hass, entry, _client(supported=True))
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("button", DOMAIN, _unique_id("restart_ems")) is None


@pytest.mark.asyncio
async def test_reboot_window_keeps_entities_available(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Poll failures during the expected reboot keep the last readings."""
    monkeypatch.setattr("custom_components.marstek.coordinator.REBOOT_SETTLE_SECONDS", 0)
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator
    button_id = er.async_get(hass).async_get_entity_id("button", DOMAIN, _unique_id("restart_ems"))
    assert button_id is not None
    await hass.services.async_call("button", "press", {"entity_id": button_id}, blocking=True)
    soc_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, _unique_id("battery_soc"))
    assert soc_id is not None
    before = hass.states.get(soc_id)
    assert before is not None
    client.get_device_status = AsyncMock(side_effect=TimeoutError)
    await coordinator.async_refresh()
    assert coordinator.consecutive_failures == 0
    assert coordinator.last_update_success is True
    after = hass.states.get(soc_id)
    assert after is not None
    assert after.state == before.state
    assert hass.states.get(button_id).state != STATE_UNAVAILABLE


@pytest.mark.asyncio
async def test_reboot_recovery_reprobes_when_the_device_answers(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Recovery waits for a failed poll, then re-probes when the device answers."""
    monkeypatch.setattr("custom_components.marstek.coordinator.REBOOT_SETTLE_SECONDS", 0)
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator
    button_id = er.async_get(hass).async_get_entity_id("button", DOMAIN, _unique_id("restart_ems"))
    assert button_id is not None
    await hass.services.async_call("button", "press", {"entity_id": button_id}, blocking=True)
    coordinator.rev40.methods[CMD_SYS_GET_INFO] = MethodVerdict.UNKNOWN
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert coordinator._reboot_recover is True

    answering = client.get_device_status
    client.get_device_status = AsyncMock(side_effect=TimeoutError)
    await coordinator.async_refresh()
    assert coordinator._reboot_saw_failure is True
    assert coordinator.consecutive_failures == 0

    client.get_device_status = answering
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert coordinator._reboot_recover is False
    assert coordinator.rev40.verdict(CMD_SYS_GET_INFO) is MethodVerdict.SUPPORTED


@pytest.mark.asyncio
async def test_reboot_recovery_starts_after_the_window(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A successful poll after the reboot window starts recovery without a failure."""
    monkeypatch.setattr("custom_components.marstek.coordinator.REBOOT_SETTLE_SECONDS", 0)
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator
    button_id = er.async_get(hass).async_get_entity_id("button", DOMAIN, _unique_id("restart_ems"))
    assert button_id is not None
    await hass.services.async_call("button", "press", {"entity_id": button_id}, blocking=True)
    coordinator.rev40.methods[CMD_SYS_GET_INFO] = MethodVerdict.UNKNOWN
    coordinator._reboot_until = 0.0
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert coordinator._reboot_recover is False
    assert coordinator.rev40.verdict(CMD_SYS_GET_INFO) is MethodVerdict.SUPPORTED


@pytest.mark.asyncio
async def test_unsupported_sys_info_verdict_makes_restart_unavailable(
    hass: HomeAssistant,
) -> None:
    """Restart EMS is unavailable once the Sys.GetInfo verdict is unsupported."""
    entry = _entry()
    await _setup(hass, entry, _client(supported=True))
    coordinator = entry.runtime_data.coordinator
    button_id = er.async_get(hass).async_get_entity_id("button", DOMAIN, _unique_id("restart_ems"))
    assert button_id is not None
    coordinator.rev40.methods[CMD_SYS_GET_INFO] = MethodVerdict.UNSUPPORTED
    coordinator.async_update_listeners()
    await hass.async_block_till_done()
    assert hass.states.get(button_id).state == STATE_UNAVAILABLE
    assert await coordinator.async_reboot_ems() is False
