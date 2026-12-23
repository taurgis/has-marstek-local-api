"""Energy.GetData conversion, counter resets, and old-firmware behaviour."""

from __future__ import annotations

import json
import time
from typing import Any
from unittest.mock import AsyncMock

import pytest
from homeassistant.components.sensor import SensorStateClass
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import format_mac
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.marstek.const import DOMAIN
from custom_components.marstek.helpers.energy_data import apply_energy_data
from custom_components.marstek.helpers.rev40_capabilities import MethodVerdict
from custom_components.marstek.helpers.sensor_descriptions import ENERGY_DATA_SENSORS
from custom_components.marstek.pymarstek.const import CMD_ENERGY_GET_DATA
from custom_components.marstek.pymarstek.rev40 import parse_energy_get_data
from tests.conftest import create_mock_client, finish_rev40_probe, patch_marstek_integration

BLE_MAC = "AA:BB:CC:DD:EE:FF"
LIFETIME_KEYS = ("energy_total_charge", "energy_total_discharge")
PERIOD_KEYS = (
    "energy_day_charge",
    "energy_day_discharge",
    "energy_mon_charge",
    "energy_mon_discharge",
)

ENERGY_RESULT = {
    "id": 0,
    "day_charge": 12,
    "day_discharge": 45,
    "mon_charge": 380,
    "mon_discharge": 1120,
    "total_charge": 5600,
    "total_discharge": 18400,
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


def _client(*, supported: bool, energy: dict[str, Any] | Exception | None = None) -> Any:
    client = create_mock_client(
        status={
            "battery_soc": 55,
            "device_mode": "auto",
            "battery_power": -250,
            "battery_status": "discharging",
        }
    )
    state = {"energy": dict(ENERGY_RESULT)}

    async def send_request(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method in {"Sys.GetInfo", "Err.Get", "Time.Get"}:
            if not supported:
                return {"id": 1, "error": {"code": -32601, "message": "Method not found"}}
            return {"id": 1, "result": {"id": 0}}
        if method == CMD_ENERGY_GET_DATA:
            if not supported:
                return {"id": 1, "error": {"code": -32601, "message": "Method not found"}}
            if isinstance(energy, Exception):
                raise energy
            if isinstance(energy, dict):
                return energy
            return {"id": 1, "result": dict(state["energy"])}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=send_request)
    client.energy_state = state
    return client


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, client: Any) -> None:
    entry.add_to_hass(hass)
    with patch_marstek_integration(client=client):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        await finish_rev40_probe(entry)
        await hass.async_block_till_done()


def test_energy_counters_convert_from_centi_kwh() -> None:
    """0.01 kWh counters become kWh, including the spec example."""
    converted = parse_energy_get_data({"result": ENERGY_RESULT}).as_kwh()
    assert converted["day_charge"] == 0.12
    assert converted["total_charge"] == 56.0
    assert converted["total_discharge"] == 184.0


def test_single_lifetime_glitch_keeps_the_previous_total() -> None:
    """One 0 or missing lifetime reading is ignored when the previous total is above 0."""
    data: dict[str, Any] = {}
    apply_energy_data(data, parse_energy_get_data({"result": ENERGY_RESULT}))
    zero = dict(ENERGY_RESULT)
    zero["total_charge"] = 0
    apply_energy_data(data, parse_energy_get_data({"result": zero}))
    assert data["energy_total_charge"] == 56.0

    missing = dict(ENERGY_RESULT)
    del missing["total_discharge"]
    apply_energy_data(data, parse_energy_get_data({"result": missing}))
    assert data["energy_total_discharge"] == 184.0


def test_repeated_lower_lifetime_value_is_accepted() -> None:
    """A repeated 0, and a lower non-zero total, replace the previous lifetime value."""
    data: dict[str, Any] = {}
    apply_energy_data(data, parse_energy_get_data({"result": ENERGY_RESULT}))
    zero = dict(ENERGY_RESULT)
    zero["total_charge"] = 0
    apply_energy_data(data, parse_energy_get_data({"result": zero}))
    apply_energy_data(data, parse_energy_get_data({"result": zero}))
    assert data["energy_total_charge"] == 0.0

    apply_energy_data(data, parse_energy_get_data({"result": ENERGY_RESULT}))
    lower = dict(ENERGY_RESULT)
    lower["total_charge"] = 5500
    lower["day_charge"] = 1
    apply_energy_data(data, parse_energy_get_data({"result": lower}))
    assert data["energy_total_charge"] == 55.0
    assert data["energy_day_charge"] == 0.01


def test_period_descriptions_use_total_increasing_and_start_disabled() -> None:
    """Every Energy.GetData sensor is total_increasing, and period sensors start disabled."""
    by_key = {description.key: description for description in ENERGY_DATA_SENSORS}
    for key in LIFETIME_KEYS:
        assert by_key[key].state_class is SensorStateClass.TOTAL_INCREASING
        assert by_key[key].entity_registry_enabled_default is True
    for key in PERIOD_KEYS:
        assert by_key[key].state_class is SensorStateClass.TOTAL_INCREASING
        assert by_key[key].entity_registry_enabled_default is False


@pytest.mark.asyncio
async def test_old_firmware_registry_has_no_energy_sensors(hass: HomeAssistant, snapshot) -> None:
    """Firmware that rejects Energy.GetData keeps the previous entity set."""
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
    for key in (*LIFETIME_KEYS, *PERIOD_KEYS):
        assert registry.async_get_entity_id("sensor", DOMAIN, _unique_id(key)) is None


@pytest.mark.asyncio
async def test_supported_firmware_publishes_converted_energy(hass: HomeAssistant) -> None:
    """Supported firmware shows lifetime kWh and leaves period sensors disabled."""
    entry = _entry()
    await _setup(hass, entry, _client(supported=True))
    assert (
        entry.runtime_data.coordinator.rev40.verdict(CMD_ENERGY_GET_DATA) is MethodVerdict.SUPPORTED
    )
    registry = er.async_get(hass)
    charge_id = registry.async_get_entity_id("sensor", DOMAIN, _unique_id("energy_total_charge"))
    discharge_id = registry.async_get_entity_id(
        "sensor", DOMAIN, _unique_id("energy_total_discharge")
    )
    assert charge_id is not None and discharge_id is not None
    assert float(hass.states.get(charge_id).state) == 56.0
    assert float(hass.states.get(discharge_id).state) == 184.0
    charge_entry = registry.async_get(charge_id)
    assert charge_entry is not None
    assert charge_entry.disabled_by is None

    for key in PERIOD_KEYS:
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, _unique_id(key))
        assert entity_id is not None
        registered = registry.async_get(entity_id)
        assert registered is not None
        assert registered.disabled_by is not None


@pytest.mark.asyncio
async def test_energy_failure_keeps_existing_entities_available(hass: HomeAssistant) -> None:
    """A failed Energy.GetData read does not mark the battery unavailable."""
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator
    battery_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, _unique_id("battery_soc"))
    charge_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, _unique_id("energy_total_charge")
    )
    assert battery_id is not None and charge_id is not None

    async def fail_energy(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method == CMD_ENERGY_GET_DATA:
            return {"id": 1, "error": {"code": -32602, "message": "Invalid params"}}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=fail_energy)
    await coordinator.async_refresh_energy_data(force=True)
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert coordinator.last_update_success is True
    assert hass.states.get(battery_id).state != STATE_UNAVAILABLE
    assert float(hass.states.get(charge_id).state) == 56.0


@pytest.mark.asyncio
async def test_day_counter_drop_is_published(hass: HomeAssistant) -> None:
    """A lower day counter is stored so Home Assistant can see the reset."""
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator
    client.energy_state["energy"]["day_charge"] = 3
    await coordinator.async_refresh_energy_data(force=True)
    await hass.async_block_till_done()
    assert coordinator.data["energy_day_charge"] == 0.03
    assert coordinator.data["energy_total_charge"] == 56.0
    assert "energy_day_reset" not in coordinator.data


@pytest.mark.asyncio
async def test_enabled_day_sensor_is_total_increasing(hass: HomeAssistant) -> None:
    """An enabled day sensor uses total_increasing and does not set last_reset."""
    entry = _entry()
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        domain="sensor",
        platform=DOMAIN,
        unique_id=_unique_id("energy_day_charge"),
        config_entry=entry,
        disabled_by=None,
    )
    await _setup(hass, entry, _client(supported=True))
    day_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, _unique_id("energy_day_charge")
    )
    assert day_id is not None
    state = hass.states.get(day_id)
    assert state is not None
    assert float(state.state) == 0.12
    assert state.attributes.get("state_class") == SensorStateClass.TOTAL_INCREASING
    assert "last_reset" not in state.attributes


def _energy_calls(client: Any) -> int:
    return sum(
        1
        for call in client.send_request.await_args_list
        if json.loads(call.args[0]).get("method") == CMD_ENERGY_GET_DATA
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [-32601, 424, 425])
async def test_later_unsupported_error_stops_energy_polling(hass: HomeAssistant, code: int) -> None:
    """A later method-not-found, 424, or 425 marks Energy.GetData unsupported."""
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator

    async def unsupported(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method == CMD_ENERGY_GET_DATA:
            return {"id": 1, "error": {"code": code, "message": "unsupported"}}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=unsupported)
    await coordinator.async_refresh_energy_data(force=True)
    await hass.async_block_till_done()
    assert coordinator.rev40.verdict(CMD_ENERGY_GET_DATA) is MethodVerdict.UNSUPPORTED
    calls = _energy_calls(client)
    coordinator._last_energy_fetch = None
    await coordinator.async_refresh_energy_data(force=True)
    assert _energy_calls(client) == calls
    charge_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, _unique_id("energy_total_charge")
    )
    assert charge_id is not None
    assert hass.states.get(charge_id).state == STATE_UNAVAILABLE


@pytest.mark.asyncio
async def test_transient_energy_error_uses_phase1_backoff(hass: HomeAssistant) -> None:
    """A -32602 or timeout waits for the phase-1 backoff before the next read."""
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator

    async def invalid(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method == CMD_ENERGY_GET_DATA:
            return {"id": 1, "error": {"code": -32602, "message": "Invalid params"}}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=invalid)
    await coordinator.async_refresh_energy_data(force=True)
    assert coordinator.rev40.verdict(CMD_ENERGY_GET_DATA) is MethodVerdict.SUPPORTED
    assert coordinator._energy_failures == 1
    calls = _energy_calls(client)
    await coordinator.async_refresh_energy_data(force=False)
    assert _energy_calls(client) == calls

    async def timeout(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method == CMD_ENERGY_GET_DATA:
            raise TimeoutError
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=timeout)
    coordinator._energy_next_at = 0.0
    await coordinator.async_refresh_energy_data(force=False)
    assert coordinator._energy_failures == 2
    assert coordinator._energy_backoff == 600.0
    assert coordinator.data["energy_total_charge"] == 56.0


@pytest.mark.asyncio
async def test_three_energy_failures_clear_period_totals(hass: HomeAssistant) -> None:
    """Three failed reads clear day and month totals and keep the lifetime total."""
    entry = _entry()
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        domain="sensor",
        platform=DOMAIN,
        unique_id=_unique_id("energy_day_charge"),
        config_entry=entry,
        disabled_by=None,
    )
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator
    day_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, _unique_id("energy_day_charge")
    )
    battery_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, _unique_id("battery_soc"))
    assert day_id is not None and battery_id is not None

    async def invalid(message: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        method = json.loads(message).get("method")
        if method == CMD_ENERGY_GET_DATA:
            return {"id": 1, "error": {"code": -32602, "message": "Invalid params"}}
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=invalid)
    for _ in range(3):
        await coordinator.async_refresh_energy_data(force=True)
    await hass.async_block_till_done()

    assert coordinator.data["energy_day_charge"] is None
    assert coordinator.data["energy_mon_charge"] is None
    assert coordinator.data["energy_total_charge"] == 56.0
    assert coordinator.rev40.verdict(CMD_ENERGY_GET_DATA) is MethodVerdict.SUPPORTED
    assert hass.states.get(day_id).state == STATE_UNKNOWN
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(battery_id).state != STATE_UNAVAILABLE
    assert coordinator.last_update_success is True

    client.send_request = _client(supported=True).send_request
    coordinator._energy_next_at = 0.0
    await coordinator.async_refresh_energy_data(force=False)
    await hass.async_block_till_done()
    assert coordinator.data["energy_day_charge"] == 0.12
    assert coordinator.data["energy_total_charge"] == 56.0
    assert float(hass.states.get(day_id).state) == 0.12
    assert coordinator.rev40.verdict(CMD_ENERGY_GET_DATA) is MethodVerdict.SUPPORTED


@pytest.mark.asyncio
async def test_lifetime_totals_become_unknown_after_a_day(hass: HomeAssistant) -> None:
    """Lifetime totals become unknown after 24 hours without a successful read."""
    entry = _entry()
    client = _client(supported=True)
    await _setup(hass, entry, client)
    coordinator = entry.runtime_data.coordinator
    charge_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, _unique_id("energy_total_charge")
    )
    assert charge_id is not None
    coordinator._last_energy_success_at = time.time() - (24 * 60 * 60) - 1
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert coordinator.data["energy_total_charge"] is None
    assert hass.states.get(charge_id).state == STATE_UNKNOWN
    assert coordinator.last_update_success is True
