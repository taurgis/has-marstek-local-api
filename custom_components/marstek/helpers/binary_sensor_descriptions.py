"""Binary sensor descriptions for Marstek devices."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

# Package import: ``binary_sensor.const`` does not exist before Home Assistant
# 2026.10. The package re-exports the enum without ``__all__``.
from homeassistant.components.binary_sensor import (  # type: ignore[attr-defined]
    BinarySensorDeviceClass,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory

from .battery_automation import battery_is_charging


@dataclass(kw_only=True)
class MarstekBinarySensorEntityDescription(BinarySensorEntityDescription):  # type: ignore[misc]
    """Marstek binary sensor entity description."""

    value_fn: Callable[[dict[str, Any]], bool | None]
    exists_fn: Callable[[dict[str, Any]], bool] = lambda data: True


def _exists_key(key: str, data: dict[str, Any]) -> bool:
    """Check if key exists in data."""
    return key in data


BINARY_SENSORS: tuple[MarstekBinarySensorEntityDescription, ...] = (
    MarstekBinarySensorEntityDescription(
        key="ct_connection",
        translation_key="ct_connection",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.get("ct_connected"),
        exists_fn=lambda data: _exists_key("ct_connected", data),
    ),
    MarstekBinarySensorEntityDescription(
        key="bat_charg_flag",
        translation_key="charge_permission",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: (
            bool(data.get("bat_charg_flag")) if data.get("bat_charg_flag") is not None else None
        ),
        exists_fn=lambda data: _exists_key("bat_charg_flag", data),
    ),
    MarstekBinarySensorEntityDescription(
        key="bat_dischrg_flag",
        translation_key="discharge_permission",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: (
            bool(data.get("bat_dischrg_flag")) if data.get("bat_dischrg_flag") is not None else None
        ),
        exists_fn=lambda data: _exists_key("bat_dischrg_flag", data),
    ),
    # Home Assistant battery automations: on means the pack is low.
    # https://www.home-assistant.io/integrations/battery/
    MarstekBinarySensorEntityDescription(
        key="battery_low",
        translation_key="battery_low",
        device_class=BinarySensorDeviceClass.BATTERY,
        value_fn=lambda _data: None,
    ),
    # On means the battery is charging. The entity computes the deadband.
    MarstekBinarySensorEntityDescription(
        key="battery_charging",
        translation_key="battery_charging",
        device_class=BinarySensorDeviceClass.BATTERY_CHARGING,
        value_fn=lambda data: battery_is_charging(data.get("battery_power")),
    ),
)

# Created only after the Rev 4.0 probe says Err.Get is supported.
# On means at least one reported code is greater than zero.
# No entity_category: Fault is the automation signal and stays on the
# device page, the same way Battery low does. Diagnostic would hide it
# with the rarely used readings.
FAULT_BINARY_SENSOR = MarstekBinarySensorEntityDescription(
    key="fault",
    translation_key="fault",
    device_class=BinarySensorDeviceClass.PROBLEM,
    value_fn=lambda data: data.get("err_fault"),
)
