"""Sys.GetInfo read-back for firmware that answered the Rev 4.0 probe.

The read runs only after the cached verdict says ``Sys.GetInfo`` is
supported. A failed read keeps the previous values and never raises, so
the rest of the coordinator poll stays available.
"""

from __future__ import annotations

import logging
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from ..const import DOMAIN
from ..pymarstek import MarstekUDPClient
from ..pymarstek.command_builder import get_sys_info
from ..pymarstek.const import CMD_SYS_GET_INFO
from ..pymarstek.rev40 import SysGetInfo, parse_sys_get_info, sys_info_readable
from .flow_helpers import get_unique_id_from_device_info
from .rev40_capabilities import MethodVerdict, Rev40CapabilityCache

_LOGGER = logging.getLogger(__name__)

SYS_INFO_DATA_KEYS: Final[frozenset[str]] = frozenset(
    {
        "sys_dod",
        "sys_ble_state",
        "sys_ble_adv_en",
        "sys_led_state",
        "sys_ems_app_ver",
        "sys_boot_ver",
        "sys_set_ver",
        "sys_bms_ver",
        "sys_inv_ver",
        "sys_max_charge_power",
    }
)

_FIELD_TO_KEY: Final[tuple[tuple[str, str], ...]] = (
    ("dod", "sys_dod"),
    ("ble_state", "sys_ble_state"),
    ("ble_adv_en", "sys_ble_adv_en"),
    ("led_state", "sys_led_state"),
    ("ems_app_ver", "sys_ems_app_ver"),
    ("boot_ver", "sys_boot_ver"),
    ("set_ver", "sys_set_ver"),
    ("bms_ver", "sys_bms_ver"),
    ("inv_ver", "sys_inv_ver"),
    ("max_charge_power", "sys_max_charge_power"),
)


def sys_getinfo_supported(cache: Rev40CapabilityCache) -> bool:
    """Return True when the cached Sys.GetInfo verdict is supported."""
    return cache.verdict(CMD_SYS_GET_INFO) is MethodVerdict.SUPPORTED


def carry_sys_info(previous: dict[str, Any] | None, current: dict[str, Any]) -> dict[str, Any]:
    """Copy the last Sys.GetInfo values into a fresh status poll."""
    if not previous:
        return current
    for key in SYS_INFO_DATA_KEYS:
        if key in previous and key not in current:
            current[key] = previous[key]
    return current


def apply_sys_info(data: dict[str, Any], info: SysGetInfo) -> dict[str, Any]:
    """Write parsed Sys.GetInfo fields into coordinator data.

    A field the reply omitted keeps the previous value.
    """
    for field, key in _FIELD_TO_KEY:
        value = getattr(info, field)
        if value is not None:
            data[key] = value
    return data


def sys_info_has_readback(data: dict[str, Any] | None, key: str) -> bool:
    """Return True when coordinator data already holds a read-back value."""
    return data is not None and data.get(key) is not None


async def async_fetch_sys_info(
    udp_client: MarstekUDPClient,
    host: str,
    port: int,
    timeout: float,
) -> SysGetInfo | None:
    """Send Sys.GetInfo and parse it. Return None when the read fails."""
    try:
        response = await udp_client.send_request(
            get_sys_info(),
            host,
            port,
            timeout=timeout,
            quiet_on_timeout=True,
        )
    except (TimeoutError, OSError, ValueError) as err:
        _LOGGER.debug("Sys.GetInfo to %s failed: %s", host, err)
        return None
    if not isinstance(response, dict) or "error" in response:
        _LOGGER.debug("Sys.GetInfo to %s returned no result", host)
        return None
    info = parse_sys_get_info(response)
    if not sys_info_readable(info):
        _LOGGER.debug("Sys.GetInfo to %s had no readable fields", host)
        return None
    return info


def async_update_device_versions(
    hass: HomeAssistant,
    entry: ConfigEntry,
    info: SysGetInfo,
) -> None:
    """Fill device-registry software and boot versions from Sys.GetInfo.

    ``sw_version`` stays the discovery firmware number and adds the EMS
    application version when the device reports one. ``hw_version`` is the
    boot version: Sys.GetInfo has no separate hardware revision.
    """
    identifier = get_unique_id_from_device_info(entry.data)
    if identifier is None:
        return
    registry = dr.async_get(hass)
    device = registry.async_get_device_by_identifier((DOMAIN, identifier), entry.entry_id)
    if device is None:
        return
    updates: dict[str, str] = {}
    if info.ems_app_ver is not None:
        base = entry.data.get("version")
        sw_version = (
            f"{base} (EMS {info.ems_app_ver})" if base is not None else str(info.ems_app_ver)
        )
        if device.sw_version != sw_version:
            updates["sw_version"] = sw_version
    if info.boot_ver is not None:
        hw_version = str(info.boot_ver)
        if device.hw_version != hw_version:
            updates["hw_version"] = hw_version
    if "sw_version" in updates and "hw_version" in updates:
        registry.async_update_device(
            device.id,
            sw_version=updates["sw_version"],
            hw_version=updates["hw_version"],
        )
    elif "sw_version" in updates:
        registry.async_update_device(device.id, sw_version=updates["sw_version"])
    elif "hw_version" in updates:
        registry.async_update_device(device.id, hw_version=updates["hw_version"])
