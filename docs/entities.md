# Entities

This page lists every sensor and control the integration can create, with its name, unit and whether it starts on or off. Use it to find the right sensor for a dashboard card or an automation, or to check why a sensor is missing on your battery.

An entity is one sensor or control in Home Assistant, such as **Battery level** or **Operating mode**. Names below match the English names Home Assistant shows. The **Key** column is the internal name; you mostly need it when you read other pages or report a problem.

Not every battery gets every entity. Solar inputs, UPS mode and the depth of discharge, Bluetooth and LED controls are only created when your model and [firmware](guide/glossary.md#firmware) support them. A missing entity is left off the device page instead of showing as unavailable forever. If a firmware update adds or removes one of these features, the integration reloads the battery by itself and the list updates. See [Firmware updates](configuration.md#firmware-updates).

> [!NOTE]
> Some entities are **Diagnostic** and **disabled by default**. To turn one on, open it from the device page, select the gear icon, switch on **Enabled**, and select **Update**.

> [!WARNING] Battery detail sensors start disabled
> Reading battery details is suspected to make some Marstek firmware restart by itself ([issue #14](https://github.com/taurgis/has-marstek-local-api/issues/14)). The five entities that need that reading are therefore **disabled by default on new installations**: Battery temperature, Battery remaining capacity, Battery rated capacity, Charge permission and Discharge permission. The integration only asks the battery for these details while at least one of them is enabled. On firmware **150** or newer, enabling any of them starts those requests again.
>
> **Firmware that can reset the Open API (Venus A, D, E 3.0 or Venus E mini below 150, Venus C or Venus E 2.0 below 156, or an unknown firmware number):** those five entities are not created at all, even if you enabled them before, and the battery is never asked for these details. See [Repairs](repairs.md#firmware-can-reset-open-api). After a firmware update to 150 or newer, they come back (still disabled by default).
>
> **Upgrading an existing install on firmware 150 or newer?** Entities that were already registered stay enabled; upgrades never disable entities on firmware that can safely use them. To stop the battery detail requests, disable the five entities above once by hand (device page → entity → ⚙️ → *Enabled* off).

<details class="details custom-block">
<summary>Technical details</summary>

All entities are **coordinator-backed** (no per-entity polling): one shared update per battery feeds every entity.

Capability-gated entities (PV channels, UPS, SYS DOD/BLE/LED) are **created only when the firmware profile supports them**. After a firmware update that unlocks or removes those capabilities, setup, the scanner, or **Reconfigure** refreshes `ver` (unicast `Marstek.GetDevice` if broadcast cannot reach the device) and reloads the config entry so the entity set matches the new profile.

Meter input/output energy sensors are created when `EM.GetStatus` (or the Rev 3.1 `ES.GetMode` fallback) actually reports those fields. Control generation 148 and newer scales the wire unit 0.1 Wh → Wh when the device serves `EM.GetStatus`; older profiles leave a present value unscaled. SYS and UPS stay gated at generation 150.

The battery detail entities depend on the `Bat.GetStatus` call: Battery temperature (`bat_temp`), Battery remaining capacity (`bat_capacity`), Battery rated capacity (`bat_rated_capacity`), Charge permission (`bat_charg_flag`) and Discharge permission (`bat_dischrg_flag`). Enabling any of them resumes the call automatically on Control firmware **150+**. On reset-prone firmware, `Bat.GetStatus` is never sent, and after a firmware update to 150+ setup or the scanner reloads the config entry so the entities can be created again.

</details>

## Sensors

These are the main readings. Power is in watts (W), energy in watt-hours (Wh). **Total power** and the **Phase A/B/C power** sensors come from the Marstek [CT meter](guide/glossary.md#ct-meter-ct002-ct003) at your fuse box, so they show your house's grid power, not the battery's. Despite their names, **Total grid input energy** and **Total grid output energy** count energy into and out of the battery itself; [Energy dashboard](energy_dashboard.md) explains where each one belongs.

| Entity name | Key | Unit | Category | Default |
|---|---|---|---|---|
| Battery level | `battery_soc` | % | — | Enabled |
| Battery power | `battery_power` | W | — | Enabled |
| On-grid power | `ongrid_power` | W | — | Enabled (if supported) |
| Off-grid power | `offgrid_power` | W | — | Enabled (if supported). Optional clamp to 0 W for negative readings: see [Options](options.md#power-settings). |
| PV power | `pv_power` | W | — | Enabled (if supported) |
| Device mode | `device_mode` | — | — | Enabled |
| Battery status | `battery_status` | — | — | Enabled |
| Total power | `em_total_power` | W | — | Enabled (not on Venus C below 155) |
| Phase A power | `em_a_power` | W | — | Enabled (not on Venus C below 155) |
| Phase B power | `em_b_power` | W | — | Enabled (not on Venus C below 155) |
| Phase C power | `em_c_power` | W | — | Enabled (not on Venus C below 155) |
| Meter input energy | `em_input_energy` | Wh | — | Enabled (if reported) |
| Meter output energy | `em_output_energy` | Wh | — | Enabled (if reported) |
| Total solar energy | `total_pv_energy` | Wh | — | Enabled (Venus A and D only) |
| Total grid output energy | `total_grid_output_energy` | Wh | — | Enabled |
| Total grid input energy | `total_grid_input_energy` | Wh | — | Enabled |
| Total load energy | `total_load_energy` | Wh | — | Enabled |
| Battery total capacity | `bat_cap` | Wh | — | Enabled (if reported; not created on Venus E mini, whose firmware reports remaining energy there) |
| Usable capacity | `battery_usable_capacity` | Wh | — | Enabled. Unknown until enough clean measurements exist; see [Usable capacity](usable-capacity.md). |
| Battery state of health | `battery_state_of_health` | % | — | Enabled (when the rated capacity is known) |

### Restarts

| Entity name | Key | Unit | Category | Default |
|---|---|---|---|---|
| Restarts | `device_restarts` | — | Diagnostic | Enabled |

Counts how often the battery restarted. A battery that restarts often may have a firmware or Wi-Fi problem. Short network dropouts and brief network resets are listed on the card but not counted as restarts. See [Restarts and dropouts](usable-capacity.md#restarts-and-dropouts)
for how the integration tells them apart.

<details class="details custom-block">
<summary>Technical details</summary>

The Open API has no uptime field, so a restart is
read from what a boot leaves in the polls the integration already makes; no
request is added. A restart is told apart from Wi-Fi that answers late, a network
dropout, or a brief network reset (listed, not counted). Attributes:
`restarts_30d`, `dropouts_30d`, `network_resets_30d`, `last_restart_at`,
`tracked_since` (when the log started), and `outages` (every outage of the last 30 days, for the card's Restarts tab;
kept out of the recorder).

</details>

### PV channel sensors (PV1 to PV4)

These show each solar panel input separately. They are created on every Venus A and Venus D, for all four channels, even if a channel has no panel. Other models don't get them.
Power values are in watts. **PV state** is `1` while that input is producing power and `0` when it is not. It follows that channel's power; the battery does not send a separate status.

<details class="details custom-block">
<summary>Technical details</summary>

Channel 1 is deciwatts (tenths of a watt) on observed firmware
(including 148.3, 149, and 150.9); the parser divides by 10, matching 1.0.0.
That PV1 scale is independent of the solar-energy ×10 used for [#35](https://github.com/taurgis/has-marstek-local-api/issues/35).
Do not skip the ÷10 ([#57](https://github.com/taurgis/has-marstek-local-api/issues/57)).

</details>

| Entity name | Key | Unit | Category | Default |
|---|---|---|---|---|
| PV1 power | `pv1_power` | W | — | Enabled (if supported) |
| PV1 voltage | `pv1_voltage` | V | — | Enabled (if supported) |
| PV1 current | `pv1_current` | A | — | Enabled (if supported) |
| PV1 state | `pv1_state` | — | — | Enabled (if supported) |
| PV2 power | `pv2_power` | W | — | Enabled (if supported) |
| PV2 voltage | `pv2_voltage` | V | — | Enabled (if supported) |
| PV2 current | `pv2_current` | A | — | Enabled (if supported) |
| PV2 state | `pv2_state` | — | — | Enabled (if supported) |
| PV3 power | `pv3_power` | W | — | Enabled (if supported) |
| PV3 voltage | `pv3_voltage` | V | — | Enabled (if supported) |
| PV3 current | `pv3_current` | A | — | Enabled (if supported) |
| PV3 state | `pv3_state` | — | — | Enabled (if supported) |
| PV4 power | `pv4_power` | W | — | Enabled (if supported) |
| PV4 voltage | `pv4_voltage` | V | — | Enabled (if supported) |
| PV4 current | `pv4_current` | A | — | Enabled (if supported) |
| PV4 state | `pv4_state` | — | — | Enabled (if supported) |

### Diagnostic sensors (disabled by default)

These help when you troubleshoot: Wi-Fi signal and network details, battery temperature and capacity, and how often the battery answers the integration's requests (**API success rate**). They start disabled. Enable the ones you need as described at the top of this page. The battery temperature and capacity sensors have extra conditions; see the warning at the top.

| Entity name | Key | Unit | Category | Default |
|---|---|---|---|---|
| WiFi signal strength | `wifi_rssi` | dBm | Diagnostic | Disabled |
| Wi‑Fi IP address | `wifi_sta_ip` | — | Diagnostic | Disabled |
| Wi‑Fi gateway | `wifi_sta_gate` | — | Diagnostic | Disabled |
| Wi‑Fi subnet mask | `wifi_sta_mask` | — | Diagnostic | Disabled |
| Wi‑Fi DNS | `wifi_sta_dns` | — | Diagnostic | Disabled |
| Battery temperature | `bat_temp` | °C | Diagnostic | Disabled |
| Battery remaining capacity | `bat_capacity` | Wh | Diagnostic | Disabled |
| Battery rated capacity | `bat_rated_capacity` | Wh | Diagnostic | Disabled |
| Device IP | `device_ip` | — | Diagnostic | Disabled |
| Device version | `device_version` | — | Diagnostic | Disabled |
| Wi‑Fi name | `wifi_name` | — | Diagnostic | Disabled |
| BLE MAC | `ble_mac` | — | Diagnostic | Disabled |
| Wi‑Fi MAC | `wifi_mac` | — | Diagnostic | Disabled |
| MAC address | `mac` | — | Diagnostic | Disabled |
| API success rate (overall, and one per request type: ES.GetMode, ES.GetStatus, EM.GetStatus, PV.GetStatus, Wifi.GetStatus, Bat.GetStatus, ES.SetMode) | `api_success_rate_*` | % | Diagnostic | Disabled |

The percentage is what history keeps. The attempt, timeout, and latency counters shown on the sensor change on every poll, so they are left out of the recorder.

### Sys.GetInfo sensors

These appear only when the battery answers `Sys.GetInfo`. The integration reads that method every 10 minutes, and once more right after a depth-of-discharge, LED, Bluetooth, max-charge-power, or power-version write. A failed read keeps the last values and does not make the other entities unavailable.

| Entity name | Key | Unit | Category | Default |
|---|---|---|---|---|
| EMS app version | `ems_app_version` | — | Diagnostic | Disabled |
| BMS version | `bms_version` | — | Diagnostic | Disabled |
| Inverter version | `inverter_version` | — | Diagnostic | Disabled |
| Boot version | `boot_version` | — | Diagnostic | Disabled |
| BLE connected state | `ble_connected` | — | Diagnostic | Disabled |
| Max charge power | `max_charge_power` | W | Diagnostic | Enabled |

**Max charge power** starts enabled. It is the charge limit in watts, it changes rarely, and it tells you why charging is capped. The version sensors and the Bluetooth connection stay disabled by default, like the other rarely used diagnostics. The device page software version stays the discovery firmware number. The EMS application version is the diagnostic sensor. The hardware version shows the boot version, because `Sys.GetInfo` reports no separate hardware revision.

### Energy.GetData sensors

These appear only when the battery answers `Energy.GetData`. The integration reads that method every 5 minutes. Counters arrive in 0.01 kWh and are shown in kWh. A failed read does not make the other entities unavailable. The method reports charge and discharge only. Solar and grid totals stay on the existing `ES.GetStatus` sensors.

| Entity name | Key | Unit | State class | Default |
|---|---|---|---|---|
| Total charge energy | `energy_total_charge` | kWh | `total_increasing` | Enabled |
| Total discharge energy | `energy_total_discharge` | kWh | `total_increasing` | Enabled |
| Daily charge energy | `energy_day_charge` | kWh | `total_increasing` | Disabled |
| Daily discharge energy | `energy_day_discharge` | kWh | `total_increasing` | Disabled |
| Monthly charge energy | `energy_mon_charge` | kWh | `total_increasing` | Disabled |
| Monthly discharge energy | `energy_mon_discharge` | kWh | `total_increasing` | Disabled |

Lifetime totals start enabled and can be used on the Energy dashboard. One 0 or missing lifetime reading is ignored when the previous total is above 0. The same reading is accepted when the next read repeats it. A lower non-zero lifetime total is stored, and Home Assistant treats a large drop on a `total_increasing` sensor as a meter reset. Day and month totals start disabled. They also use `total_increasing`, so a drop when the device counter resets is the reset Home Assistant records. After 3 failed `Energy.GetData` reads while the battery still answers the other polls, day and month sensors become unknown and the lifetime totals keep their last value. The integration keeps retrying with the capability-probe backoff, capped at 1 hour, and the sensors update again after the next successful read. Lifetime totals become unknown after 24 hours without a successful read. A later `Method not found`, `424`, or `425` marks the read unsupported, stops polling it, and makes the Energy.GetData sensors unavailable. A timeout or `-32602` waits for that backoff and does not store a final verdict.

### Err.Get sensors

These appear only when the battery answers `Err.Get`. The integration reads that method every 5 minutes. The Rev 4.0 document lists EMS, BMS, inverter, and MPPT codes and points at an error-code table that it does not include, so each code sensor shows the raw hex value, such as `0x800`. `0`, `0x0`, and an empty value are stored as `0x0`. A list of codes is stored as comma-separated hex values. **Fault** is on when any stored code is greater than zero, except for EMS `0x800` on its own. That bit is the boot self-test of the Ethernet chip: it expects chip version `0x4B`, and batteries with version `0x4A` report it permanently with a working LAN. It stays visible in **EMS error code** and is left out of **Fault** and **Active error count**. A negative code is not a fault. A field that is present but unreadable becomes unknown and is left out of the count, so an old fault cannot keep **Fault** on.

| Entity name | Key | Category | Default |
|---|---|---|---|
| EMS error code | `err_ems` | Diagnostic | Disabled |
| BMS error code | `err_bms` | Diagnostic | Disabled |
| Inverter error code | `err_inv` | Diagnostic | Disabled |
| MPPT error code | `err_mppt` | Diagnostic | Disabled |
| Active error count | `err_active_count` | Diagnostic | Disabled |

The raw code sensors and the count start disabled. They are diagnostic detail, and the document gives no readable meaning for a code. **Fault** starts enabled, because an active fault is the signal an automation needs. **Fault** has no entity category, so it stays on the device page with Battery low. A diagnostic category would hide it with the rarely used readings. After 3 failed `Err.Get` reads while the battery still answers the other polls, these sensors and **Fault** become unknown. The integration keeps retrying with the capability-probe backoff, capped at 1 hour, and the sensors update again after the next successful read. A later `Method not found`, `424`, or `425` marks the read unsupported, stops polling it, and makes these entities unavailable. A timeout or `-32602` waits for that backoff and does not store a final verdict. A reply whose present fields are all unreadable leaves the last stored codes and **Fault** unchanged.

### Time.Get sensor

This appears only when the battery answers `Time.Get`. The integration reads that method every 15 minutes. The Rev 4.0 document sends year, month, day, hour, minute and second, and it has no timezone field, so the clock is treated as Home Assistant local time. **Clock offset** is device time minus Home Assistant time, in seconds. A positive value means the battery clock is ahead.

| Entity name | Key | Unit | Category | Default |
|---|---|---|---|---|
| Clock offset | `clock_offset` | s | Diagnostic | Enabled |

**Clock offset** starts enabled. A drifting clock is useful on the device page, and the read is not on the fast poll. After 3 failed `Time.Get` reads while the battery still answers the other polls, the sensor becomes unknown. The integration keeps retrying with the capability-probe backoff, capped at 1 hour, and the sensor updates again after the next successful read. A later `Method not found`, `424`, or `425` marks the read unsupported, stops polling it, and makes the sensor unavailable. A timeout or `-32602` waits for that backoff and does not store a final verdict.

## Battery low and charging

These two sensors are what Home Assistant's [battery automations](https://www.home-assistant.io/integrations/battery/) look for. **Battery level** (`battery_soc`, device class `battery`, unit %) is the target for **Battery level**, **Battery level changed**, and **Battery level crossed threshold**. There is one device per config entry, so there is no separate aggregate sensor.

| Entity name | Key | Device class | On means | Default |
|---|---|---|---|---|
| Battery low | `battery_low` | `battery` | State of charge is at or under the low level | Enabled |
| Charging | `battery_charging` | `battery_charging` | Battery power is charging past the idle band | Enabled |

**Battery low** is unavailable while the state of charge is unknown. The trip level follows the discharge cutoff when the device has one: depth of discharge is how far below 100% the pack may go, so a depth of discharge of 88 (the device default) stops discharge at 12%, and Battery low turns on at 17%. Devices without that setting use 15%. Either way it stays on until the level rises another 5 percentage points, so a reading that jitters around the line does not flap. Turn **Follow the discharge cutoff** off under [Options](options.md#battery-low) to set a fixed level from 5% to 80%.

**Charging** uses battery power. Positive power is discharging and negative power is charging. It turns on at −50 W or below, so idle noise around 0 W stays off, and it is unavailable while power is unknown.

YAML for these sensors is in [Automations and services](services.md#battery-automations). The same entities drive a Lock Screen progress bar in [Lock Screen and Dynamic Island](live-activities.md).

## Binary sensors

A binary sensor is on or off. **CT connection** shows whether the battery is connected to its CT meter. **Charge permission** and **Discharge permission** show whether the battery currently reports that it is allowed to charge or discharge; they belong to the battery detail group in the warning at the top of this page. **Fault** appears only when the battery answers `Err.Get`. It is on when any reported error code is greater than zero, except for the Ethernet self-test bit (EMS `0x800`, see [Err.Get sensors](#err-get-sensors)). **Fault** has no entity category, so it stays on the device page as the automation signal, the same way Battery low does.

| Entity name | Key | Device class | Default |
|---|---|---|---|
| CT connection | `ct_connection` | connectivity | Disabled |
| Charge permission | `bat_charg_flag` | — | Disabled |
| Discharge permission | `bat_dischrg_flag` | — | Disabled |
| Fault | `fault` | problem | Enabled |

## Select

**Operating mode** shows the battery's current mode and lets you change it from a dashboard or automation. The [glossary](guide/glossary.md#auto-mode-self-consumption) explains each mode.

| Entity name | Key | Options |
|---|---|---|
| Operating mode | `operating_mode` | Auto, AI, Manual, Passive. **UPS** is added only when your model and firmware support it (see below). |

| Availability | UPS on the select |
|---|---|
| Venus A, D, E 3.0 and Venus E mini with firmware 150 or newer | Yes |
| Venus C and Venus E 2.0 (HMG-50), any firmware | No. Firmware 158 accepts a UPS command and `ES.GetMode` then reports Manual, so the option is left out. |
| Venus E mini with a known firmware number below 150 | No (the depth of discharge, Bluetooth and LED controls still appear; UPS does not) |
| Unknown firmware number | No |

> You can pick Auto, AI, and UPS (when listed) directly. Manual and Passive need extra settings, such as a power and a time, so you set them with an action instead (see [Automations and services](services.md)). Venus E mini firmware 301 has no Passive mode, so it is left out of the select and the `Set passive mode` action refuses it. Factory reset is not an operating mode and is not offered here.

**Power version** is a two-position select. It appears only when the battery answers `Sys.GetInfo` and the model top tier is known. The options are **800 W** and that top tier: 1500 W on Venus A, and 2500 W on Venus C, Venus D, Venus E and Venus E 2.0. Venus D uses 2500 W because that is the ceiling the firmware accepts. The select shows the version `Sys.GetInfo` reports. A version the select does not offer reads as unknown. If the model top tier is unknown, the select is left out and the integration logs that once. Venus E mini does not get this control. A failed write raises an error. The write is not retried.

| Entity name | Key | Options | Category | Default |
|---|---|---|---|---|
| Power version | `power_version` | 800 W and the model top tier | Config | Enabled |

## Number (configuration)

**Depth of discharge** sets how far the battery may discharge before it stops ([DoD](guide/glossary.md#depth-of-discharge-dod)). A lower value keeps more charge in reserve.

This control, and the two switches below, only appear on supported firmware. Venus A, D and E 3.0 need firmware 150 or newer. Venus C and Venus E 2.0 (HMG-50) need firmware 158 or newer. Venus E mini needs a known firmware number (no 150 minimum). If the firmware number is unknown, these controls are left out.

| Entity name | Key | Unit | Range | Category | Default |
|---|---|---|---|---|---|
| Depth of discharge | `depth_of_discharge` | % | 30–88, step 1 | Config | Enabled (if supported). On firmware without `Sys.GetInfo`, shows 88 until a value this Home Assistant has written is restored. |

On firmware that answers `Sys.GetInfo` (Open API Rev 4.0, firmware 152 and the capability probe), the number shows the depth of discharge the battery reports, and it is no longer marked assumed. A change made in the Marstek app shows up on the next read, at most 10 minutes later, and right after a write from Home Assistant. On older firmware the battery still cannot report the value. 88 is the firmware default, shown only before this Home Assistant has a saved write. After a write the battery accepts, a reload or a restart restores that value (`RestoreNumber`). That control stays marked assumed.

**Max charge power limit** sets the charge ceiling in watts. It appears only when the battery answers `Sys.GetInfo` and the model top tier is known. The range is 0 W to that top tier, in steps of 1 W. The number shows the limit `Sys.GetInfo` reports, and Home Assistant reads that value again right after a write. Venus E mini does not get this control. A failed write raises an error. The write is not retried.

| Entity name | Key | Unit | Range | Category | Default |
|---|---|---|---|---|---|
| Max charge power limit | `max_charge_power_limit` | W | 0 to the model top tier, step 1 | Config | Enabled |

## Switch (configuration)

Same firmware and model availability as depth of discharge. On firmware that answers `Sys.GetInfo`, each switch shows the state the battery reports. On older firmware the battery cannot report these settings back. Until you set a switch once, it shows `unknown` with an assumed state. Inventing on or off would hide that the battery was never asked. After a write the battery accepts, a reload or a restart restores that on or off state (`RestoreEntity`).

| Entity name | Key | Category | Notes |
|---|---|---|---|
| Bluetooth advertising | `bluetooth_advertising` | Config | On enables advertising; off disables it. |
| Panel LED | `panel_led` | Config | On turns the panel LED on; off turns it off. |

## Button (configuration)

**Sync clock** appears only when the battery answers `Time.Get` and `Time.Set` is allowed. Venus E mini keeps `Time.Set` off. Pressing the button writes Home Assistant local time with `Time.Set`, then reads `Time.Get` again.

| Entity name | Key | Category | Default |
|---|---|---|---|
| Sync clock | `sync_clock` | Config | Enabled |

When **Sync clock at setup** is on, the integration also sets the clock once when it starts or reloads. A failure is only logged. The write is not retried in a loop.

**Restart EMS** appears only when the battery answers `Sys.GetInfo` and `Sys.Reboot` is allowed. Venus E mini keeps `Sys.Reboot` off. Pressing the button sends `Sys.Reboot` with the EMS target (`type` 1) once. The inverter and battery reboots (`type` 2 and 3) are not offered. The battery then drops off while it restarts. Polls that fail in that window keep the last readings, and the entities stay available. Recovery starts after at least one failed poll in that window, or after the window has passed. A successful poll right after the command does not start recovery, so a reboot that begins later does not count those early failures. When recovery starts, the integration probes any Rev 4.0 read that is still unknown and reads the supported values again. A failed command raises an error. The reboot itself is not retried.

| Entity name | Key | Category | Default |
|---|---|---|---|
| Restart EMS | `restart_ems` | Config | Enabled |

**Restart EMS** starts enabled because it is the only Home Assistant control that restarts the EMS, and a press is an explicit action under Configuration.

The integration deliberately offers no control for a factory reset (`Reset.Factory` in the Open API).

## Device grouping

Each battery's entities are grouped under one device. They keep their identity when the battery gets a new IP address, so history and automations keep working.

**Meter input energy** and **Meter output energy** are only created when your battery reports them. You can use them on the [Energy dashboard](energy_dashboard.md).

<details class="details custom-block">
<summary>Technical details</summary>

Meter input/output energy sensors are created only when `EM.GetStatus` (or Rev 3.1 `ES.GetMode` fallback) reports those lifetime totals. They use the same BLE-MAC unique ID pattern as other sensors and are suitable for the Energy Dashboard (`device_class: energy`, `state_class: total_increasing`, native unit `Wh`).

</details>

<img src="screenshots/device-details-venusa.png" alt="Venus A device page in Home Assistant with battery, grid, and four solar input sensors." width="560" />
