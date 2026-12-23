"""Tests for Marstek diagnostics."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.marstek import MarstekConfigEntry
from custom_components.marstek.diagnostics import async_get_config_entry_diagnostics


@pytest.fixture
def mock_config_entry() -> MagicMock:
    """Create a mock config entry."""
    entry = MagicMock(spec=MarstekConfigEntry)
    entry.entry_id = "test-entry"
    entry.title = "Test Marstek Device"
    entry.data = {
        "host": "192.168.1.100",
        "mac": "AA:BB:CC:DD:EE:FF",
        "ble_mac": "11:22:33:44:55:66",
        "wifi_mac": "77:88:99:AA:BB:CC",
        "wifi_name": "TestNetwork",
        "device_type": "Venus",
        "version": 1,
    }
    entry.options = {"poll_interval_fast": 30}
    return entry


@pytest.fixture
def mock_coordinator() -> MagicMock:
    """Create a mock coordinator."""
    coordinator = MagicMock()
    coordinator.data = {
        "battery_level": 75,
        "grid_power": 500,
        "device_mode": "Auto",
        "ip": "192.168.1.100",
        "bleMac": "11:22:33:44:55:66",
        "SSID": "TestNetwork",
    }
    coordinator.last_update_success = True
    coordinator.last_exception = None
    coordinator.last_update_success_time = datetime(2026, 1, 27, 10, 30, 0, tzinfo=UTC)
    coordinator.last_update_attempt_time = datetime(2026, 1, 27, 10, 30, 0, tzinfo=UTC)
    coordinator.consecutive_failures = 0
    coordinator.rev40 = None
    return coordinator


@pytest.fixture
def mock_runtime_data(mock_coordinator: MagicMock) -> MagicMock:
    """Create mock runtime data."""
    runtime_data = MagicMock()
    runtime_data.coordinator = mock_coordinator
    runtime_data.device_info = {
        "ip": "192.168.1.100",
        "mac": "AA:BB:CC:DD:EE:FF",
        "ble_mac": "11:22:33:44:55:66",
        "wifi_mac": "77:88:99:AA:BB:CC",
        "wifi_name": "TestNetwork",
        "device_type": "Venus",
        "version": 1,
    }
    return runtime_data


async def test_async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
) -> None:
    """Test diagnostics returns correct structure."""
    mock_config_entry.runtime_data = mock_runtime_data

    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    # Verify structure
    assert "entry" in result
    assert "device_info" in result
    assert "polling_config" in result
    assert "coordinator" in result
    assert "coordinator_data" in result
    assert "scanner" in result
    assert "rev40_capabilities" in result
    assert "last_exception" in result
    assert result["scanner"] == {"initialized": False}

    # Verify entry data
    assert result["entry"]["title"] == "Test Marstek Device"
    assert result["coordinator"]["last_update_success"] is True
    assert result["last_exception"] is None
    assert result["firmware_profile"] == {
        "family": "Unknown",
        "firmware_version": 1,
        "firmware_known": True,
        "supports_pv": False,
        "supports_sys_dod": False,
        "supports_sys_ble_advertising": False,
        "supports_sys_led": False,
        "supports_ups": False,
        "supports_em_status": False,
        "max_manual_schedule_slot": 9,
        "requires_manual_set": False,
        "control_generation": 1,
        "openapi_reset_prone": False,
        "parallel_requests_safe": True,
        "openapi_wifi_retransmit_safe": False,
        "shared_meter_udp_channel": False,
    }

    # Verify polling_config has expected keys with defaults
    assert "poll_interval_fast" in result["polling_config"]
    assert "poll_interval_medium" in result["polling_config"]
    assert "poll_interval_slow" in result["polling_config"]
    assert "parallel_api_requests" in result["polling_config"]
    assert "request_strategy" in result["polling_config"]
    assert "request_delay" in result["polling_config"]
    assert "request_delay_effective" in result["polling_config"]
    assert "udp_rate_limit_bypassed" in result["polling_config"]
    assert "request_timeout" in result["polling_config"]

    assert result["polling_config"]["request_strategy"] == "sequential"
    assert result["polling_config"]["request_delay"] == 5.0
    assert result["polling_config"]["request_delay_effective"] == 5.0
    assert result["polling_config"]["udp_rate_limit_bypassed"] is False


async def test_diagnostics_reports_capable_firmware_profile(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
) -> None:
    """Diagnostics explain the resolved family and each capability flag."""
    mock_config_entry.data = {
        **mock_config_entry.data,
        "device_type": "VenusA 3.0",
        "version": "150",
    }
    mock_config_entry.runtime_data = mock_runtime_data

    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    assert result["firmware_profile"] == {
        "family": "Venus A",
        "firmware_version": 150,
        "firmware_known": True,
        "supports_pv": True,
        "supports_sys_dod": True,
        "supports_sys_ble_advertising": True,
        "supports_sys_led": True,
        "supports_ups": True,
        "supports_em_status": True,
        "max_manual_schedule_slot": 9,
        "requires_manual_set": False,
        "control_generation": 150,
        "openapi_reset_prone": False,
        "parallel_requests_safe": True,
        "openapi_wifi_retransmit_safe": True,
        "shared_meter_udp_channel": False,
    }


async def test_diagnostics_reports_unknown_e_mini_firmware(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
) -> None:
    """Malformed E mini firmware remains visible as conservative unknown."""
    mock_config_entry.data = {
        **mock_config_entry.data,
        "device_type": "Venus E mini",
        "version": "not-a-version",
    }
    mock_config_entry.runtime_data = mock_runtime_data

    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    profile = result["firmware_profile"]
    assert profile["family"] == "Venus E mini"
    assert profile["firmware_version"] is None
    assert profile["firmware_known"] is False
    assert profile["supports_sys_dod"] is False
    assert profile["supports_ups"] is False
    assert profile["max_manual_schedule_slot"] == 5
    assert profile["requires_manual_set"] is True
    assert profile["control_generation"] is None
    assert profile["openapi_reset_prone"] is True
    assert profile["parallel_requests_safe"] is False
    assert profile["openapi_wifi_retransmit_safe"] is False


async def test_diagnostics_parallel_mode_effective_delay(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
) -> None:
    """Test diagnostics exposes effective delay and strategy for parallel mode."""
    mock_config_entry.runtime_data = mock_runtime_data
    mock_config_entry.options = {
        "parallel_api_requests": True,
        "request_delay": 7.5,
    }

    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    assert result["polling_config"]["parallel_api_requests"] is True
    assert result["polling_config"]["request_strategy"] == "parallel"
    assert result["polling_config"]["request_delay"] == 7.5
    assert result["polling_config"]["request_delay_effective"] == 0.0
    assert result["polling_config"]["udp_rate_limit_bypassed"] is True

    # Verify coordinator section has timestamps
    assert "last_update_success_time" in result["coordinator"]
    assert "time_since_last_success" in result["coordinator"]
    assert "last_update_attempt_time" in result["coordinator"]
    assert "time_since_last_attempt" in result["coordinator"]
    assert "consecutive_failures" in result["coordinator"]
    assert "diagnostics_generated_at" in result["coordinator"]
    assert result["coordinator"]["consecutive_failures"] == 0


async def test_diagnostics_parallel_ignored_on_reset_prone_firmware(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
) -> None:
    """Firmware below Control 150 keeps sequential polling even if parallel is on."""
    mock_config_entry.data = {
        **mock_config_entry.data,
        "device_type": "VenusE 3.0",
        "version": 147,
    }
    mock_config_entry.runtime_data = mock_runtime_data
    mock_config_entry.options = {
        "parallel_api_requests": True,
        "request_delay": 7.5,
    }

    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    assert result["firmware_profile"]["openapi_reset_prone"] is True
    assert result["polling_config"]["parallel_api_requests"] is False
    assert result["polling_config"]["request_strategy"] == "sequential"
    assert result["polling_config"]["request_delay_effective"] == 7.5
    assert result["polling_config"]["udp_rate_limit_bypassed"] is False


async def test_diagnostics_redacts_sensitive_data(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
) -> None:
    """Test that sensitive data is redacted."""
    mock_config_entry.runtime_data = mock_runtime_data

    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    # Check that sensitive fields are redacted in entry data
    entry_data = result["entry"]["data"]
    assert entry_data.get("host") == "**REDACTED**"
    assert entry_data.get("mac") == "**REDACTED**"
    assert entry_data.get("ble_mac") == "**REDACTED**"
    assert entry_data.get("wifi_mac") == "**REDACTED**"
    assert entry_data.get("wifi_name") == "**REDACTED**"

    # Check that sensitive fields are redacted in device_info
    device_info = result["device_info"]
    assert device_info.get("ip") == "**REDACTED**"
    assert device_info.get("mac") == "**REDACTED**"
    assert device_info.get("ble_mac") == "**REDACTED**"

    # Check that sensitive fields are redacted in coordinator_data
    coordinator_data = result["coordinator_data"]
    assert coordinator_data.get("ip") == "**REDACTED**"
    assert coordinator_data.get("bleMac") == "**REDACTED**"
    assert coordinator_data.get("SSID") == "**REDACTED**"


async def test_diagnostics_redacts_wifi_network_details(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
) -> None:
    """Wi-Fi status fields and the polled address never reach a bug report."""
    network = {
        "wifi_ssid": "HomeNetwork",
        "wifi_sta_ip": "192.168.1.50",
        "wifi_sta_gate": "192.168.1.1",
        "wifi_sta_mask": "255.255.255.0",
        "wifi_sta_dns": "192.168.1.1",
        "device_ip": "192.168.1.50",
    }
    mock_runtime_data.coordinator.data = {**network, "wifi_rssi": -60}
    mock_config_entry.data = {**mock_config_entry.data, "network_mac": "aabbccddeeff"}
    mock_config_entry.runtime_data = mock_runtime_data

    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    coordinator_data = result["coordinator_data"]
    for key in network:
        assert coordinator_data[key] == "**REDACTED**", key
    assert coordinator_data["wifi_rssi"] == -60
    assert result["entry"]["data"]["network_mac"] == "**REDACTED**"


async def test_diagnostics_with_exception(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
) -> None:
    """Test diagnostics when coordinator has an exception."""
    # Create an exception with a cause (chained exception)
    original_error = OSError("Network unreachable")
    update_failed = Exception("Polling failed for 192.168.1.100")
    update_failed.__cause__ = original_error

    mock_runtime_data.coordinator.last_update_success = False
    mock_runtime_data.coordinator.last_exception = update_failed
    mock_runtime_data.coordinator.consecutive_failures = 5
    mock_config_entry.runtime_data = mock_runtime_data

    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    assert result["coordinator"]["last_update_success"] is False
    assert result["coordinator"]["consecutive_failures"] == 5

    # Verify exception structure
    exc_info = result["last_exception"]
    assert exc_info is not None
    assert exc_info["type"] == "Exception"
    assert "Polling failed" in exc_info["message"]
    assert "traceback" in exc_info
    assert isinstance(exc_info["traceback"], list)

    # Verify cause is included
    assert "cause" in exc_info
    assert exc_info["cause"]["type"] == "OSError"
    assert "Network unreachable" in exc_info["cause"]["message"]


async def test_diagnostics_with_simple_exception(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
) -> None:
    """Test diagnostics when coordinator has a simple exception without cause."""
    mock_runtime_data.coordinator.last_update_success = False
    mock_runtime_data.coordinator.last_exception = TimeoutError("Connection timeout")
    mock_config_entry.runtime_data = mock_runtime_data

    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    assert result["coordinator"]["last_update_success"] is False

    exc_info = result["last_exception"]
    assert exc_info is not None
    assert exc_info["type"] == "TimeoutError"
    assert "Connection timeout" in exc_info["message"]
    assert "traceback" in exc_info
    # No cause for simple exception
    assert "cause" not in exc_info


async def test_diagnostics_redacts_exception_message(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
) -> None:
    """Test diagnostics redact IP/MAC from exception messages and tracebacks."""
    error = Exception("Polling failed for 192.168.1.100 (AA:BB:CC:DD:EE:FF)")
    error.__cause__ = OSError("Device 192.168.1.100 MAC aa:bb:cc:dd:ee:ff")

    mock_runtime_data.coordinator.last_exception = error
    mock_config_entry.runtime_data = mock_runtime_data

    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    exc_info = result["last_exception"]
    assert exc_info is not None

    message = exc_info["message"]
    assert "192.168.1.100" not in message
    assert "AA:BB:CC:DD:EE:FF" not in message
    assert "**REDACTED**" in message

    cause_message = exc_info["cause"]["message"]
    assert "192.168.1.100" not in cause_message
    assert "aa:bb:cc:dd:ee:ff" not in cause_message
    assert "**REDACTED**" in cause_message

    traceback_text = "\n".join(exc_info["traceback"])
    assert "192.168.1.100" not in traceback_text
    assert "AA:BB:CC:DD:EE:FF" not in traceback_text


async def test_diagnostics_redacts_ipv6_and_mdns(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
) -> None:
    """Diagnostics also redact IPv6 and .local hostnames from exceptions."""
    error = Exception("Polling failed for fe80::1 at battery.local")
    mock_runtime_data.coordinator.last_exception = error
    mock_config_entry.runtime_data = mock_runtime_data

    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    message = result["last_exception"]["message"]
    assert "fe80::1" not in message
    assert "battery.local" not in message
    assert "**REDACTED**" in message


async def test_diagnostics_with_empty_coordinator_data(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
) -> None:
    """Test diagnostics when coordinator has no data."""
    mock_runtime_data.coordinator.data = None
    mock_config_entry.runtime_data = mock_runtime_data

    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    assert result["coordinator_data"] == {}


async def test_diagnostics_includes_command_stats(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
) -> None:
    """Test diagnostics include command stats when UDP client exposes them."""
    mock_runtime_data.coordinator.device_ip = "192.168.1.100"
    mock_config_entry.runtime_data = mock_runtime_data

    udp_client = MagicMock()
    udp_client.get_command_stats_for_ip.return_value = {
        "ES.GetStatus": {
            "total_attempts": 2,
            "total_success": 1,
            "total_timeouts": 1,
            "total_failures": 0,
            "last_success": False,
            "last_latency": None,
            "last_timeout": True,
            "last_error": "Request timeout to 192.168.1.100:30000",
            "last_updated": 1738170001.0,
        }
    }

    mock_runtime_data.coordinator.udp_client = udp_client

    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    assert "command_stats" in result
    stats = result["command_stats"]["ES.GetStatus"]

    assert stats["total_attempts"] == 2
    assert stats["success_rate"] == 0.5
    assert stats["timeout_rate"] == 0.5
    assert stats["last_error"] == "Request timeout to **REDACTED**:30000"


async def test_diagnostics_without_last_update_time(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
) -> None:
    """Test diagnostics when coordinator has no last_update_success_time."""
    # Simulate coordinator without the attributes (e.g., older coordinator version)
    del mock_runtime_data.coordinator.last_update_success_time
    del mock_runtime_data.coordinator.last_update_attempt_time
    del mock_runtime_data.coordinator.consecutive_failures
    mock_config_entry.runtime_data = mock_runtime_data

    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    assert result["coordinator"]["last_update_success_time"] is None
    assert result["coordinator"]["time_since_last_success"] is None
    assert result["coordinator"]["last_update_attempt_time"] is None
    assert result["coordinator"]["time_since_last_attempt"] is None
    assert result["coordinator"]["consecutive_failures"] == 0


async def test_diagnostics_include_scanner_last_scan(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
) -> None:
    """Diagnostics expose the scanner's last scan, limited to this entry."""
    from custom_components.marstek.scanner import MarstekScanner

    mock_config_entry.runtime_data = mock_runtime_data
    scanner = MarstekScanner(hass)
    MarstekScanner._scanner = scanner
    scanner._record_scan_result(
        [],
        None,
        [
            {"entry_id": "test-entry", "status": "updated", "version": 150},
            {"entry_id": "other-entry", "status": "no_reply"},
        ],
    )

    try:
        result = await async_get_config_entry_diagnostics(hass, mock_config_entry)
    finally:
        MarstekScanner._scanner = None

    assert result["scanner"]["initialized"] is True
    assert result["scanner"]["broadcast_device_count"] == 0
    assert result["scanner"]["unicast_refreshes"] == [
        {"entry_id": "test-entry", "status": "updated", "version": 150}
    ]


async def test_diagnostics_snapshot(
    hass: HomeAssistant,
    mock_config_entry: MagicMock,
    mock_runtime_data: MagicMock,
    snapshot,
) -> None:
    """Test diagnostics output snapshot for regression coverage."""
    fixed_now = datetime(2026, 1, 27, 10, 30, 10, tzinfo=UTC)
    last_time = fixed_now - timedelta(seconds=10)

    mock_runtime_data.coordinator.device_ip = "192.168.1.100"
    mock_runtime_data.coordinator.last_update_success_time = last_time
    mock_runtime_data.coordinator.last_update_attempt_time = last_time
    mock_runtime_data.coordinator.consecutive_failures = 0
    mock_config_entry.runtime_data = mock_runtime_data

    udp_client = MagicMock()
    udp_client.get_command_stats_for_ip.return_value = {
        "ES.GetStatus": {
            "total_attempts": 2,
            "total_success": 1,
            "total_timeouts": 1,
            "total_failures": 0,
            "last_success": False,
            "last_latency": None,
            "last_timeout": True,
            "last_error": "timeout",
            "last_updated": 1738170001.0,
        }
    }
    mock_runtime_data.coordinator.udp_client = udp_client

    with patch("custom_components.marstek.diagnostics.dt_util.now", return_value=fixed_now):
        result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    assert result == snapshot
