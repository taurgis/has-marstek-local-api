"""Number platform for Marstek SYS configuration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
    RestoreNumber,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfPower
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import MarstekConfigEntry
from .const import DOMAIN
from .coordinator import MarstekDataUpdateCoordinator
from .entity import MarstekEntity, MarstekSysEntity
from .helpers.number_descriptions import (
    NUMBER_ENTITIES,
    MarstekNumberEntityDescription,
)
from .helpers.power_limits import (
    MAX_CHARGE_POWER_MIN_W,
    async_send_power_write,
    log_unknown_top_tier,
    max_charge_power_allowed,
    model_top_tier_w,
    read_back_int,
)
from .pymarstek import MarstekUDPClient
from .pymarstek.command_builder import set_max_charge_power
from .pymarstek.const import CMD_SET_MAX_CHARGE_POWER

PARALLEL_UPDATES = 1


def _parse_dod_int(value: Any, description: MarstekNumberEntityDescription) -> int | None:
    """Return a DOD integer in range, or None when the value is unusable."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not float(value).is_integer():
        return None
    int_value = int(value)
    min_value = int(description.native_min_value or 0)
    max_value = int(description.native_max_value or 0)
    if int_value < min_value or int_value > max_value:
        return None
    return int_value


def _coerce_dod_int(value: float, description: MarstekNumberEntityDescription) -> int:
    """Convert a Home Assistant number value into a valid DOD integer.

    An out-of-range or fractional value came from the caller, not the device,
    so this is a ServiceValidationError rather than a HomeAssistantError.
    https://developers.home-assistant.io/docs/core/integration-quality-scale/rules/action-exceptions
    """
    int_value = _parse_dod_int(value, description)
    if int_value is None:
        min_value = int(description.native_min_value or 0)
        max_value = int(description.native_max_value or 0)
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="sys_write_invalid",
            translation_placeholders={
                "error": (
                    f"value must be an integer between {min_value} and {max_value} (got {value})"
                )
            },
        )
    return int_value


def _restored_dod_value(
    native_value: Any, description: MarstekNumberEntityDescription
) -> int | None:
    """Return a restored DOD integer, or None when the stored value is unusable."""
    return _parse_dod_int(native_value, description)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: MarstekConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Marstek number entities based on a config entry."""
    coordinator = config_entry.runtime_data.coordinator
    device_info = config_entry.runtime_data.device_info
    udp_client = coordinator.udp_client
    profile = coordinator.profile
    async_add_entities(
        MarstekSysNumber(
            coordinator=coordinator,
            device_info=device_info,
            description=description,
            udp_client=udp_client,
            config_entry=config_entry,
        )
        for description in NUMBER_ENTITIES
        if description.supported_fn(profile)
    )

    added_charge = False

    @callback
    def _async_add_max_charge_power() -> None:
        """Add the charge-power number once Sys.GetInfo allows the write."""
        nonlocal added_charge
        if added_charge:
            return
        if model_top_tier_w(profile) is None:
            if coordinator.rev40.write_allowed(CMD_SET_MAX_CHARGE_POWER, profile):
                log_unknown_top_tier(coordinator)
            return
        if not max_charge_power_allowed(coordinator.rev40, profile):
            return
        added_charge = True
        async_add_entities(
            [
                MarstekMaxChargePowerNumber(
                    coordinator=coordinator,
                    device_info=device_info,
                    udp_client=udp_client,
                    config_entry=config_entry,
                )
            ]
        )

    _async_add_max_charge_power()
    config_entry.async_on_unload(
        coordinator.async_add_sys_info_listener(_async_add_max_charge_power)
    )


class MarstekSysNumber(MarstekSysEntity, RestoreNumber):
    """Optimistic number entity for a write-only SYS setting."""

    _attr_suggested_display_precision = 0
    _sys_info_key = "sys_dod"
    entity_description: MarstekNumberEntityDescription

    def __init__(
        self,
        coordinator: MarstekDataUpdateCoordinator,
        device_info: dict[str, Any],
        description: MarstekNumberEntityDescription,
        udp_client: MarstekUDPClient,
        config_entry: ConfigEntry,
    ) -> None:
        """Initialize the SYS number entity."""
        super().__init__(coordinator, device_info, description, udp_client, config_entry)
        self._attr_native_value = float(description.default_value)

    @property
    def native_value(self) -> float | None:
        """Return the read-back depth of discharge, or the last written value."""
        read_back = self.coordinator.data.get("sys_dod") if self.coordinator.data else None
        if isinstance(read_back, int) and not isinstance(read_back, bool):
            return float(read_back)
        return self._attr_native_value

    async def async_added_to_hass(self) -> None:
        """Restore the last acknowledged native value when it is still valid."""
        await super().async_added_to_hass()
        last_data = await self.async_get_last_number_data()
        if last_data is None:
            return
        restored = _restored_dod_value(last_data.native_value, self.entity_description)
        if restored is not None:
            self._attr_native_value = float(restored)

    async def async_set_native_value(self, value: float) -> None:
        """Send DOD.SET and publish the requested value after acknowledgement."""
        int_value = _coerce_dod_int(value, self.entity_description)
        await self._async_sys_write(self.entity_description.method, {"value": int_value})
        self._attr_native_value = float(int_value)
        self.async_write_ha_state()


MAX_CHARGE_POWER_NUMBER = NumberEntityDescription(
    key="max_charge_power_limit",
    translation_key="max_charge_power_limit",
    entity_category=EntityCategory.CONFIG,
)


class MarstekMaxChargePowerNumber(MarstekEntity, NumberEntity):
    """Charge-power limit. The state comes from Sys.GetInfo."""

    _attr_device_class = NumberDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX
    _attr_suggested_display_precision = 0
    entity_description: NumberEntityDescription

    def __init__(
        self,
        coordinator: MarstekDataUpdateCoordinator,
        device_info: dict[str, Any],
        udp_client: MarstekUDPClient,
        config_entry: ConfigEntry,
    ) -> None:
        """Initialize the max charge power number."""
        super().__init__(coordinator, device_info, MAX_CHARGE_POWER_NUMBER)
        self._udp_client = udp_client
        self._config_entry = config_entry
        top = model_top_tier_w(coordinator.profile) or MAX_CHARGE_POWER_MIN_W
        self._attr_native_min_value = float(MAX_CHARGE_POWER_MIN_W)
        self._attr_native_max_value = float(top)

    @property
    def available(self) -> bool:
        """Return False once Set.MaxChargePower is no longer allowed."""
        if not max_charge_power_allowed(self.coordinator.rev40, self.coordinator.profile):
            return False
        return super().available

    @property
    def native_value(self) -> float | None:
        """Return the charge limit Sys.GetInfo reports."""
        value = read_back_int(self.coordinator.data, "sys_max_charge_power")
        if value is None:
            return None
        return float(value)

    async def async_set_native_value(self, value: float) -> None:
        """Send Set.MaxChargePower once, then read Sys.GetInfo back."""
        if not max_charge_power_allowed(self.coordinator.rev40, self.coordinator.profile):
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="power_write_not_allowed",
            )
        if not float(value).is_integer():
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="sys_write_invalid",
                translation_placeholders={"error": f"power must be an integer (got {value})"},
            )
        power = int(value)
        top = int(self._attr_native_max_value)
        if power < MAX_CHARGE_POWER_MIN_W or power > top:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="sys_write_invalid",
                translation_placeholders={
                    "error": (
                        f"power must be an integer between {MAX_CHARGE_POWER_MIN_W} "
                        f"and {top} (got {value})"
                    )
                },
            )
        await async_send_power_write(
            self._udp_client,
            set_max_charge_power(power),
            self._config_entry,
            lambda: self.coordinator.async_refresh_sys_info(force=True),
        )
