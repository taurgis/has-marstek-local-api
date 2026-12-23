"""Sensor platform for Marstek devices."""

from __future__ import annotations

import logging
import math
from typing import Any

from homeassistant.components.sensor import RestoreSensor, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from . import MarstekConfigEntry
from .capacity_estimator import CARD_ATTRIBUTES
from .const import BAT_STATUS_KEYS, EM_STATUS_KEYS
from .coordinator import MarstekDataUpdateCoordinator
from .entity import MarstekEntity
from .helpers.device_time import time_get_supported
from .helpers.energy_data import energy_getdata_supported
from .helpers.err_get import err_get_supported
from .helpers.restart_detector import RESTART_CARD_ATTRIBUTES
from .helpers.sensor_descriptions import (
    API_STABILITY_SENSORS,
    CLOCK_OFFSET_SENSOR,
    ENERGY_DATA_SENSORS,
    ERR_GET_SENSORS,
    PV_SENSORS,
    SENSORS,
    SYS_INFO_SENSORS,
    MarstekSensorEntityDescription,
)
from .helpers.sensor_stats import COMMAND_STATS_ATTRIBUTES
from .helpers.sys_info import sys_getinfo_supported
from .pymarstek.energy_guard import (
    ENERGY_TOTAL_KEYS,
    MAX_PLAUSIBLE_ENERGY_JUMP_WH,
    energy_total_is_plausible,
)

_LOGGER = logging.getLogger(__name__)
_ENERGY_SENSOR_KEYS = frozenset(description.key for description in ENERGY_DATA_SENSORS)
_ERR_SENSOR_KEYS = frozenset(description.key for description in ERR_GET_SENSORS)

# Read-only platform: every value comes from the shared coordinator, so
# Home Assistant never has to serialize updates for these entities.
# https://developers.home-assistant.io/docs/core/integration-quality-scale/rules/parallel-updates
PARALLEL_UPDATES = 0


def _as_number(value: Any) -> int | float | None:
    """Return *value* as a finite number, or None when it is not one.

    ``bool`` is excluded on purpose: firmware that answers ``true`` where the
    Open API documents a number has failed to take the reading, and publishing
    that as 1 would invent one. A quoted number is accepted because Home
    Assistant parsed those before this guard existed.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        try:
            parsed = float(value)
        except ValueError:
            return None
        return parsed if math.isfinite(parsed) else None
    return None


class MarstekSensor(MarstekEntity, RestoreSensor, SensorEntity):
    """Representation of a Marstek sensor."""

    entity_description: MarstekSensorEntityDescription
    # Card lists and API success-rate counters change on every poll. The
    # cards read the live state, so the recorder does not store them.
    _unrecorded_attributes = CARD_ATTRIBUTES | RESTART_CARD_ATTRIBUTES | COMMAND_STATS_ATTRIBUTES

    def __init__(
        self,
        coordinator: MarstekDataUpdateCoordinator,
        device_info: dict[str, Any],
        description: MarstekSensorEntityDescription,
        config_entry: ConfigEntry | None = None,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, device_info, description)
        self._config_entry = config_entry
        # Last non-numeric reading already reported, so a device stuck on a
        # placeholder warns once instead of once per poll.
        self._last_rejected_value: Any = None

    @property
    def available(self) -> bool:
        """Return False for Energy.GetData sensors once that read is unsupported."""
        if self.entity_description.key in _ENERGY_SENSOR_KEYS and not energy_getdata_supported(
            self.coordinator.rev40
        ):
            return False
        if self.entity_description.key in _ERR_SENSOR_KEYS and not err_get_supported(
            self.coordinator.rev40
        ):
            return False
        if self.entity_description.key == "clock_offset" and not time_get_supported(
            self.coordinator.rev40
        ):
            return False
        return super().available

    async def async_added_to_hass(self) -> None:
        """Restore last good energy totals so total_increasing stays monotonic."""
        await super().async_added_to_hass()

        if self.entity_description.key not in ENERGY_TOTAL_KEYS:
            return

        restored_data = await self.async_get_last_sensor_data()
        if restored_data is None or self.coordinator.data is None:
            return

        restored_value = restored_data.native_value
        if not isinstance(restored_value, (int, float)) or not energy_total_is_plausible(
            restored_value
        ):
            return

        expected_unit = self.entity_description.native_unit_of_measurement
        if restored_data.native_unit_of_measurement != expected_unit:
            return

        current_value = self.coordinator.data.get(self.entity_description.key)
        if (
            energy_total_is_plausible(current_value)
            and isinstance(current_value, (int, float))
            and restored_value - current_value > MAX_PLAUSIBLE_ENERGY_JUMP_WH
        ):
            return
        if not isinstance(current_value, (int, float)) or current_value < restored_value:
            self.coordinator.data[self.entity_description.key] = float(restored_value)

    @property
    def _expects_a_number(self) -> bool:
        """Return True when Home Assistant will read this state as a number.

        A unit or a state class is what makes Home Assistant parse the state
        as a float, so those two flags — not a hand-maintained key list —
        decide which sensors may only publish numbers.
        """
        description = self.entity_description
        return (
            description.native_unit_of_measurement is not None
            or description.state_class is not None
        )

    @property
    def native_value(self) -> StateType:
        """Return the state of the sensor.

        Firmware that cannot read a field sometimes answers with a placeholder
        string (``""``, ``"N/A"``, ``"--"``) or a bool where the Open API
        documents a number. Home Assistant raises on a non-numeric state for a
        sensor that carries a unit or a state class, which drops the reading
        *and* floods the log every poll, so publish ``unknown`` instead and say
        once per value what the device actually sent.

        A quoted number (``"1234"``) is a reading, not a placeholder: Home
        Assistant has always parsed those, so keep accepting them.
        """
        value = self.entity_description.value_fn(
            self.coordinator, self._device_info, self._config_entry
        )
        if value is None or not self._expects_a_number:
            return value
        number = _as_number(value)
        if number is None:
            if value != self._last_rejected_value:
                self._last_rejected_value = value
                _LOGGER.warning(
                    "Device %s sent a non-numeric %s reading (%r); reporting it as unknown",
                    self._device_info.get("ip", "unknown"),
                    self.entity_description.key,
                    value,
                )
            return None
        self._last_rejected_value = None
        return number

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra state attributes for the sensor."""
        if not self.entity_description.attributes_fn:
            return None
        return self.entity_description.attributes_fn(
            self.coordinator, self._device_info, self._config_entry
        )


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: MarstekConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Marstek sensors based on a config entry."""
    coordinator = config_entry.runtime_data.coordinator
    device_info = config_entry.runtime_data.device_info
    device_ip = device_info["ip"]
    _LOGGER.debug("Setting up Marstek sensors: %s", device_ip)

    data = coordinator.data or {}
    data_for_exists = dict(data)
    if coordinator.profile.supports_pv:
        data_for_exists.setdefault("pv_power", None)
        data_for_exists.setdefault("total_pv_energy", None)
        for pv_channel in range(1, 5):
            for metric in ("power", "voltage", "current", "state"):
                data_for_exists.setdefault(f"pv{pv_channel}_{metric}", None)
    pv_keys = {"pv_power", "total_pv_energy"} | {description.key for description in PV_SENSORS}
    sensors: list[MarstekSensor] = []
    for description in (*SENSORS, *PV_SENSORS, *API_STABILITY_SENSORS):
        if not coordinator.profile.supports_pv and description.key in pv_keys:
            continue
        if description.key in BAT_STATUS_KEYS and coordinator.profile.openapi_reset_prone:
            continue
        if description.key in EM_STATUS_KEYS and not coordinator.profile.supports_em_status:
            continue
        # There ES.GetStatus has no pack size to show (see
        # FirmwareProfile.es_bat_cap_is_remaining).
        if description.key == "bat_cap" and coordinator.profile.es_bat_cap_is_remaining:
            continue
        if description.exists_fn(data_for_exists):
            sensors.append(
                MarstekSensor(
                    coordinator,
                    device_info,
                    description,
                    config_entry,
                )
            )

    _LOGGER.debug("Device %s sensors set up, total %d", device_ip, len(sensors))
    async_add_entities(sensors)

    added_sys_info = False

    @callback
    def _async_add_sys_info_sensors() -> None:
        """Add Sys.GetInfo sensors once the probe says the read is supported."""
        nonlocal added_sys_info
        if added_sys_info or not sys_getinfo_supported(coordinator.rev40):
            return
        added_sys_info = True
        async_add_entities(
            MarstekSensor(coordinator, device_info, description, config_entry)
            for description in SYS_INFO_SENSORS
        )

    _async_add_sys_info_sensors()
    config_entry.async_on_unload(
        coordinator.async_add_sys_info_listener(_async_add_sys_info_sensors)
    )

    added_energy = False

    @callback
    def _async_add_energy_sensors() -> None:
        """Add Energy.GetData sensors once the probe says the read is supported."""
        nonlocal added_energy
        if added_energy or not energy_getdata_supported(coordinator.rev40):
            return
        added_energy = True
        async_add_entities(
            MarstekSensor(coordinator, device_info, description, config_entry)
            for description in ENERGY_DATA_SENSORS
        )

    _async_add_energy_sensors()
    config_entry.async_on_unload(coordinator.async_add_energy_listener(_async_add_energy_sensors))

    added_err = False

    @callback
    def _async_add_err_sensors() -> None:
        """Add Err.Get sensors once the probe says the read is supported."""
        nonlocal added_err
        if added_err or not err_get_supported(coordinator.rev40):
            return
        added_err = True
        async_add_entities(
            MarstekSensor(coordinator, device_info, description, config_entry)
            for description in ERR_GET_SENSORS
        )

    _async_add_err_sensors()
    config_entry.async_on_unload(coordinator.async_add_err_listener(_async_add_err_sensors))

    added_time = False

    @callback
    def _async_add_clock_sensor() -> None:
        """Add the clock offset sensor once the probe says Time.Get is supported."""
        nonlocal added_time
        if added_time or not time_get_supported(coordinator.rev40):
            return
        added_time = True
        async_add_entities(
            [MarstekSensor(coordinator, device_info, CLOCK_OFFSET_SENSOR, config_entry)]
        )

    _async_add_clock_sensor()
    config_entry.async_on_unload(coordinator.async_add_time_listener(_async_add_clock_sensor))
