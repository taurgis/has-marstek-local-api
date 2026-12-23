"""Config flow schemas for Marstek integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import voluptuous as vol
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)

from ..const import (
    CONF_ACTION_CHARGE_POWER,
    CONF_ACTION_DISCHARGE_POWER,
    CONF_BATTERY_LOW_FOLLOW_CUTOFF,
    CONF_BATTERY_LOW_SOC,
    CONF_CLAMP_NEGATIVE_OFFGRID_POWER,
    CONF_FAILURE_THRESHOLD,
    CONF_PARALLEL_API_REQUESTS,
    CONF_PLUG_ENERGY_IN,
    CONF_PLUG_ENERGY_OUT,
    CONF_POLL_INTERVAL_FAST,
    CONF_POLL_INTERVAL_MEDIUM,
    CONF_POLL_INTERVAL_SLOW,
    CONF_REQUEST_DELAY,
    CONF_REQUEST_TIMEOUT,
    CONF_SHOW_CAPACITY_DASHBOARD,
    CONF_SOCKET_LIMIT,
    CONF_SYNC_CLOCK_AT_SETUP,
    MIN_POLL_INTERVAL,
)

if TYPE_CHECKING:
    import probatio

from .battery_automation import BATTERY_LOW_SOC_MAX, BATTERY_LOW_SOC_MIN

# Voluptuous validators are stateless, so one instance serves every schema.
_PORT_VALIDATOR = vol.All(vol.Coerce(int), vol.Range(min=1, max=65535))


def as_flow_schema(schema: vol.Schema) -> probatio.Schema:
    """Present a Voluptuous schema as the Probatio type Home Assistant 2026.10 annotates.

    Forms still validate with Voluptuous. Core's flow and service signatures
    name Probatio schemas, which is what ``mypy --strict`` checks.
    https://developers.home-assistant.io/blog/2026/09/30/probatio-validation-engine/
    """
    return cast("probatio.Schema", schema)


def build_manual_entry_schema(default_port: int) -> vol.Schema:
    """Build the manual entry schema."""
    return vol.Schema(
        {
            vol.Required(CONF_HOST): cv.string,
            vol.Optional(CONF_PORT, default=default_port): _PORT_VALIDATOR,
        }
    )


def build_host_port_schema(*, default_host: str, default_port: int) -> vol.Schema:
    """Build the pre-filled host/port schema for confirm and reconfigure."""
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=default_host): cv.string,
            vol.Required(CONF_PORT, default=default_port): _PORT_VALIDATOR,
        }
    )


def build_polling_schema(
    *,
    current_fast: int,
    current_medium: int,
    current_slow: int,
) -> vol.Schema:
    """Build polling options schema."""
    return vol.Schema(
        {
            vol.Required(
                CONF_POLL_INTERVAL_FAST,
                default=current_fast,
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_POLL_INTERVAL,
                    max=300,
                    step=5,
                    unit_of_measurement="seconds",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_POLL_INTERVAL_MEDIUM,
                default=current_medium,
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_POLL_INTERVAL,
                    max=86400,
                    step=5,
                    unit_of_measurement="seconds",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_POLL_INTERVAL_SLOW,
                default=current_slow,
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_POLL_INTERVAL,
                    max=86400,
                    step=5,
                    unit_of_measurement="seconds",
                    mode=NumberSelectorMode.BOX,
                )
            ),
        }
    )


def build_network_schema(
    *,
    current_parallel_requests: bool,
    current_delay: float,
    current_timeout: float,
    current_failure_threshold: int,
) -> vol.Schema:
    """Build network options schema."""
    return vol.Schema(
        {
            vol.Required(
                CONF_PARALLEL_API_REQUESTS,
                default=current_parallel_requests,
            ): BooleanSelector(),
            vol.Required(
                CONF_REQUEST_DELAY,
                default=current_delay,
            ): NumberSelector(
                NumberSelectorConfig(
                    min=1.0,
                    max=30.0,
                    step=0.5,
                    unit_of_measurement="seconds",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_REQUEST_TIMEOUT,
                default=current_timeout,
            ): NumberSelector(
                NumberSelectorConfig(
                    min=5.0,
                    max=60.0,
                    step=1.0,
                    unit_of_measurement="seconds",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_FAILURE_THRESHOLD,
                default=current_failure_threshold,
            ): NumberSelector(
                NumberSelectorConfig(
                    min=1,
                    max=10,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                )
            ),
        }
    )


def build_power_schema(
    *,
    current_charge_power: int,
    current_discharge_power: int,
    current_socket_limit: bool,
    current_clamp_negative_offgrid_power: bool,
) -> vol.Schema:
    """Build power options schema."""
    return vol.Schema(
        {
            vol.Required(
                CONF_ACTION_CHARGE_POWER,
                default=current_charge_power,
            ): NumberSelector(
                NumberSelectorConfig(
                    min=-5000,
                    max=0,
                    step=50,
                    unit_of_measurement="W",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_ACTION_DISCHARGE_POWER,
                default=current_discharge_power,
            ): NumberSelector(
                NumberSelectorConfig(
                    min=0,
                    max=5000,
                    step=50,
                    unit_of_measurement="W",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_SOCKET_LIMIT,
                default=current_socket_limit,
            ): BooleanSelector(),
            vol.Required(
                CONF_CLAMP_NEGATIVE_OFFGRID_POWER,
                default=current_clamp_negative_offgrid_power,
            ): BooleanSelector(),
        }
    )


def build_battery_schema(*, follow_cutoff: bool, low_soc: int) -> vol.Schema:
    """Build the battery-low threshold schema."""
    return vol.Schema(
        {
            vol.Required(
                CONF_BATTERY_LOW_FOLLOW_CUTOFF,
                default=follow_cutoff,
            ): BooleanSelector(),
            vol.Required(
                CONF_BATTERY_LOW_SOC,
                default=low_soc,
            ): NumberSelector(
                NumberSelectorConfig(
                    min=BATTERY_LOW_SOC_MIN,
                    max=BATTERY_LOW_SOC_MAX,
                    step=1,
                    unit_of_measurement="%",
                    mode=NumberSelectorMode.BOX,
                )
            ),
        }
    )


def build_dashboard_schema(*, show_capacity_dashboard: bool) -> vol.Schema:
    """Build the optional capacity-dashboard schema."""
    return vol.Schema(
        {
            vol.Required(
                CONF_SHOW_CAPACITY_DASHBOARD,
                default=show_capacity_dashboard,
            ): BooleanSelector(),
        }
    )


def build_clock_schema(*, sync_clock_at_setup: bool) -> vol.Schema:
    """Build the clock-sync options schema."""
    return vol.Schema(
        {
            vol.Required(
                CONF_SYNC_CLOCK_AT_SETUP,
                default=sync_clock_at_setup,
            ): BooleanSelector(),
        }
    )


def build_plug_meter_schema(*, energy_in: str | None, energy_out: str | None) -> vol.Schema:
    """Build the optional external-meter schema.

    Suggested values, not defaults, so emptying a field unlinks the meter.
    """
    energy = EntitySelector(
        EntitySelectorConfig(domain="sensor", device_class=SensorDeviceClass.ENERGY)
    )
    return vol.Schema(
        {
            vol.Optional(CONF_PLUG_ENERGY_IN, description={"suggested_value": energy_in}): energy,
            vol.Optional(CONF_PLUG_ENERGY_OUT, description={"suggested_value": energy_out}): energy,
        }
    )
