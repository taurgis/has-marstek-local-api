"""Button platform for Marstek clock sync."""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import MarstekConfigEntry
from .const import DOMAIN
from .coordinator import MarstekDataUpdateCoordinator
from .entity import MarstekEntity
from .helpers.device_time import time_set_allowed

PARALLEL_UPDATES = 1

SYNC_CLOCK_BUTTON = ButtonEntityDescription(
    key="sync_clock",
    translation_key="sync_clock",
    entity_category=EntityCategory.CONFIG,
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: MarstekConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Sync clock button once Time.Set is allowed."""
    coordinator = config_entry.runtime_data.coordinator
    device_info = config_entry.runtime_data.device_info
    added = False

    @callback
    def _async_add_sync_clock() -> None:
        """Add the button once the Time.Get verdict allows Time.Set."""
        nonlocal added
        if added or not time_set_allowed(coordinator.rev40, coordinator.profile):
            return
        added = True
        async_add_entities([MarstekSyncClockButton(coordinator, device_info)])

    _async_add_sync_clock()
    config_entry.async_on_unload(coordinator.async_add_time_listener(_async_add_sync_clock))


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
