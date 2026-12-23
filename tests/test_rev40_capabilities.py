"""Rev 4.0 capability probes, cache, diagnostics, and firmware-change reprobe."""

from __future__ import annotations

import asyncio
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


async def _finish_rev40(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Wait for the setup probe and any in-flight retry."""
    coordinator = entry.runtime_data.coordinator
    async with asyncio.timeout(10):
        while not coordinator.rev40.setup_settled:
            await asyncio.sleep(0)
    retry = coordinator._rev40_retry_task
    if retry is not None:
        await retry
    await hass.async_block_till_done()


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, client: Any) -> None:
    entry.add_to_hass(hass)
    with patch_marstek_integration(client=client):
        await hass.config_entries.async_setup(entry.entry_id)
        await _finish_rev40(hass, entry)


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
    assert (
        classify_probe_reply({"error": {"code": -32602, "message": "Invalid params"}})
        is MethodVerdict.UNKNOWN
    )
    assert classify_probe_reply(None) is MethodVerdict.MALFORMED
    assert classify_probe_reply({"result": "nope"}) is MethodVerdict.MALFORMED
    assert classify_probe_reply({"id": 1}) is MethodVerdict.MALFORMED


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        (SUPPORTED, MethodVerdict.SUPPORTED),
        (UNSUPPORTED, MethodVerdict.UNSUPPORTED),
        ({"error": {"code": 424, "message": "function not supported"}}, MethodVerdict.UNSUPPORTED),
        ({"error": {"code": 425, "message": "unknown method"}}, MethodVerdict.UNSUPPORTED),
        (TimeoutError("timeout"), MethodVerdict.UNKNOWN),
        ({"id": 1, "result": "bad"}, MethodVerdict.MALFORMED),
    ],
)
async def test_setup_probe_matrix(
    hass: HomeAssistant,
    reply: Any,
    expected: MethodVerdict,
) -> None:
    """Each read is probed once; a timeout stops the round and stays unknown."""
    entry = _entry()
    client = _client_with_probe(reply)
    await _setup(hass, entry, client)

    assert entry.state is ConfigEntryState.LOADED
    cache = entry.runtime_data.coordinator.rev40
    if expected is MethodVerdict.UNKNOWN:
        assert _probe_methods(client) == [CMD_SYS_GET_INFO]
        assert cache.verdict(CMD_SYS_GET_INFO) is MethodVerdict.UNKNOWN
        assert cache.needs_retry()
        return
    for method in READS:
        assert cache.verdict(method) is expected
    expected_methods = list(READS)
    if expected is MethodVerdict.SUPPORTED:
        # Setup sync re-reads Time.Get after the one Time.Set.
        expected_methods.append(CMD_TIME_GET)
    assert _probe_methods(client) == expected_methods
    assert client.pause_polling.await_count >= 1


async def test_verdicts_are_cached_and_not_reprobed_on_the_next_poll(
    hass: HomeAssistant,
) -> None:
    """A final unsupported verdict is not asked again on the next refresh."""
    entry = _entry()
    client = _client_with_probe(UNSUPPORTED)
    await _setup(hass, entry, client)
    probes_after_setup = _probe_methods(client)

    await entry.runtime_data.coordinator.async_refresh()
    await _finish_rev40(hass, entry)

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
        await _finish_rev40(hass, entry)
        cache = entry.runtime_data.coordinator.rev40
        assert cache.needs_retry()

        replies["fail"] = False
        cache.next_retry_at = 0.0
        for _ in READS:
            cache.next_retry_at = 0.0
            await entry.runtime_data.coordinator.async_refresh()
            await _finish_rev40(hass, entry)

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
        "button",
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
        await _finish_rev40(hass, entry)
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
        await _finish_rev40(hass, entry)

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
    assert _probe_methods(client) == [CMD_SYS_GET_INFO]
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


async def test_setup_does_not_wait_for_a_silent_probe(hass: HomeAssistant) -> None:
    """Config-entry setup finishes before a silent Rev 4.0 probe times out."""
    entry = _entry()
    finished = asyncio.Event()

    async def send_request(message: str, *args: Any, **kwargs: Any) -> Any:
        method = json.loads(message).get("method")
        if method in READS:
            await asyncio.sleep(0.2)
            finished.set()
            raise TimeoutError("timeout")
        return {"result": {"set_result": True}}

    client = create_mock_client(
        status={"battery_soc": 55, "device_mode": "auto", "battery_power": -250}
    )
    client.send_request = AsyncMock(side_effect=send_request)
    entry.add_to_hass(hass)
    with patch_marstek_integration(client=client):
        await hass.config_entries.async_setup(entry.entry_id)
        assert entry.state is ConfigEntryState.LOADED
        assert finished.is_set() is False
        await _finish_rev40(hass, entry)
    assert finished.is_set()
    assert _probe_methods(client) == [CMD_SYS_GET_INFO]
    probe_call = next(
        call
        for call in client.send_request.call_args_list
        if json.loads(call.args[0]).get("method") == CMD_SYS_GET_INFO
    )
    assert probe_call.kwargs.get("timeout") == 2.5


async def test_retry_waits_for_backoff_and_sends_one_method(hass: HomeAssistant) -> None:
    """A later poll does not retry until the backoff expires, and then sends one read."""
    entry = _entry()
    client = _client_with_probe(TimeoutError("timeout"))
    await _setup(hass, entry, client)
    assert _probe_methods(client) == [CMD_SYS_GET_INFO]

    await entry.runtime_data.coordinator.async_refresh()
    await _finish_rev40(hass, entry)
    assert _probe_methods(client) == [CMD_SYS_GET_INFO]

    entry.runtime_data.coordinator.rev40.next_retry_at = 0.0
    await entry.runtime_data.coordinator.async_refresh()
    await _finish_rev40(hass, entry)
    assert _probe_methods(client) == [CMD_SYS_GET_INFO, CMD_SYS_GET_INFO]


async def test_three_timeouts_become_no_reply(hass: HomeAssistant) -> None:
    """Three consecutive timeouts store a final no-reply verdict."""
    entry = _entry()
    client = _client_with_probe(TimeoutError("timeout"))
    await _setup(hass, entry, client)
    cache = entry.runtime_data.coordinator.rev40
    for _ in range(2):
        cache.next_retry_at = 0.0
        await entry.runtime_data.coordinator.async_refresh()
        await _finish_rev40(hass, entry)
        cache = entry.runtime_data.coordinator.rev40
    assert cache.needs_retry() is False
    for method in READS:
        assert cache.verdict(method) is MethodVerdict.NO_REPLY


async def test_repeated_invalid_params_back_off_then_no_reply(hass: HomeAssistant) -> None:
    """A -32602 reply backs off like a timeout and becomes no-reply after three tries."""
    invalid = {"id": 1, "error": {"code": -32602, "message": "Invalid params"}}
    entry = _entry()
    client = _client_with_probe(invalid)
    await _setup(hass, entry, client)
    cache = entry.runtime_data.coordinator.rev40
    assert _probe_methods(client) == [CMD_SYS_GET_INFO]
    assert cache.verdict(CMD_SYS_GET_INFO) is MethodVerdict.UNKNOWN
    assert cache.needs_retry()
    assert cache.next_retry_at > 0.0

    await entry.runtime_data.coordinator.async_refresh()
    await _finish_rev40(hass, entry)
    assert _probe_methods(client) == [CMD_SYS_GET_INFO]

    for _ in range(2):
        cache.next_retry_at = 0.0
        await entry.runtime_data.coordinator.async_refresh()
        await _finish_rev40(hass, entry)
        cache = entry.runtime_data.coordinator.rev40
    assert cache.needs_retry() is False
    for method in READS:
        assert cache.verdict(method) is MethodVerdict.NO_REPLY
    assert _probe_methods(client) == [CMD_SYS_GET_INFO, CMD_SYS_GET_INFO, CMD_SYS_GET_INFO]


async def test_setup_timeout_then_retry_does_not_reload(hass: HomeAssistant) -> None:
    """Unknown becoming supported after a retry does not reload the entry."""
    entry = _entry()
    replies = {"fail": True}

    def reply(_method: str) -> Any:
        if replies["fail"]:
            raise TimeoutError("timeout")
        return SUPPORTED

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
        await _finish_rev40(hass, entry)
        replies["fail"] = False
        cache = entry.runtime_data.coordinator.rev40
        for _ in READS:
            cache.next_retry_at = 0.0
            await entry.runtime_data.coordinator.async_refresh()
            await _finish_rev40(hass, entry)
            cache = entry.runtime_data.coordinator.rev40
        assert reload_ids == []
        assert entry.state is ConfigEntryState.LOADED
        assert cache.verdict(CMD_SYS_GET_INFO) is MethodVerdict.SUPPORTED


async def test_capability_reload_restores_verdicts_without_probing_again(
    hass: HomeAssistant,
) -> None:
    """A capability reload reuses the verdicts stored for this firmware."""
    entry = _entry(version=150)
    supported = {"value": False}

    def reply(_method: str) -> dict[str, Any]:
        return SUPPORTED if supported["value"] else UNSUPPORTED

    client = _client_with_probe(reply)
    entry.add_to_hass(hass)
    with patch_marstek_integration(client=client):
        await hass.config_entries.async_setup(entry.entry_id)
        await _finish_rev40(hass, entry)
        supported["value"] = True
        apply_entry_metadata_update(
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
        await _finish_rev40(hass, entry)
        probes_after_reload = _probe_methods(client)
        cache = entry.runtime_data.coordinator.rev40
        assert cache.verdict(CMD_SYS_GET_INFO) is MethodVerdict.SUPPORTED
        # The firmware change probes Sys.GetInfo once. The reload restores
        # that verdict and reads Sys.GetInfo again, because the store keeps
        # the verdict and not the reply.
        assert probes_after_reload.count(CMD_SYS_GET_INFO) == 3


async def test_firmware_change_timeout_does_not_reload(hass: HomeAssistant) -> None:
    """A firmware bump that times out leaves the old final verdicts and does not reload."""
    entry = _entry(version=150)
    replies = {"fail": False}

    def reply(_method: str) -> Any:
        if replies["fail"]:
            raise TimeoutError("timeout")
        return UNSUPPORTED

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
        await _finish_rev40(hass, entry)
        replies["fail"] = True
        apply_entry_metadata_update(
            hass,
            entry,
            {
                "ip": "1.2.3.4",
                "ble_mac": BLE_MAC,
                "device_type": "VenusE 3.0",
                "version": 151,
                "wifi_name": "AirPort-38",
                "wifi_mac": "11:22:33:44:55:66",
            },
        )
        await _finish_rev40(hass, entry)
        assert reload_ids == []
        assert entry.state is ConfigEntryState.LOADED
        cache = entry.runtime_data.coordinator.rev40
        assert cache.firmware_version == 151
        assert cache.verdict(CMD_SYS_GET_INFO) is MethodVerdict.UNKNOWN
        assert cache.needs_retry()
