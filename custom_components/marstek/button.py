"""Button platform for Marstek clock sync and EMS restart."""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import (  # type: ignore[attr-defined]
    ButtonDeviceClass,
    ButtonEntity,
    ButtonEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import MarstekConfigEntry
from .const import DOMAIN
from .coordinator import MarstekDataUpdateCoordinator
from .entity import MarstekEntity
from .helpers.device_time import time_set_allowed
from .helpers.ems_reboot import sys_reboot_allowed

PARALLEL_UPDATES = 1

SYNC_CLOCK_BUTTON = ButtonEntityDescription(
    key="sync_clock",
    translation_key="sync_clock",
    entity_category=EntityCategory.CONFIG,
)

RESTART_EMS_BUTTON = ButtonEntityDescription(
    key="restart_ems",
    translation_key="restart_ems",
    device_class=ButtonDeviceClass.RESTART,
    entity_category=EntityCategory.CONFIG,
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: MarstekConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up clock sync and EMS restart once the matching write is allowed."""
    coordinator = config_entry.runtime_data.coordinator
    device_info = config_entry.runtime_data.device_info
    added_sync = False
    added_reboot = False

    @callback
    def _async_add_sync_clock() -> None:
        """Add the button once the Time.Get verdict allows Time.Set."""
        nonlocal added_sync
        if added_sync or not time_set_allowed(coordinator.rev40, coordinator.profile):
            return
        added_sync = True
        async_add_entities([MarstekSyncClockButton(coordinator, device_info)])

    @callback
    def _async_add_restart_ems() -> None:
        """Add the button once the Sys.GetInfo verdict allows Sys.Reboot."""
        nonlocal added_reboot
        if added_reboot or not sys_reboot_allowed(coordinator.rev40, coordinator.profile):
            return
        added_reboot = True
        async_add_entities([MarstekRestartEmsButton(coordinator, device_info)])

    _async_add_sync_clock()
    _async_add_restart_ems()
    config_entry.async_on_unload(coordinator.async_add_time_listener(_async_add_sync_clock))
    config_entry.async_on_unload(coordinator.async_add_sys_info_listener(_async_add_restart_ems))


class MarstekSyncClockButton(MarstekEntity, ButtonEntity):
    """Set the device clock to Home Assistant local time."""

    def __init__(
        self,
        coordinator: MarstekDataUpdateCoordinator,
        device_info: dict[str, Any],
    ) -> None:
        """Initialize the Sync clock button."""
        super().__init__(coordinator, device_info, SYNC_CLOCK_BUTTON)

    @property
    def available(self) -> bool:
        """Return False once Time.Set is no longer allowed."""
        if not time_set_allowed(self.coordinator.rev40, self.coordinator.profile):
            return False
        return super().available

    async def async_press(self) -> None:
        """Write Home Assistant local time, then read the clock back."""
        synced = await self.coordinator.async_sync_clock()
        if not synced:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="clock_sync_failed",
            )


class MarstekRestartEmsButton(MarstekEntity, ButtonEntity):
    """Restart the EMS. INV and BMS reboots are not offered."""

    def __init__(
        self,
        coordinator: MarstekDataUpdateCoordinator,
        device_info: dict[str, Any],
    ) -> None:
        """Initialize the Restart EMS button."""
        super().__init__(coordinator, device_info, RESTART_EMS_BUTTON)

    @property
    def available(self) -> bool:
        """Return False once Sys.Reboot is no longer allowed."""
        if not sys_reboot_allowed(self.coordinator.rev40, self.coordinator.profile):
            return False
        return super().available

    async def async_press(self) -> None:
        """Send the EMS reboot once. A failed command is raised to the user."""
        restarted = await self.coordinator.async_reboot_ems()
        if not restarted:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="ems_reboot_failed",
            )
