"""Live Rev 4.0 probe timing against a mock that drops unknown methods."""

from __future__ import annotations

import time
from unittest.mock import patch

import pytest
import pytest_socket
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from custom_components.marstek.helpers.rev40_capabilities import (
    PROBE_TIMEOUT_SECONDS,
    MethodVerdict,
)
from custom_components.marstek.pymarstek.const import CMD_SYS_GET_INFO
from tests.conftest import create_mock_scanner, finish_rev40_probe
from tests.test_mock_device.test_live_ha_passive_mode import (
    _config_entry_for_mock,
    _venus_e_150_config,
    running_udp_mock_device,
)


@pytest.mark.asyncio
@pytest.mark.enable_socket
async def test_silent_unknown_methods_do_not_hold_setup(hass: HomeAssistant) -> None:
    """Setup returns while a silent firmware is still timing out one probe."""
    pytest_socket.enable_socket()
    config = {**_venus_e_150_config(), "drop_unknown_methods": True}
    with (
        running_udp_mock_device(device_config=config) as mock,
        patch("custom_components.marstek.scanner.MarstekScanner._scanner", None),
        patch(
            "custom_components.marstek.scanner.MarstekScanner.async_get",
            return_value=create_mock_scanner(),
        ),
    ):
        entry = _config_entry_for_mock(mock.port)
        entry.add_to_hass(hass)
        started = time.monotonic()
        assert await hass.config_entries.async_setup(entry.entry_id)
        setup_elapsed = time.monotonic() - started
        await hass.async_block_till_done()

        assert entry.state == ConfigEntryState.LOADED
        task = entry.runtime_data.coordinator.rev40_task
        assert task is not None
        assert task.done() is False
        # Four sequential 10 s reads would hold setup far past one probe timeout.
        assert setup_elapsed < PROBE_TIMEOUT_SECONDS

        probe_started = time.monotonic()
        await finish_rev40_probe(entry)
        probe_elapsed = time.monotonic() - probe_started
        cache = entry.runtime_data.coordinator.rev40
        assert cache.verdict(CMD_SYS_GET_INFO) is MethodVerdict.UNKNOWN
        assert cache.needs_retry()
        assert cache.consecutive_timeouts == 1
        # One short timeout, not four. Quiet-interval pacing can add a couple of seconds.
        assert probe_elapsed < PROBE_TIMEOUT_SECONDS * 3
