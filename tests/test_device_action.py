"""Tests for Marstek device actions."""

import json
from contextlib import contextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import voluptuous as vol
from homeassistant.const import CONF_DEVICE_ID, CONF_DOMAIN, CONF_HOST, CONF_TYPE
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import format_mac

from custom_components.marstek.const import (
    CONF_ACTION_CHARGE_POWER,
    CONF_ACTION_DISCHARGE_POWER,
    CONF_SOCKET_LIMIT,
    DEFAULT_UDP_PORT,
    DOMAIN,
)
from custom_components.marstek.device_action import (
    ACTION_CHARGE,
    ACTION_DISCHARGE,
    ACTION_STOP,
    async_call_action_from_config,
    async_get_actions,
    async_validate_action_config,
)
from custom_components.marstek.helpers.device_lookup import async_lookup_device_by_identifier

DEVICE_IDENTIFIER = format_mac("AA:BB:CC:DD:EE:FF")


def _verify_status(*, charge: bool | None = None, mode: str = "Manual") -> dict[str, Any]:
    """Build a Venus E-style ES.GetStatus payload for action verification.

    Real Venus E replies omit ``bat_power``; the parser falls back to
    ``pv_power - ongrid_power`` (API convention) then converts to HA signs.
    """
    if charge is True:
        return {"result": {"mode": mode, "pv_power": 0, "ongrid_power": -500}}
    if charge is False:
        return {"result": {"mode": mode, "pv_power": 0, "ongrid_power": 500}}
    return {
        "result": {
            "mode": mode,
            "pv_power": 0,
            "ongrid_power": 0,
            "offgrid_power": 0,
        }
    }


def _mock_client(status=None, mode_response=None):
    """Create a mock MarstekUDPClient."""
    client = MagicMock()
    client.async_setup = AsyncMock(return_value=None)
    client.async_cleanup = AsyncMock(return_value=None)
    client.send_request = AsyncMock(return_value=mode_response or _verify_status(charge=True))
    client.fetch_es_mode = AsyncMock(return_value={"device_mode": "manual"})
    client.get_device_status = AsyncMock(
        return_value=status
        or {
            "device_mode": "SelfUse",
            "battery_soc": 55,
            "battery_power": 120,
        }
    )
    client.pause_polling = AsyncMock(return_value=None)
    client.resume_polling = AsyncMock(return_value=None)
    client.begin_poll_cycle = AsyncMock(return_value=True)
    client.end_poll_cycle = AsyncMock(return_value=None)
    return client


def _mock_scanner():
    """Create a mock MarstekScanner."""
    scanner = MagicMock()
    scanner.async_setup = AsyncMock(return_value=None)
    return scanner


@contextmanager
def _patch_all(client=None, scanner=None):
    """Patch MarstekUDPClient and MarstekScanner for tests."""
    client = client or _mock_client()
    scanner = scanner or _mock_scanner()

    with (
        patch("custom_components.marstek.MarstekUDPClient", return_value=client),
        patch("custom_components.marstek.scanner.MarstekScanner.async_get", return_value=scanner),
        patch("custom_components.marstek.device_action.asyncio.sleep", new_callable=AsyncMock),
    ):
        yield client, scanner


async def test_async_get_actions(hass, mock_config_entry):
    """Test getting available actions for a Marstek device."""
    mock_config_entry.add_to_hass(hass)

    client = _mock_client()
    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        actions = await async_get_actions(hass, device.id)
        action_types = {action[CONF_TYPE] for action in actions}

        assert ACTION_CHARGE in action_types
        assert ACTION_DISCHARGE in action_types
        assert ACTION_STOP in action_types


@pytest.mark.parametrize(
    "action_type,expected_power_negative",
    [
        (ACTION_CHARGE, True),
        (ACTION_DISCHARGE, False),
        (ACTION_STOP, None),
    ],
)
async def test_device_actions_pause_and_resume(
    hass, mock_config_entry, action_type, expected_power_negative
):
    """Test device actions pause polling during execution and resume after."""
    mock_config_entry.add_to_hass(hass)

    # Mock response based on action type (Venus E omits bat_power)
    if expected_power_negative is True:
        mode_response = _verify_status(charge=True)
    elif expected_power_negative is False:
        mode_response = _verify_status(charge=False)
    else:
        mode_response = _verify_status(charge=None)

    client = _mock_client(mode_response=mode_response)
    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: action_type,
        }

        await async_call_action_from_config(hass, config, {}, None)

        # Verify polling was paused and resumed
        client.pause_polling.assert_called()
        client.resume_polling.assert_called()


async def test_device_action_invalid_device(hass, mock_config_entry):
    """Test device action with invalid device ID."""
    mock_config_entry.add_to_hass(hass)

    client = _mock_client()
    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        config = {
            CONF_DEVICE_ID: "invalid_device_id",
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_CHARGE,
        }

        from homeassistant.components.device_automation import InvalidDeviceAutomationConfig

        with pytest.raises(InvalidDeviceAutomationConfig):
            await async_call_action_from_config(hass, config, {}, None)


async def test_device_action_power_out_of_range_socket_limit_default(hass, mock_config_entry):
    """Test device action rejects power above socket limit by default for Venus E."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        data={
            **mock_config_entry.data,
            "device_type": "Venus E 3.0",
        },
        options={
            CONF_ACTION_DISCHARGE_POWER: 2500,
        },
    )

    client = _mock_client()
    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_DISCHARGE,
        }

        from homeassistant.exceptions import ServiceValidationError

        with pytest.raises(ServiceValidationError, match="Requested power"):
            await async_call_action_from_config(hass, config, {}, None)


async def test_device_action_power_out_of_range_model_limit(hass, mock_config_entry):
    """Test device action rejects power above model max for Venus A."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        data={
            **mock_config_entry.data,
            "device_type": "Venus A",
        },
        options={
            CONF_ACTION_CHARGE_POWER: -1501,
        },
    )

    client = _mock_client()
    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_CHARGE,
        }

        from homeassistant.exceptions import ServiceValidationError

        with pytest.raises(ServiceValidationError, match="Requested power"):
            await async_call_action_from_config(hass, config, {}, None)


async def test_device_action_charge_allows_high_power_socket_limit_default(hass, mock_config_entry):
    """Test charge action allows high power even when socket limit is on by default."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        data={
            **mock_config_entry.data,
            "device_type": "Venus E 3.0",
        },
        options={
            CONF_ACTION_CHARGE_POWER: -2000,  # Above 800W socket limit
        },
    )

    client = _mock_client()
    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_CHARGE,
        }

        await async_call_action_from_config(hass, config, {}, None)
        client.pause_polling.assert_called()
        client.resume_polling.assert_called()


async def test_device_action_charge_allows_high_power_socket_limit_explicit_true(
    hass, mock_config_entry
):
    """Test charge action allows high power even when socket limit is explicitly enabled."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        data={
            **mock_config_entry.data,
            "device_type": "Venus E 3.0",
        },
        options={
            CONF_ACTION_CHARGE_POWER: -2000,  # Above 800W socket limit
            CONF_SOCKET_LIMIT: True,
        },
    )

    client = _mock_client()
    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_CHARGE,
        }

        await async_call_action_from_config(hass, config, {}, None)
        client.pause_polling.assert_called()
        client.resume_polling.assert_called()


async def test_device_action_charge_allows_high_power_without_socket_limit(hass, mock_config_entry):
    """Test charge action allows high power when socket limit is disabled."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        data={
            **mock_config_entry.data,
            "device_type": "Venus E 3.0",
        },
        options={
            CONF_ACTION_CHARGE_POWER: -2000,  # Above 800W but allowed without socket limit
            CONF_SOCKET_LIMIT: False,
        },
    )

    client = _mock_client()
    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_CHARGE,
        }

        await async_call_action_from_config(hass, config, {}, None)
        client.pause_polling.assert_called()
        client.resume_polling.assert_called()


async def test_device_action_polling_active_during_verification_delay(hass, mock_config_entry):
    """Test polling is resumed BEFORE verification delay sleep (not blocked during wait)."""
    mock_config_entry.add_to_hass(hass)

    call_order: list[str] = []

    client = _mock_client(mode_response=_verify_status(charge=True))

    # Track call order
    original_pause = client.pause_polling
    original_resume = client.resume_polling

    async def track_pause(host: str) -> None:
        call_order.append("pause")
        return await original_pause(host)

    async def track_resume(host: str) -> None:
        call_order.append("resume")
        return await original_resume(host)

    client.pause_polling = AsyncMock(side_effect=track_pause)
    client.resume_polling = AsyncMock(side_effect=track_resume)

    with (
        patch("custom_components.marstek.MarstekUDPClient", return_value=client),
        patch(
            "custom_components.marstek.scanner.MarstekScanner.async_get",
            return_value=_mock_scanner(),
        ),
        patch(
            "custom_components.marstek.device_action.asyncio.sleep",
            new_callable=AsyncMock,
        ) as mock_sleep,
    ):
        # Track sleep calls in order
        async def track_sleep(delay: float) -> None:
            call_order.append(f"sleep_{delay}")

        mock_sleep.side_effect = track_sleep

        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_CHARGE,
        }

        await async_call_action_from_config(hass, config, {}, None)

        # Key assertion: Resume must come BEFORE the 75s verification delay sleep
        # Expected order: pause -> resume -> sleep_75.0 -> pause -> resume
        # Find the first big sleep (verification delay)
        verification_sleep_idx = None
        for i, call in enumerate(call_order):
            if call.startswith("sleep_") and float(call.split("_")[1]) > 30:
                verification_sleep_idx = i
                break

        assert verification_sleep_idx is not None, (
            f"No verification delay sleep found in {call_order}"
        )

        # Before verification sleep, we must have: pause, resume (at least one complete cycle)
        pre_sleep_calls = call_order[:verification_sleep_idx]
        assert "pause" in pre_sleep_calls, f"No pause before verification delay: {pre_sleep_calls}"
        assert "resume" in pre_sleep_calls, (
            f"No resume before verification delay: {pre_sleep_calls}"
        )

        # The resume for send must come before the verification delay sleep
        last_resume_before_sleep = max(i for i, c in enumerate(pre_sleep_calls) if c == "resume")
        assert last_resume_before_sleep < verification_sleep_idx, (
            f"Polling should be active during verification delay. Order: {call_order}"
        )


async def test_async_get_actions_device_not_found(hass):
    """Test async_get_actions returns empty list when device not found."""
    actions = await async_get_actions(hass, "nonexistent_device_id")
    assert actions == []


async def test_async_get_actions_device_not_in_domain(hass, mock_config_entry):
    """Test async_get_actions returns empty list when device is not in marstek domain."""
    # Must add config entry to hass first
    mock_config_entry.add_to_hass(hass)

    # Create a device with a different domain identifier
    device_registry = dr.async_get(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=mock_config_entry.entry_id,
        identifiers={("other_domain", "some_id")},
    )

    actions = await async_get_actions(hass, device.id)
    assert actions == []


async def test_device_action_entry_not_found(hass, mock_config_entry):
    """Test device action raises error when config entry not found."""
    mock_config_entry.add_to_hass(hass)

    client = _mock_client()
    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        # Unload the entry to simulate entry not loaded
        await hass.config_entries.async_unload(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_CHARGE,
        }

        from homeassistant.components.device_automation import InvalidDeviceAutomationConfig

        with pytest.raises(InvalidDeviceAutomationConfig):
            await async_call_action_from_config(hass, config, {}, None)


async def test_device_action_retry_on_send_failure(hass, mock_config_entry):
    """Test device action retries when send_request fails."""
    mock_config_entry.add_to_hass(hass)

    # Mock client that fails first send, succeeds on retry and verification
    client = _mock_client()
    send_call_count = 0

    async def mock_send_request(*args, **kwargs):
        nonlocal send_call_count
        send_call_count += 1
        msg = args[0] if args else ""
        # Fail the first ES.SetMode command
        if send_call_count == 1 and "ES.SetMode" in msg:
            raise TimeoutError("Simulated timeout")
        # All ES.GetStatus (verification) calls succeed
        return _verify_status(charge=True)

    client.send_request = AsyncMock(side_effect=mock_send_request)

    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_CHARGE,
        }

        await async_call_action_from_config(hass, config, {}, None)
        # Should have made multiple calls (send failed, retried, verified)
        assert send_call_count >= 2


async def test_validate_action_config_power_out_of_range(hass, mock_config_entry):
    """Test action config validation enforces device limits."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        data={
            **mock_config_entry.data,
            "device_type": "Venus E 3.0",
        },
    )

    client = _mock_client()
    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_DISCHARGE,
            "power": 2500,
        }

        from homeassistant.components.device_automation import InvalidDeviceAutomationConfig

        with pytest.raises(InvalidDeviceAutomationConfig, match="Requested power"):
            await async_validate_action_config(hass, config)


async def test_validate_action_config_stop_allows_unloaded_entry(hass, mock_config_entry):
    """Test action config validation works for unloaded entries."""
    mock_config_entry.add_to_hass(hass)

    client = _mock_client()
    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        await hass.config_entries.async_unload(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_STOP,
        }

        validated = await async_validate_action_config(hass, config)
        assert validated == config


@pytest.mark.parametrize(
    "invalid_config",
    [
        {CONF_TYPE: "idle"},
        {CONF_TYPE: ACTION_STOP, "foo": 1},
        {CONF_TYPE: ACTION_CHARGE, "power": -500},
    ],
    ids=["unknown_type", "extra_key", "negative_power"],
)
async def test_validate_action_config_applies_schema_for_loaded_entry(
    hass, mock_config_entry, invalid_config
) -> None:
    """Test action config validation applies the action schema for loaded entries."""
    mock_config_entry.add_to_hass(hass)

    client = _mock_client()
    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {CONF_DEVICE_ID: device.id, CONF_DOMAIN: DOMAIN} | invalid_config

        with pytest.raises(vol.Invalid):
            await async_validate_action_config(hass, config)


async def test_device_action_retry_exhausted(hass, mock_config_entry):
    """Test device action raises error after all retries exhausted."""
    mock_config_entry.add_to_hass(hass)

    # Mock client that always returns wrong mode/power (verification fails)
    client = _mock_client()
    client.send_request = AsyncMock(return_value=_verify_status(charge=None, mode="Auto"))

    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_CHARGE,
        }

        with pytest.raises(TimeoutError, match="not confirmed after"):
            await async_call_action_from_config(hass, config, {}, None)


async def test_device_action_verification_mode_not_manual(hass, mock_config_entry):
    """Test device action retries when verification shows non-Manual mode."""
    mock_config_entry.add_to_hass(hass)

    # Mock client - first verification shows AI mode, second shows Manual
    call_count = 0

    async def mock_send(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        # First ~3 calls show wrong mode (sends + verifications)
        if call_count <= 3:
            return _verify_status(charge=None, mode="AI")
        # Then succeed
        return _verify_status(charge=True)

    client = _mock_client()
    client.send_request = AsyncMock(side_effect=mock_send)

    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_CHARGE,
        }

        await async_call_action_from_config(hass, config, {}, None)
        # Should have made multiple calls due to retries
        assert call_count > 2


async def test_device_action_verification_battery_power_not_number(hass, mock_config_entry):
    """Test device action handles non-numeric battery_power in verification."""
    mock_config_entry.add_to_hass(hass)

    call_count = 0

    async def mock_send(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        # First few calls return non-numeric bat_power
        if call_count <= 2:
            return {"result": {"mode": "Manual", "bat_power": "unknown"}}
        return _verify_status(charge=True)

    client = _mock_client()
    client.send_request = AsyncMock(side_effect=mock_send)

    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_CHARGE,
        }

        await async_call_action_from_config(hass, config, {}, None)


async def test_device_action_stop_verification(hass, mock_config_entry):
    """Test stop action verification checks for low power."""
    mock_config_entry.add_to_hass(hass)

    # Mock client that returns idle power (stopped)
    client = _mock_client(mode_response=_verify_status(charge=None))

    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_STOP,
        }

        await async_call_action_from_config(hass, config, {}, None)
        client.pause_polling.assert_called()


async def test_device_action_discharge_verification(hass, mock_config_entry):
    """Test discharge action verification checks for positive power."""
    mock_config_entry.add_to_hass(hass)

    # Mock client that returns discharging power via the Venus E fallback
    client = _mock_client(mode_response=_verify_status(charge=False))

    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_DISCHARGE,
        }

        await async_call_action_from_config(hass, config, {}, None)
        client.pause_polling.assert_called()


async def test_async_get_action_capabilities_charge(hass, mock_config_entry):
    """Test getting action capabilities for charge action."""
    from custom_components.marstek.device_action import async_get_action_capabilities

    config = {CONF_TYPE: ACTION_CHARGE}
    capabilities = await async_get_action_capabilities(hass, config)

    assert "extra_fields" in capabilities
    # Charge has power parameter
    schema = capabilities["extra_fields"]
    assert schema is not None


async def test_async_get_action_capabilities_stop(hass, mock_config_entry):
    """Test getting action capabilities for stop action (no power param)."""
    from custom_components.marstek.device_action import async_get_action_capabilities

    config = {CONF_TYPE: ACTION_STOP}
    capabilities = await async_get_action_capabilities(hass, config)

    assert "extra_fields" in capabilities


async def test_get_host_from_device_fallback_ip_identifier(hass, mock_config_entry):
    """Test _get_host_from_device fallback when identifier looks like IP."""
    from custom_components.marstek.device_action import _get_host_from_device

    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        data={
            **mock_config_entry.data,
            CONF_HOST: "",
        },
    )

    device_registry = dr.async_get(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=mock_config_entry.entry_id,
        identifiers={(DOMAIN, "192.168.1.100")},
    )

    result = await _get_host_from_device(hass, device.id)
    assert result == ("192.168.1.100", DEFAULT_UDP_PORT)


async def test_device_action_verification_exception(hass, mock_config_entry):
    """Test device action handles exception during verification."""
    mock_config_entry.add_to_hass(hass)

    call_count = 0

    async def mock_send(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        # First call is send, second is verification that throws
        if call_count == 2:
            raise TimeoutError("Verification timeout")
        # Later calls succeed
        return _verify_status(charge=True)

    client = _mock_client()
    client.send_request = AsyncMock(side_effect=mock_send)

    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        device = async_lookup_device_by_identifier(device_registry, (DOMAIN, DEVICE_IDENTIFIER))
        assert device

        config = {
            CONF_DEVICE_ID: device.id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: ACTION_CHARGE,
        }

        await async_call_action_from_config(hass, config, {}, None)
        # Should have retried after verification exception
        assert call_count > 2


def _manual_cfg_from_action(client: MagicMock) -> dict[str, Any]:
    """Return the first ES.SetMode ``manual_cfg`` sent by a device action."""
    for call in client.send_request.call_args_list:
        raw = call.args[0]
        if not isinstance(raw, str) or "ES.SetMode" not in raw:
            continue
        config = json.loads(raw)["params"]["config"]
        if "manual_cfg" in config:
            return config["manual_cfg"]
    raise AssertionError("device action did not send a Manual ES.SetMode")


async def test_e_mini_device_action_charge_sends_unsigned_power_and_manual_set(
    hass, mock_config_entry
) -> None:
    """Venus E mini charge uses the same firmware profile as services."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        data={
            **mock_config_entry.data,
            "device_type": "VNSEM-0",
            "version": 301,
        },
    )
    client = _mock_client(mode_response=_verify_status(charge=True))
    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()
        device = async_lookup_device_by_identifier(dr.async_get(hass), (DOMAIN, DEVICE_IDENTIFIER))
        assert device
        client.send_request.reset_mock()

        await async_call_action_from_config(
            hass,
            {CONF_DEVICE_ID: device.id, CONF_DOMAIN: DOMAIN, CONF_TYPE: ACTION_CHARGE},
            {},
            None,
        )

        slot = _manual_cfg_from_action(client)
        assert slot["power"] == 1300
        assert slot["enable"] == 1
        assert slot["manual_set"] == 1


async def test_venus_e_device_action_keeps_signed_power(hass, mock_config_entry) -> None:
    """Venus E 3.0 device actions keep signed watts and omit ``manual_set``."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        data={
            **mock_config_entry.data,
            "device_type": "VenusE 3.0",
            "version": 150,
        },
    )
    client = _mock_client(mode_response=_verify_status(charge=True))
    with _patch_all(client=client):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()
        device = async_lookup_device_by_identifier(dr.async_get(hass), (DOMAIN, DEVICE_IDENTIFIER))
        assert device
        client.send_request.reset_mock()

        await async_call_action_from_config(
            hass,
            {CONF_DEVICE_ID: device.id, CONF_DOMAIN: DOMAIN, CONF_TYPE: ACTION_CHARGE},
            {},
            None,
        )

        slot = _manual_cfg_from_action(client)
        assert slot["power"] == -1300
        assert "manual_set" not in slot
