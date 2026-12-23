"""Command builder utilities for pymarstek.

All commands are validated before being built to protect devices from
malformed requests. See validators.py for validation rules.
"""

from __future__ import annotations

import logging
from typing import Any

from .const import (
    CMD_BATTERY_STATUS,
    CMD_BLE_ADV,
    CMD_DISCOVER,
    CMD_DOD_SET,
    CMD_EM_STATUS,
    CMD_ENERGY_GET_DATA,
    CMD_ERR_GET,
    CMD_ES_MODE,
    CMD_ES_SET_MODE,
    CMD_ES_STATUS,
    CMD_LED_CTRL,
    CMD_PV_GET_STATUS,
    CMD_SET_MAX_CHARGE_POWER,
    CMD_SET_VER,
    CMD_SYS_GET_INFO,
    CMD_SYS_REBOOT,
    CMD_TIME_GET,
    CMD_TIME_SET,
    CMD_WIFI_STATUS,
)
from .validators import MAX_JSON_RPC_ID, ValidationError, json_dumps_wire, validate_command

_LOGGER = logging.getLogger(__name__)

_request_id = 0


def get_next_request_id() -> int:
    """Get the next request identifier.

    Control firmware stores JSON-RPC ``id`` as uint16. Wrapping through 0
    collides with parse-error replies (``id: 0``, code -32700), so the
    generator cycles ``1..65535`` and never emits 0.
    """
    global _request_id
    _request_id += 1
    if _request_id > MAX_JSON_RPC_ID:
        _request_id = 1
    return _request_id


def reset_request_id() -> None:
    """Reset the request identifier counter."""
    global _request_id
    _request_id = 0


def build_command(
    method: str, params: dict[str, Any] | None = None, *, validate: bool = True
) -> str:
    """Construct a JSON command payload.

    Args:
        method: API method name (e.g., "ES.GetStatus")
        params: Optional parameters dictionary
        validate: Whether to validate the command (default True). Only set to
            False if validation was already performed upstream.

    Returns:
        JSON string of the command

    Raises:
        ValidationError: If command validation fails and validate=True
    """
    command = {
        "id": get_next_request_id(),
        "method": method,
        "params": params or {},
    }

    if validate:
        try:
            validate_command(command)
        except ValidationError as err:
            _LOGGER.error("Command validation failed: %s", err.message)
            raise

    return json_dumps_wire(command)


def discover() -> str:
    """Create a GetDevice command with JSON-RPC id 0.

    Control firmware echoes ``Marstek.GetDevice`` on id 0. Broadcast discovery
    already sends that id; pooled unicast GetDevice (manual add, confirm,
    reconfigure, repairs) must use the same wire id. Other methods still skip
    0 so they cannot collide with parse-error replies.
    """
    command: dict[str, Any] = {
        "id": 0,
        "method": CMD_DISCOVER,
        "params": {"ble_mac": "0"},
    }
    validate_command(command)
    return json_dumps_wire(command)


def get_battery_status(device_id: int = 0) -> str:
    """Create a battery status command.

    Args:
        device_id: Device identifier (0-255)

    Returns:
        JSON command string

    Raises:
        ValidationError: If device_id is invalid
    """
    # Validation happens in build_command via validate_command
    return build_command(CMD_BATTERY_STATUS, {"id": device_id})


def get_es_status(device_id: int = 0) -> str:
    """Create an ES status command.

    Args:
        device_id: Device identifier (0-255)

    Returns:
        JSON command string

    Raises:
        ValidationError: If device_id is invalid
    """
    # Validation happens in build_command via validate_command
    return build_command(CMD_ES_STATUS, {"id": device_id})


def get_es_mode(device_id: int = 0) -> str:
    """Create an ES mode command.

    Args:
        device_id: Device identifier (0-255)

    Returns:
        JSON command string

    Raises:
        ValidationError: If device_id is invalid
    """
    # Validation happens in build_command via validate_command
    return build_command(CMD_ES_MODE, {"id": device_id})


def get_pv_status(device_id: int = 0) -> str:
    """Create a PV status command.

    Args:
        device_id: Device identifier (0-255)

    Returns:
        JSON command string

    Raises:
        ValidationError: If device_id is invalid
    """
    # Validation happens in build_command via validate_command
    return build_command(CMD_PV_GET_STATUS, {"id": device_id})


def _set_es_mode_manual(device_id: int, power: int) -> str:
    """Create an always-on Manual mode command for *power*.

    Charging and discharging differ only in the sign of ``power``: the
    firmware reads negative as charge and positive as discharge.
    """
    config = {
        "mode": "Manual",
        "manual_cfg": {
            "time_num": 0,
            "start_time": "00:00",
            "end_time": "23:59",
            "week_set": 127,
            "power": power,
            "enable": 1,
        },
    }
    return build_command(CMD_ES_SET_MODE, {"id": device_id, "config": config})


def set_es_mode_manual_charge(device_id: int = 0, power: int = -1300) -> str:
    """Create a manual charge command."""
    return _set_es_mode_manual(device_id, power)


def set_es_mode_manual_discharge(device_id: int = 0, power: int = 1300) -> str:
    """Create a manual discharge command."""
    return _set_es_mode_manual(device_id, power)


def get_wifi_status(device_id: int = 0) -> str:
    """Create a WiFi status command.

    Args:
        device_id: Device identifier (0-255)

    Returns:
        JSON command string

    Raises:
        ValidationError: If device_id is invalid
    """
    # Validation happens in build_command via validate_command
    return build_command(CMD_WIFI_STATUS, {"id": device_id})


def get_sys_info(device_id: int = 0) -> str:
    """Create a Sys.GetInfo command."""
    return build_command(CMD_SYS_GET_INFO, {"id": device_id})


def get_energy_data(device_id: int = 0) -> str:
    """Create an Energy.GetData command."""
    return build_command(CMD_ENERGY_GET_DATA, {"id": device_id})


def get_err(device_id: int = 0) -> str:
    """Create an Err.Get command."""
    return build_command(CMD_ERR_GET, {"id": device_id})


def get_time(device_id: int = 0) -> str:
    """Create a Time.Get command."""
    return build_command(CMD_TIME_GET, {"id": device_id})


def set_time(params: dict[str, int]) -> str:
    """Create a Time.Set command from year, month, day, hour, minute, second."""
    return build_command(CMD_TIME_SET, dict(params))


def reboot_ems(device_id: int = 0) -> str:
    """Create a Sys.Reboot command for the EMS target only."""
    return build_command(CMD_SYS_REBOOT, {"id": device_id, "type": 1})


def set_max_charge_power(power: int, device_id: int = 0) -> str:
    """Create a Set.MaxChargePower command. ``power`` is watts."""
    return build_command(CMD_SET_MAX_CHARGE_POWER, {"id": device_id, "power": power})


def set_power_version(version: int, device_id: int = 0) -> str:
    """Create a Set.Ver command. ``version`` is a watt figure."""
    return build_command(CMD_SET_VER, {"id": device_id, "version": version})


def get_em_status(device_id: int = 0) -> str:
    """Create an Energy Meter (CT) status command.

    Args:
        device_id: Device identifier (0-255)

    Returns:
        JSON command string

    Raises:
        ValidationError: If device_id is invalid
    """
    # Validation happens in build_command via validate_command
    return build_command(CMD_EM_STATUS, {"id": device_id})


def set_dod(value: int) -> str:
    """Create a DOD.SET command."""
    return build_command(CMD_DOD_SET, {"value": value})


def set_ble_advertising(enable: int) -> str:
    """Create a Ble.Adv command. 1 enables advertising, 0 disables it."""
    return build_command(CMD_BLE_ADV, {"enable": enable})


def set_led(state: int) -> str:
    """Create a Led.Ctrl command. 1 turns the panel LED on, 0 turns it off."""
    return build_command(CMD_LED_CTRL, {"state": state})
