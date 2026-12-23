"""Rev 4.0 capability probes, cache, diagnostics, and firmware-change reprobe."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import format_mac
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.marstek.const import DOMAIN, PLATFORMS
from custom_components.marstek.diagnostics import async_get_config_entry_diagnostics
from custom_components.marstek.helpers.entry_metadata import apply_entry_metadata_update
from custom_components.marstek.helpers.rev40_capabilities import (
    MethodVerdict,
    classify_probe_reply,
)
from custom_components.marstek.pymarstek.const import (
    CMD_ENERGY_GET_DATA,
    CMD_ERR_GET,
    CMD_SYS_GET_INFO,
    CMD_TIME_GET,
)
from tests.conftest import create_mock_client, patch_marstek_integration

BLE_MAC = "AA:BB:CC:DD:EE:FF"
READS = (CMD_SYS_GET_INFO, CMD_ENERGY_GET_DATA, CMD_ERR_GET, CMD_TIME_GET)
UNSUPPORTED = {"id": 1, "error": {"code": -32601, "message": "Method not found"}}
SUPPORTED = {
    "id": 1,
    "result": {
        "id": 0,
        "dod": 60,
        "set_ver": 2,
        "max_charge_power": 800,
        "day_charge": 12,
        "EMS_ERR": "0x800",
        "year": 2026,
        "month": 11,
        "day": 13,
        "hour": 17,
        "minute": 10,
        "second": 17,
    },
}


def _entry(*, version: Any = 150, device_type: str = "VenusE 3.0") -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=format_mac(BLE_MAC),
        data={
            "host": "1.2.3.4",
            "ble_mac": BLE_MAC,
            "mac": BLE_MAC,
            "device_type": device_type,
            "version": version,
            "wifi_name": "AirPort-38",
            "wifi_mac": "11:22:33:44:55:66",
        },
        title="Marstek Venus E",
    )


def _client_with_probe(reply: Any) -> Any:
    client = create_mock_client(
        status={"battery_soc": 55, "device_mode": "auto", "battery_power": -250}
    )

    async def send_request(message: str, *args: Any, **kwargs: Any) -> Any:
        method = json.loads(message).get("method")
        if method in READS:
            if isinstance(reply, Exception):
                raise reply
            if callable(reply):
                return reply(method)
            return reply
        return {"result": {"set_result": True}}

    client.send_request = AsyncMock(side_effect=send_request)
    return client


def _probe_methods(client: Any) -> list[str]:
    methods: list[str] = []
    for call in client.send_request.call_args_list:
        method = json.loads(call.args[0]).get("method")
        if method in READS:
            methods.append(method)
    return methods


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, client: Any) -> None:
    entry.add_to_hass(hass)
    with patch_marstek_integration(client=client):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


def test_classify_probe_reply_matrix() -> None:
    """-32601, 424 and 425 are unsupported; other errors stay unknown."""
    assert classify_probe_reply(SUPPORTED) is MethodVerdict.SUPPORTED
    assert classify_probe_reply(UNSUPPORTED) is MethodVerdict.UNSUPPORTED
    assert (
        classify_probe_reply({"error": {"code": 424, "message": "not supported"}})
        is MethodVerdict.UNSUPPORTED
    )
    assert (
        classify_probe_reply({"error": {"code": 425, "message": "unknown method"}})
        is MethodVerdict.UNSUPPORTED
    )
    assert (
        classify_probe_reply({"error": {"code": -32601, "data": 424}}) is MethodVerdict.UNSUPPORTED
    )
    assert classify_probe_reply({"error": {"code": -1, "data": 425}}) is MethodVerdict.UNSUPPORTED
    assert (
        classify_probe_reply({"error": {"code": -32700, "message": "Parse error"}})
        is MethodVerdict.UNKNOWN
    )
    assert classify_probe_reply(None) is MethodVerdict.UNKNOWN


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        (SUPPORTED, MethodVerdict.SUPPORTED),
        (UNSUPPORTED, MethodVerdict.UNSUPPORTED),
        ({"error": {"code": 424, "message": "function not supported"}}, MethodVerdict.UNSUPPORTED),
        ({"error": {"code": 425, "message": "unknown method"}}, MethodVerdict.UNSUPPORTED),
        (TimeoutError("timeout"), MethodVerdict.UNKNOWN),
    ],
)
async def test_setup_probe_matrix(
    hass: HomeAssistant,
    reply: Any,
    expected: MethodVerdict,
) -> None:
    """Each read is probed once; timeouts stay unknown."""
    entry = _entry()
    client = _client_with_probe(reply)
    await _setup(hass, entry, client)

    assert entry.state is ConfigEntryState.LOADED
    cache = entry.runtime_data.coordinator.rev40
    for method in READS:
        assert cache.verdict(method) is expected
    assert _probe_methods(client) == list(READS)


async def test_verdicts_are_cached_and_not_reprobed_on_the_next_poll(
    hass: HomeAssistant,
) -> None:
    """A final unsupported verdict is not asked again on the next refresh."""
    entry = _entry()
    client = _client_with_probe(UNSUPPORTED)
    await _setup(hass, entry, client)
    probes_after_setup = _probe_methods(client)

    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    assert probes_after_setup == list(READS)
    assert _probe_methods(client) == list(READS)


async def test_timeout_is_retried_on_a_later_poll(hass: HomeAssistant) -> None:
    """A timeout stays unknown and is retried after the entry is loaded."""
    entry = _entry()
    replies = {"fail": True}

    def reply(_method: str) -> Any:
        if replies["fail"]:
            raise TimeoutError("timeout")
        return SUPPORTED

    client = _client_with_probe(reply)
    entry.add_to_hass(hass)
    with patch_marstek_integration(client=client):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        cache = entry.runtime_data.coordinator.rev40
        assert cache.needs_retry()

        replies["fail"] = False
        await entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()

        cache = entry.runtime_data.coordinator.rev40
        assert cache.needs_retry() is False
        for method in READS:
            assert cache.verdict(method) is MethodVerdict.SUPPORTED


async def test_reset_prone_firmware_is_not_probed(hass: HomeAssistant) -> None:
    """Firmware the integration treats as reset-prone never receives a probe."""
    entry = _entry(version=149)
    client = _client_with_probe(SUPPORTED)
    await _setup(hass, entry, client)

    cache = entry.runtime_data.coordinator.rev40
    assert cache.skip_reason == "reset_prone"
    assert _probe_methods(client) == []
    for method in READS:
        assert cache.verdict(method) is MethodVerdict.SKIPPED


async def test_old_firmware_setup_adds_no_rev40_entities(hass: HomeAssistant) -> None:
    """Legacy firmware still loads, with no new user-facing entities."""
    entry = _entry(version=150)
    client = _client_with_probe(UNSUPPORTED)
    before = set(hass.states.async_entity_ids())
    await _setup(hass, entry, client)

    assert entry.state is ConfigEntryState.LOADED
    cache = entry.runtime_data.coordinator.rev40
    assert cache.verdict(CMD_SYS_GET_INFO) is MethodVerdict.UNSUPPORTED
    new_ids = set(hass.states.async_entity_ids()) - before
    assert new_ids
    for entity_id in new_ids:
        assert "sys_get_info" not in entity_id
        assert "energy_get_data" not in entity_id
        assert "err_get" not in entity_id
        assert "time_get" not in entity_id
    assert {platform.value for platform in PLATFORMS} == {
        "sensor",
        "binary_sensor",
        "select",
        "number",
        "switch",
    }


async def test_diagnostics_include_rev40_verdicts(hass: HomeAssistant) -> None:
    """Diagnostics expose the cached read verdicts and write gates."""
    entry = _entry()
    client = _client_with_probe(UNSUPPORTED)
    await _setup(hass, entry, client)

    result = await async_get_config_entry_diagnostics(hass, entry)
    section = result["rev40_capabilities"]
    assert section["probed"] is True
    assert section["skip_reason"] is None
    assert section["methods"] == dict.fromkeys(READS, "unsupported")
    assert section["writes"]["Time.Set"] is False
    assert section["writes"]["Sys.Reboot"] is False


async def test_firmware_change_reprobes_and_reloads_when_verdicts_change(
    hass: HomeAssistant,
) -> None:
    """A cosmetic ver bump re-probes; a new supported set reloads the entry."""
    entry = _entry(version=150)
    supported = {"value": False}

    def reply(_method: str) -> dict[str, Any]:
        return SUPPORTED if supported["value"] else UNSUPPORTED

    client = _client_with_probe(reply)
    entry.add_to_hass(hass)
    reload_ids: list[str] = []
    original_reload = hass.config_entries.async_reload

    async def _reload(entry_id: str) -> bool:
        reload_ids.append(entry_id)
        return await original_reload(entry_id)

    with (
        patch_marstek_integration(client=client),
        patch.object(hass.config_entries, "async_reload", side_effect=_reload),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert (
            entry.runtime_data.coordinator.rev40.verdict(CMD_SYS_GET_INFO)
            is MethodVerdict.UNSUPPORTED
        )

        supported["value"] = True
        changed = apply_entry_metadata_update(
            hass,
            entry,
            {
                "ip": "1.2.3.4",
                "ble_mac": BLE_MAC,
                "device_type": "VenusE 3.0",
                "version": 152,
                "wifi_name": "AirPort-38",
                "wifi_mac": "11:22:33:44:55:66",
            },
        )
        await hass.async_block_till_done()

        assert changed is True
        assert reload_ids == [entry.entry_id]
        assert entry.state is ConfigEntryState.LOADED
        cache = entry.runtime_data.coordinator.rev40
        assert cache.firmware_version == 152
        assert cache.verdict(CMD_SYS_GET_INFO) is MethodVerdict.SUPPORTED


async def test_oserror_probe_stays_unknown(hass: HomeAssistant) -> None:
    """A transport error is not a final unsupported verdict."""
    entry = _entry()
    client = _client_with_probe(OSError("network down"))
    await _setup(hass, entry, client)
    cache = entry.runtime_data.coordinator.rev40
    assert cache.needs_retry()
    assert cache.verdict(CMD_SYS_GET_INFO) is MethodVerdict.UNKNOWN
    profile = entry.runtime_data.coordinator.profile
    assert cache.write_allowed("Not.A.Method", profile) is False


async def test_mini_write_gate_stays_closed_even_when_reads_answer(
    hass: HomeAssistant,
) -> None:
    """Venus E mini chapter 4 keeps Rev 4.0 writes off."""
    entry = _entry(version=301, device_type="Venus E mini")
    client = _client_with_probe(SUPPORTED)
    await _setup(hass, entry, client)

    cache = entry.runtime_data.coordinator.rev40
    profile = entry.runtime_data.coordinator.profile
    assert cache.verdict(CMD_SYS_GET_INFO) is MethodVerdict.SUPPORTED
    assert cache.write_allowed("Sys.Reboot", profile) is False
    assert cache.write_allowed("Time.Set", profile) is False
