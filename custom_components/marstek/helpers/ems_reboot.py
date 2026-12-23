"""EMS reboot for firmware whose Sys.GetInfo probe succeeded.

``Sys.Reboot`` is write-only, so it is never probed. The gate is the
``Sys.GetInfo`` verdict, and Venus E mini keeps the write off. The only
target this integration sends is EMS (``type`` 1). INV and BMS reboots
are not built, validated, or exposed.

The reboot command is sent once. A failed reply is reported to the caller.
After a confirmed reboot the device is expected to drop off, so polling
failures in that window keep the last data and do not mark entities failed.
"""

from __future__ import annotations

import logging
from typing import Any, Final

from ..firmware_profile import FirmwareProfile
from ..pymarstek import MarstekUDPClient, ValidationError
from ..pymarstek.command_builder import reboot_ems
from ..pymarstek.const import CMD_SYS_REBOOT
from .rev40_capabilities import Rev40CapabilityCache

_LOGGER = logging.getLogger(__name__)

EMS_REBOOT_TYPE: Final = 1
REBOOT_WINDOW_SECONDS: Final = 90.0
REBOOT_SETTLE_SECONDS: Final = 2.0


def sys_reboot_allowed(cache: Rev40CapabilityCache, profile: FirmwareProfile) -> bool:
    """Return True when Sys.Reboot may be sent for this firmware."""
    return cache.write_allowed(CMD_SYS_REBOOT, profile)


def reboot_acknowledged(response: Any) -> bool:
    """Return True when the device confirmed the EMS reboot."""
    if not isinstance(response, dict):
        return False
    result = response.get("result")
    return isinstance(result, dict) and result.get("set_result") is True


async def async_reboot_ems(
    udp_client: MarstekUDPClient,
    host: str,
    port: int,
    timeout: float,
) -> bool:
    """Send Sys.Reboot type 1 once. Return True when set_result is true."""
    try:
        response = await udp_client.send_request(
            reboot_ems(),
            host,
            port,
            timeout=timeout,
            quiet_on_timeout=True,
        )
    except (TimeoutError, OSError, ValueError, ValidationError) as err:
        _LOGGER.debug("Sys.Reboot to %s failed: %s", host, err)
        return False
    if reboot_acknowledged(response):
        return True
    _LOGGER.debug("Sys.Reboot to %s was not acknowledged", host)
    return False
