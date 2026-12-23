"""Max charge power and power-version controls for Rev 4.0 firmware.

``Set.MaxChargePower`` and ``Set.Ver`` are write-only. The gate is the
``Sys.GetInfo`` verdict, because that read reports ``max_charge_power`` and
``set_ver``. Venus E mini keeps both writes off.

``Set.Ver`` is sent as a watt figure. The Rev 4.0 example sends
``version: 2500``, and the vendor firmware accepts 800, 2200 and 2500 W.
``Sys.GetInfo`` reports the active setting as a code, which this module
maps back to watts.

The power-version select offers 800 W and the model's top tier. Venus A is
1500 W, Venus D is 2500 W (the firmware ceiling; the documented Set.Ver
tier is 2200 W), and Venus C, Venus E and Venus E 2.0 are 2500 W. An
unknown family has no select. Each config entry logs that once, and a
reload logs it again.

Each write is sent once. A failed reply is raised to the caller.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry

from ..firmware_profile import DeviceFamily, FirmwareProfile
from ..pymarstek import MarstekUDPClient, ValidationError
from ..pymarstek.const import CMD_SET_MAX_CHARGE_POWER, CMD_SET_VER
from .polling import polling_paused
from .rev40_capabilities import Rev40CapabilityCache
from .sys_write import (
    raise_sys_write_error,
    require_sys_write_ack,
    sys_write_target,
    sys_write_timeout,
)

_LOGGER = logging.getLogger(__name__)

POWER_BASELINE_W: Final = 800
MAX_CHARGE_POWER_MIN_W: Final = 0

# Sys.GetInfo ``set_ver`` codes from the Rev 4.0 field table.
SET_VER_CODE_WATTS: Final[dict[int, int]] = {
    0: 2500,
    1: 800,
    2: 600,
    3: 2200,
    4: 1200,
    5: 1500,
}

# Top tier the power-version select and the charge-power number may offer.
# Venus D follows the firmware ceiling used by MarstekEnergy/ha_marstek.
_MODEL_TOP_TIER_W: Final[dict[DeviceFamily, int]] = {
    DeviceFamily.VENUS_A: 1500,
    DeviceFamily.VENUS_C: 2500,
    DeviceFamily.VENUS_D: 2500,
    DeviceFamily.VENUS_E: 2500,
    DeviceFamily.VENUS_E2: 2500,
}


def model_top_tier_w(profile: FirmwareProfile) -> int | None:
    """Return the model's top power tier, or None when it is unknown."""
    return _MODEL_TOP_TIER_W.get(profile.family)


def power_version_options(profile: FirmwareProfile) -> list[str] | None:
    """Return the 800 W baseline and the model top tier, or None."""
    top = model_top_tier_w(profile)
    if top is None:
        return None
    options = [f"{POWER_BASELINE_W} W"]
    highest = f"{top} W"
    if highest not in options:
        options.append(highest)
    return options


def log_unknown_top_tier(coordinator: Any) -> None:
    """Log once per coordinator when the family has no known top power tier."""
    if coordinator.unknown_top_tier_logged:
        return
    coordinator.unknown_top_tier_logged = True
    _LOGGER.info(
        "No power-version select for %s: the model top tier is unknown",
        coordinator.profile.family.value,
    )


def set_ver_watts(code: object) -> int | None:
    """Map a Sys.GetInfo set_ver code to watts."""
    if isinstance(code, bool) or not isinstance(code, int):
        return None
    return SET_VER_CODE_WATTS.get(code)


def power_option_watts(option: str) -> int | None:
    """Parse a power-version option such as ``800 W``."""
    if not option.endswith(" W"):
        return None
    raw = option[:-2]
    if not raw.isdigit():
        return None
    return int(raw)


def max_charge_power_allowed(cache: Rev40CapabilityCache, profile: FirmwareProfile) -> bool:
    """Return True when Set.MaxChargePower may be sent."""
    return cache.write_allowed(CMD_SET_MAX_CHARGE_POWER, profile) and (
        model_top_tier_w(profile) is not None
    )


def set_ver_allowed(cache: Rev40CapabilityCache, profile: FirmwareProfile) -> bool:
    """Return True when Set.Ver may be sent and the top tier is known."""
    return cache.write_allowed(CMD_SET_VER, profile) and power_version_options(profile) is not None


async def async_send_power_write(
    udp_client: MarstekUDPClient,
    command: str,
    config_entry: ConfigEntry,
    refresh: Callable[[], Awaitable[None]],
) -> None:
    """Send one power-limit write, require set_result, then refresh Sys.GetInfo."""
    host, port = sys_write_target(config_entry)
    timeout = sys_write_timeout(config_entry)
    async with polling_paused(udp_client, host):
        try:
            response = await udp_client.send_request(
                command,
                host,
                port,
                timeout=timeout,
                quiet_on_timeout=True,
            )
        except (TimeoutError, ValidationError, OSError, ValueError) as err:
            raise_sys_write_error(err)
        require_sys_write_ack(response)
        await refresh()


def read_back_int(data: dict[str, Any] | None, key: str) -> int | None:
    """Return an integer read-back field, or None."""
    if not data:
        return None
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value
