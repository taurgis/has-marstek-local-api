"""Diagnostics support for Marstek integration."""

from __future__ import annotations

import re
import traceback
from datetime import datetime
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from . import MarstekConfigEntry
from .const import (
    CONF_FAILURE_THRESHOLD,
    CONF_PARALLEL_API_REQUESTS,
    CONF_POLL_INTERVAL_FAST,
    CONF_POLL_INTERVAL_MEDIUM,
    CONF_POLL_INTERVAL_SLOW,
    CONF_REQUEST_DELAY,
    CONF_REQUEST_TIMEOUT,
    DEFAULT_FAILURE_THRESHOLD,
    DEFAULT_PARALLEL_API_REQUESTS,
    DEFAULT_POLL_INTERVAL_FAST,
    DEFAULT_POLL_INTERVAL_MEDIUM,
    DEFAULT_POLL_INTERVAL_SLOW,
    DEFAULT_REQUEST_DELAY,
    DEFAULT_REQUEST_TIMEOUT,
)
from .firmware_profile import firmware_profile_diagnostics, resolve_firmware_profile_from_metadata
from .helpers.udp_clients import get_udp_client_for_entry
from .scanner import MarstekScanner

TO_REDACT = {
    CONF_HOST,
    "ip",
    "mac",
    "wifi_mac",
    "ble_mac",
    "wifi_name",
    "network_mac",
    # Wifi.GetStatus network details and the polled address in coordinator data.
    "wifi_ssid",
    "wifi_sta_ip",
    "wifi_sta_gate",
    "wifi_sta_mask",
    "wifi_sta_dns",
    "device_ip",
    "unique_id",
    "wifiMac",
    "bleMac",
    "SSID",
}

# An IPv6 address needs at least four hextets to be distinguishable from a
# timestamp: ``12:34:56`` in a redacted traceback is a clock reading, not an
# address, and redacting it hides the very detail the report is for.
# Compressed forms (``::1``, ``fe80::1``) are matched by their own pattern.
_REDACT_PATTERNS = (
    re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b"),
    re.compile(r"\b[0-9A-Fa-f]{12}\b"),
    re.compile(r"\b[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4}){3,7}\b"),
    re.compile(r"\b(?:[0-9A-Fa-f]{1,4}:){1,7}:[0-9A-Fa-f]{0,4}\b"),
    re.compile(r"\b(?:[A-Za-z0-9-]+\.)+local\b"),
)


def _redact_text(text: str) -> str:
    """Redact sensitive patterns from text."""
    redacted = text
    for pattern in _REDACT_PATTERNS:
        redacted = pattern.sub("**REDACTED**", redacted)
    return redacted


def _format_exception(exc: BaseException | None) -> dict[str, Any] | None:
    """Format exception with full traceback for diagnostics."""
    if exc is None:
        return None

    result: dict[str, Any] = {
        "type": type(exc).__name__,
        "message": _redact_text(str(exc)),
        "traceback": [
            _redact_text(line)
            for line in traceback.format_exception(type(exc), exc, exc.__traceback__)
        ],
    }

    # Include the original cause if this is a chained exception
    if exc.__cause__ is not None:
        result["cause"] = {
            "type": type(exc.__cause__).__name__,
            "message": _redact_text(str(exc.__cause__)),
            "traceback": [
                _redact_text(line)
                for line in traceback.format_exception(
                    type(exc.__cause__), exc.__cause__, exc.__cause__.__traceback__
                )
            ],
        }

    return result


def _format_datetime(dt: datetime | None) -> str | None:
    """Format datetime as ISO string with timezone."""
    if dt is None:
        return None
    return dt.isoformat()


def _format_timestamp(timestamp: float | None) -> str | None:
    """Format a UNIX timestamp as ISO string with timezone."""
    if timestamp is None:
        return None
    return dt_util.utc_from_timestamp(timestamp).isoformat()


def _summarize_command_stats(stats: dict[str, Any]) -> dict[str, Any]:
    """Add derived fields to a command stats bucket."""
    total_attempts = int(stats.get("total_attempts", 0) or 0)
    total_success = int(stats.get("total_success", 0) or 0)
    total_timeouts = int(stats.get("total_timeouts", 0) or 0)
    success_rate = (total_success / total_attempts) if total_attempts else None
    timeout_rate = (total_timeouts / total_attempts) if total_attempts else None

    summary = dict(stats)
    last_error = summary.get("last_error")
    if isinstance(last_error, str):
        summary["last_error"] = _redact_text(last_error)
    summary["success_rate"] = success_rate
    summary["timeout_rate"] = timeout_rate
    summary["last_updated"] = _format_timestamp(stats.get("last_updated"))
    return summary


def _rev40_diagnostics(coordinator: Any, profile: Any) -> dict[str, Any]:
    """Return cached Rev 4.0 verdicts, or an empty snapshot before setup."""
    cache = getattr(coordinator, "rev40", None)
    diagnostics = getattr(cache, "diagnostics", None)
    if callable(diagnostics):
        snapshot = diagnostics(profile)
        if isinstance(snapshot, dict):
            return snapshot
    return {
        "firmware_version": getattr(profile, "firmware_version", None),
        "probed": False,
        "skip_reason": None,
        "methods": {},
        "writes": {},
    }


def _scanner_diagnostics(entry_id: str) -> dict[str, Any]:
    """Return the scanner's last-scan snapshot, if the singleton exists.

    The scanner is shared by every entry; keep only this entry's unicast
    refresh so one device's diagnostics do not list the others.
    """
    scanner = MarstekScanner._scanner
    if scanner is None:
        return {"initialized": False}
    snapshot = scanner.diagnostics()
    snapshot["unicast_refreshes"] = [
        result
        for result in snapshot.get("unicast_refreshes", [])
        if result.get("entry_id") == entry_id
    ]
    return {"initialized": True, **snapshot}


def _build_polling_config(
    entry: MarstekConfigEntry, *, parallel_requests_safe: bool
) -> dict[str, Any]:
    """Build polling configuration from entry options."""
    parallel_requested = bool(
        entry.options.get(
            CONF_PARALLEL_API_REQUESTS,
            DEFAULT_PARALLEL_API_REQUESTS,
        )
    )
    parallel_enabled = parallel_requested and parallel_requests_safe
    configured_delay = float(entry.options.get(CONF_REQUEST_DELAY, DEFAULT_REQUEST_DELAY))

    return {
        "poll_interval_fast": entry.options.get(
            CONF_POLL_INTERVAL_FAST, DEFAULT_POLL_INTERVAL_FAST
        ),
        "poll_interval_medium": entry.options.get(
            CONF_POLL_INTERVAL_MEDIUM, DEFAULT_POLL_INTERVAL_MEDIUM
        ),
        "poll_interval_slow": entry.options.get(
            CONF_POLL_INTERVAL_SLOW, DEFAULT_POLL_INTERVAL_SLOW
        ),
        "parallel_api_requests": parallel_enabled,
        "request_strategy": "parallel" if parallel_enabled else "sequential",
        "request_delay": configured_delay,
        "request_delay_effective": 0.0 if parallel_enabled else configured_delay,
        "udp_rate_limit_bypassed": parallel_enabled,
        "request_timeout": entry.options.get(CONF_REQUEST_TIMEOUT, DEFAULT_REQUEST_TIMEOUT),
        "failure_threshold": entry.options.get(CONF_FAILURE_THRESHOLD, DEFAULT_FAILURE_THRESHOLD),
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: MarstekConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data.coordinator
    device_info = entry.runtime_data.device_info

    # Get current time for reference
    now = dt_util.now()

    # Calculate time since last successful update
    last_success_time = getattr(coordinator, "last_update_success_time", None)
    time_since_success = None
    if last_success_time is not None:
        delta = now - last_success_time
        time_since_success = f"{delta.total_seconds():.1f} seconds ago"

    # Get last attempt time
    last_attempt_time = getattr(coordinator, "last_update_attempt_time", None)
    time_since_attempt = None
    if last_attempt_time is not None:
        delta = now - last_attempt_time
        time_since_attempt = f"{delta.total_seconds():.1f} seconds ago"

    # Get consecutive failures count
    consecutive_failures = getattr(coordinator, "consecutive_failures", 0)

    # Get polling configuration (actual values being used)
    profile = resolve_firmware_profile_from_metadata(entry.data)
    polling_config = _build_polling_config(
        entry, parallel_requests_safe=profile.parallel_requests_safe
    )

    # Command diagnostics from this device's UDP client (if available)
    udp_client = get_udp_client_for_entry(hass, entry)
    device_command_stats: dict[str, dict[str, Any]] = {}
    get_stats = getattr(udp_client, "get_command_stats_for_ip", None)
    if callable(get_stats):
        raw_stats = get_stats(coordinator.device_ip)
        if isinstance(raw_stats, dict):
            device_command_stats = {
                method: _summarize_command_stats(stats)
                for method, stats in raw_stats.items()
                if isinstance(stats, dict)
            }

    return {
        "entry": {
            "title": entry.title,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "device_info": async_redact_data(device_info, TO_REDACT),
        "firmware_profile": firmware_profile_diagnostics(profile),
        "rev40_capabilities": _rev40_diagnostics(coordinator, profile),
        "polling_config": polling_config,
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "last_update_success_time": _format_datetime(last_success_time),
            "time_since_last_success": time_since_success,
            "last_update_attempt_time": _format_datetime(last_attempt_time),
            "time_since_last_attempt": time_since_attempt,
            "consecutive_failures": consecutive_failures,
            "diagnostics_generated_at": _format_datetime(now),
        },
        "command_stats": device_command_stats,
        "coordinator_data": async_redact_data(
            coordinator.data if coordinator.data else {}, TO_REDACT
        ),
        "scanner": _scanner_diagnostics(entry.entry_id),
        "last_exception": _format_exception(coordinator.last_exception),
    }
