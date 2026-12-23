# Marstek Device Open API (Rev 3.1)

Local reference for the Marstek Device Open API **Rev 3.1**, mapped to the behavior this Home Assistant integration actually ships.

Vendor source: [Marstek Device Open API Rev 3.1 PDF](https://static-eu.marstekenergy.com/ems/resource/agreement/MarstekDeviceOpenApi.pdf) (same family also published at [eu.hamedata.com](https://eu.hamedata.com/ems/resource/agreement/MarstekDeviceOpenApi.pdf)). There is no separate HTML API.

> **Rev 4.0 / firmware 152:** Marstek has published [Open API Rev 4.0](https://github.com/MarstekEnergy/ha_marstek/blob/main/docs/Marstek%20Device%20Local%20API%EF%BC%88Rev%204.0%EF%BC%89.md), which adds `Sys.GetInfo`, `Sys.Reboot`, `Time.Get` / `Time.Set`, `Set.MaxChargePower`, `Energy.GetData`, `Err.Get`, and documents `Set.Ver`. Firmware **152** features are being added in phases. This integration currently probes the Rev 4.0 *read* methods after the first refresh, in the background, caches whether each one is supported, and keeps older firmware on the Rev 3.1 path (`-32601`, `424`, or `425` means unsupported). A silent device, or a reply that is neither supported nor unsupported, is retried with backoff and eventually stored as `no_reply`. When the probe says `Sys.GetInfo` is supported, the integration reads it every 10 minutes and again after a DOD, LED, or Bluetooth write, and the matching controls show that read-back. When the probe says `Energy.GetData` is supported, the integration reads it every 5 minutes and converts the 0.01 kWh counters to kWh. When the probe says `Err.Get` is supported, the integration reads it every 5 minutes and shows the raw hex codes. When the probe says `Time.Get` is supported, the integration reads it every 15 minutes and shows the clock offset in seconds. The Rev 4.0 clock has no timezone field, so it is treated as Home Assistant local time. `Time.Set` writes that local time from the **Sync clock** button, and once on setup when **Sync clock at setup** is on. When the probe says `Sys.GetInfo` is supported, the **Restart EMS** button sends `Sys.Reboot` with the EMS target (`type` 1). Inverter and battery reboots are not offered. When the probe says `Sys.GetInfo` is supported, **Max charge power limit** writes `Set.MaxChargePower` and **Power version** writes `Set.Ver` as a watt figure. Both controls follow the `Sys.GetInfo` read-back. `Reset.Factory` and `Wifi.SetConfig` stay without controls.

> **Disclaimer:** The Local API is provided "as is" for local use only. Use at your own risk. Marstek is not liable for any damages, data loss, or legal issues caused by your use of the API. You are responsible for lawful and appropriate use.

> **Vendor PDF warning:** The official PDF is poorly typeset. JSON examples are shuffled across chapters, punctuation and capitalization are inconsistent, and several samples contain errors such as `set_result: ture`. **Field tables and shipped/tested behavior take precedence over malformed examples.** This reference therefore uses Markdown tables for commands, parameters, units, and firmware gates instead of copying those examples.

> **Protocol vs Home Assistant UI:** Chapter 4 of Rev 3.1 documents which *methods a device may accept*. This integration omits unsupported capability-gated entities rather than leaving them permanently unavailable, and it intentionally does **not** expose every documented write (see [Set.Ver and Reset.Factory](#setver-and-resetfactory)). Unknown or unparseable discovery `ver` stays **legacy-safe**: no SYS/UPS writes, and energy scaling only where the firmware profile is known.

---

## I. Preface

This document introduces the Open API for Marstek devices. It is available to device owners and enables integration with third-party systems.

Marstek also offers an official mobile app and cloud services. This Open API is for local LAN control.

---

## II. General Description

Marstek devices communicate with third-party systems over a Local Area Network (LAN). Before using this API:

- The Marstek device must be connected to the home network.
- Open API must be enabled in the Marstek mobile app.

Different models support only a subset of the commands below. Enabling Open API may disable some built-in app features to prevent command conflicts. Model and firmware support is in [Chapter 4](#iv-devices-and-firmware).

### 2.1 Protocol Format

JSON messages over UDP. Commands are queries, configuration writes, or a few special SYS commands.

#### Command format

| Property | Type | Description |
|----------|------|-------------|
| `id` | number or string | Client-chosen request identifier |
| `method` | string | Method name, for example `ES.GetStatus` |
| `params` | object | Method parameters (often includes instance `id`) |

Typical request shape:

| Field | Example |
|-------|---------|
| `id` | `1` |
| `method` | `"ES.GetStatus"` |
| `params.id` | `0` |

#### Device response format

| Property | Type | Description |
|----------|------|-------------|
| `id` | number or string | Echo of the client identifier |
| `src` | string | Source name of the device |
| `result` | object | Present on success |
| `error` | object | Present on failure |

#### Error codes

| Code | Message | Meaning |
|------|---------|---------|
| -32700 | Parse error | Invalid JSON |
| -32600 | Invalid Request | Not a valid request object |
| -32601 | Method not found | Method missing or not available on this firmware |
| -32602 | Invalid params | Invalid method parameters |
| -32603 | Internal error | Internal JSON-RPC error |
| -32000 to -32099 | Server error | Implementation-defined server errors |

Legacy firmware that does not implement SYS or UPS returns **-32601 Method not found** for those writes. That is expected, not a transport failure.

### 2.2 API over UDP

#### 2.2.1 First-time use

1. Power on the device.
2. Bind it in the Marstek app and join Wi-Fi or Ethernet.
3. Enable Open API in the app and set the UDP port. Default is **30000**. The spec recommends **49152–65535**.

The device then accepts UDP commands from the same LAN.

#### 2.2.2 Discovering devices

LAN discovery is a UDP broadcast of `Marstek.GetDevice` with `ble_mac` set to `"0"`.

| Direction | Field | Value |
|-----------|-------|-------|
| Request `method` | `Marstek.GetDevice` | |
| Request `params.ble_mac` | `"0"` | Discover all devices |
| Response `result.device` | string | Model name |
| Response `result.ver` | number | Firmware integer used as the profile gate |
| Response `result.ble_mac` | string | Bluetooth MAC (stable unique ID) |
| Response `result.wifi_mac` | string | Wi-Fi MAC |
| Response `result.wifi_name` | string | SSID |
| Response `result.ip` | string | Current IPv4 address |

The IP can also come from the Marstek app or the router. A static IP is recommended for long-term use.

The spec calls `result.ip` the current address. On Venus E 3.0 firmware 144 and 147 it can stay at the previous DHCP address for hours after a lease change that did not power-cycle the battery, while the device keeps answering from the new address ([#108](https://github.com/taurgis/has-marstek-local-api/issues/108)). `Wifi.GetStatus` `sta_ip` is also documented as the device IP; it was not captured in that stale window, so this integration does not read it to choose a host. The address recorded from a `Marstek.GetDevice` reply is the UDP source address. The payload `ip` is used only when that source is missing or unusable (absent, not a string, blank, or `0.0.0.0`). A config entry whose last poll succeeded is not rewritten to a different address from a scanner discovery. A DHCP lease still updates the host, because that address is the one the device requested.

This integration uses the configured IP at setup. A background scanner repeats broadcast discovery to update the config entry when the IP changes. Entries the broadcast sweep misses (for example across VLANs) get a unicast `Marstek.GetDevice` to the stored IP so firmware `ver` still refreshes. Setup and Reconfigure use that same unicast query. It does **not** discover during coordinator polling.

---

## III. Components

### 3.1 Marstek

Basic product identity. Used for discovery and device info.

| Method | Purpose | Integration use |
|--------|---------|-----------------|
| `Marstek.GetDevice` | Locate devices / read identity | Discovery, scanner, `sw_version` from `ver` |

#### 3.1.1 Marstek.GetDevice

**Params**

| Property | Type | Description |
|----------|------|-------------|
| `ble_mac` | string | `"0"` to discover all; a specific MAC targets one device |

**Result**

| Property | Type | Description |
|----------|------|-------------|
| `device` | string | Device model |
| `ver` | number | Firmware version integer |
| `ble_mac` | string | Bluetooth MAC |
| `wifi_mac` | string | Wi-Fi MAC |
| `wifi_name` | string | Wi-Fi name |
| `ip` | string | Device IP |

---

### 3.2 WiFi

Network diagnostics.

| Method | Purpose | Integration use |
|--------|---------|-----------------|
| `Wifi.GetStatus` | Station IP, RSSI, gateway, DNS | Slow-tier diagnostic sensors; sent only while a Wi-Fi entity is enabled. Method name is case-sensitive: `Wifi.GetStatus` answers, `wifi.GetStatus` does not. |

#### 3.2.1 Wifi.GetStatus

**Params**

| Property | Type | Description |
|----------|------|-------------|
| `id` | number | Instance ID |

**Result**

| Property | Type | Description |
|----------|------|-------------|
| `id` | number | Instance ID |
| `wifi_mac` | string | Wi-Fi MAC |
| `ssid` | string or null | Wi-Fi name |
| `rssi` | number | Signal strength, dBm |
| `sta_ip` | string or null | Device IP |
| `sta_gate` | string or null | Gateway |
| `sta_mask` | string or null | Subnet mask |
| `sta_dns` | string or null | DNS |

---

### 3.3 Bluetooth

Connection status only. Advertising on/off is a **SYS** write (`Ble.Adv`), not this GET.

| Method | Purpose | Integration use |
|--------|---------|-----------------|
| `BLE.GetStatus` | Bluetooth connection state and MAC | Not polled as a dedicated entity source |

#### 3.3.1 BLE.GetStatus

**Params**

| Property | Type | Description |
|----------|------|-------------|
| `id` | number | Instance ID |

**Result**

| Property | Type | Description |
|----------|------|-------------|
| `state` | string | Bluetooth state. Observed values include `connect` and `disconnect`. |
| `ble_mac` | string | Bluetooth MAC |

---

### 3.4 Battery

| Method | Purpose | Integration use |
|--------|---------|-----------------|
| `Bat.GetStatus` | Temperature, remaining/rated capacity, charge/discharge flags | Slow-tier; **disabled by default** because some firmwares reset on this call ([#14](https://github.com/taurgis/has-marstek-local-api/issues/14)) |

The Open API has no state-of-health, cycle-count, or cell-voltage field. `bat_capacity` / `rated_capacity` are the BMS's own remaining and nameplate watt-hours, not a measured faded capacity. The integration estimates usable capacity from `ES.GetStatus` state of charge and battery power only; see [Usable capacity](usable-capacity.md).

#### 3.4.1 Bat.GetStatus

**Params**

| Property | Type | Description |
|----------|------|-------------|
| `id` | number | Instance ID |

**Result**

| Property | Type | Unit | Description |
|----------|------|------|-------------|
| `id` | number | — | Instance ID |
| `soc` | number | % | Battery SoC (PDF type text is inconsistent; devices return a number) |
| `charg_flag` | boolean | — | Charging permission |
| `dischrg_flag` | boolean | — | Discharge permission |
| `bat_temp` | number or null | °C | Battery temperature |
| `bat_capacity` | number or null | Wh | Remaining capacity |
| `rated_capacity` | number or null | Wh | Rated capacity |

---

### 3.5 PV (Venus A/D only)

Rev 3.1 documents PV for **Venus A and Venus D only**. Venus C, Venus E, and Venus E mini do not expose PV. The integration skips `PV.GetStatus` and omits PV entities on non-PV families.

| Method | Purpose | Integration use |
|--------|---------|-----------------|
| `PV.GetStatus` | MPPT power, voltage, current, state | Medium-tier; up to four channels when reported |

#### 3.5.1 PV.GetStatus

**Params**

| Property | Type | Description |
|----------|------|-------------|
| `id` | number | Instance ID |

**Result (single-channel form)**

| Property | Type | Unit | Description |
|----------|------|------|-------------|
| `id` | number | — | Instance ID |
| `pv_power` | number | see [PV power encoding](#pv-power-encoding) | PV charging power |
| `pv_voltage` | number | V | PV voltage |
| `pv_current` | number | A | PV current |
| `PV_state` | number | — | `1` work, `0` standby (capitalization varies in the PDF) |

**Result (multi-channel form observed on Venus A/D)**

| Property | Type | Unit | Description |
|----------|------|------|-------------|
| `pvN_power` | number | see [PV power encoding](#pv-power-encoding) | Channel N power, N = 1–4 |
| `pvN_voltage` | number | V | Channel N voltage |
| `pvN_current` | number | A | Channel N current |
| `pvN_state` | number | — | Channel N work/standby |

##### PV power encoding

The PDF labels PV power as watts. Observed firmware does not always do that.

| Profile | Channel 1 on the wire | Other channels | Home Assistant |
|---------|----------------------|----------------|----------------|
| Venus A/D 148 or older (incl. `148.3`) | Deciwatts (divide by 10 → W) | Watts | W |
| Venus A 149 | Deciwatts (divide by 10 → W) | Watts | W |
| Venus A/D `ver >= 150` (incl. `150.9`) | Deciwatts (divide by 10 → W) | Watts | W |

The PDF labels PV power as watts. Observed firmware through **150.9** still encodes channel 1 as deciwatts ([#57](https://github.com/taurgis/has-marstek-local-api/issues/57)). The mock device encodes physical watts according to the selected profile. The parser always stores **W**.

---

### 3.6 ES (Energy System)

| Method | Purpose | Integration use |
|--------|---------|-----------------|
| `ES.GetStatus` | SoC, power, lifetime energy | Fast-tier sensors |
| `ES.SetMode` | Set Auto / AI / Manual / Passive / UPS | Operating-mode select, services, device actions |
| `ES.GetMode` | Current mode plus optional CT/power/energy fallbacks | Fast-tier; extra CT fields fill gaps only — no duplicate phase-power entities |

#### 3.6.1 ES.GetStatus

**Params**

| Property | Type | Description |
|----------|------|-------------|
| `id` | number or null | Instance ID |

**Result — units are per field, not a blanket energy conversion**

| Property | Type | Wire unit (Rev 3.1 table / observed) | Home Assistant |
|----------|------|--------------------------------------|----------------|
| `id` | number or null | — | — |
| `bat_soc` | number or null | % | % |
| `bat_cap` | number or null | Wh | Wh |
| `pv_power` | number or null | W | W |
| `ongrid_power` | number or null | W | W |
| `offgrid_power` | number or null | W | W |
| `bat_power` | number or null | W | W (often omitted on Venus E 3.0 / firmware 150; integration falls back to `pv_power - ongrid_power - offgrid_power`, the EPS socket load) |
| `total_pv_energy` | number or null | **0.01 kWh** on Venus A `ver >= 149` and known families at `ver >= 150` (Rev 3.1 PDF unit); **Wh** on Venus A 148 or older | Wh (`raw × 10` when the profile uses 0.01 kWh) |
| `total_grid_output_energy` | number or null | **Wh** | Wh (never scaled with PV energy) |
| `total_grid_input_energy` | number or null | **Wh** | Wh (never scaled with PV energy) |
| `total_load_energy` | number or null | **Wh** | Wh |

Issue [#35](https://github.com/taurgis/has-marstek-local-api/issues/35) is the Venus A firmware 149 evidence that solar totals were stored about 10× too low when the 0.01 kWh wire unit was treated as Wh.

Unknown firmware does not invent PV energy scaling.

#### 3.6.2 ES.SetMode

**Params**

| Property | Type | Description |
|----------|------|-------------|
| `id` | number | Instance ID |
| `config` | object | Mode payload |

**`config`**

| Property | Type | Description |
|----------|------|-------------|
| `mode` | string | `"Auto"`, `"AI"`, `"Manual"`, `"Passive"`, `"UPS"` (PDF also writes `"Ups"`; this integration sends `"UPS"`) |
| `auto_cfg` | object | Auto: `enable` `1` |
| `ai_cfg` | object | AI: `enable` `1` |
| `manual_cfg` | object | One schedule slot |
| `passive_cfg` | object | Power and countdown |
| `ups_cfg` | object | UPS: `enable` `1` |

**`manual_cfg`**

| Property | Type | Description |
|----------|------|-------------|
| `time_num` | number | Slot index. **Venus A/C/D/E: 0–9. Venus E mini: 0–5.** Exact family matching matters; Venus E mini must not inherit Venus E slot counts by substring. |
| `start_time` | string | `HH:MM` |
| `end_time` | string | `HH:MM` |
| `week_set` | number | Bitmask, low 7 bits. `1` = Monday … `127` = all days |
| `power` | number | W. Venus A/C/D/E: signed (negative charge / positive discharge). **Venus E mini:** non-negative magnitude; direction is `manual_set`. |
| `enable` | number | `1` on, `0` off |
| `manual_set` | number | **Venus E mini only.** Rev 3.1: `0` disable, `1` enable charge, `2` enable discharge, `3` auto. This integration derives 0/1/2 from the signed Home Assistant `power` and omits the field on other families. Enabled 0 W sends `1` (charge), not `3` (auto), until a real device confirms auto. The official Manual example includes `"manual_set": 1` with `"power": 100`. |

**`passive_cfg`**

| Property | Type | Description |
|----------|------|-------------|
| `power` | number | W |
| `cd_time` | number | Countdown seconds |

**VNSEM-0 firmware 301 (issue [#104](https://github.com/taurgis/has-marstek-local-api/issues/104), device report).** A Manual write that omitted `manual_set` (the six shared `manual_cfg` fields only) was answered `set_result: true`. The Marstek app showed that slot's time, weekday and enable, and the power as `---` for a positive, negative and zero `power`. This integration now sends `manual_set` for Venus E mini with a non-negative `power` magnitude. Whether that combination stores a numeric power is unconfirmed. A Passive write using the `passive_cfg` fields above (`power` 0, `cd_time` 60, both numbers) was answered:

```json
{"id":0,"error":{"code":-32700,"message":"Parse error","data":401}}
```

The JSON-RPC id is 0, not the request id. The Rev 3.1 PDF error example also uses `id` 0, so that echo is documented behaviour. [JSON-RPC 2.0](https://www.jsonrpc.org/specification) says a parse error whose id cannot be read must use null; this reply uses 0. This integration attributes that one-shot error to the in-flight write so the user sees the parse error. What `data` 401 means, and which JSON the official app sends for a slot whose power is a number, are not in any capture we have. Passive `passive_cfg` is only `power` and `cd_time` in Rev 3.1; this integration does not invent extra Passive fields.

**`ups_cfg`**

| Property | Type | Description |
|----------|------|-------------|
| `enable` | number | `1` enable UPS. Selecting another mode disables it. |

**Result**

| Property | Type | Description |
|----------|------|-------------|
| `id` | number | Instance ID |
| `set_result` | boolean | Success / failure (PDF examples misspell this as `ture`) |

UPS is an ES mode, not a SYS command. This integration offers UPS on the operating-mode **select** when `supports_ups` is true (ES-capable family and `ver >= 150`, including Venus E mini). Auto, AI, and UPS are selectable directly. Manual and Passive still require parameterized services so empty defaults are never applied.

#### 3.6.3 ES.GetMode

**Params**

| Property | Type | Description |
|----------|------|-------------|
| `id` | number or null | Instance ID. Polling prefers `0` and falls back to `1` only when `0` times out or returns a JSON-RPC error. |

**Result**

| Property | Type | Unit | Description |
|----------|------|------|-------------|
| `id` | number or null | — | Instance ID |
| `mode` | string, integer, or null | — | String names `Auto`, `AI`, `Manual`, `Passive`, `UPS` **or** integers `0–4` (`0` Auto … `4` UPS). Reads accept both. `ES.SetMode` still sends the string names. |
| `ongrid_power` | number or null | W | Grid-tied power |
| `offgrid_power` | number or null | W | Off-grid power |
| `bat_soc` | number or null | % | SoC |
| `ct_state` | number or null | — | `0` disconnected, `1` connected (Auto/AI note in PDF) |
| `a_power` / `b_power` / `c_power` | number or null | W | Phase power (Auto/AI note in PDF) |
| `total_power` | number or null | W | CT total power |
| `input_energy` | number or null | **0.1 Wh** from Control generation 148 (`× 0.1` → Wh); unscaled on older builds | Cumulative input energy |
| `output_energy` | number or null | **0.1 Wh** from Control generation 148 | Cumulative output energy |

`ES.GetMode` does **not** return `passive_cfg`. The integration stores the last Passive settings locally.

Some published Open API samples and some devices disagree on whether `mode` is a string or an integer, and whether `params.id` is `0` or `1`. **This integration prefers its own contract:** `ES.SetMode` sends string names, `ES.GetMode` is requested with `id=0` first, and battery power comes from `ES.GetStatus` (`bat_power`, never `abs(ongrid_power)`). Integer `mode` values and `id=1` are accepted on **read/fallback** only.

Venus E 3.0 firmware **150** answers both `id=0` and `id=1` with the string mode name (`"Auto"`, not `0`). It also includes the Rev 3.1 CT/power/energy keys, but those values can be zeros / `ct_state=0` while `EM.GetStatus` reports a live CT. This integration uses GetMode CT and phase power only to fill empty coordinator keys. Meter energy of 0 Wh on both directions, and any zero meter energy while `ct_state` is 0, is not copied: firmware 150 reports those zeros while `EM.GetStatus` holds the real cumulative totals ([#128](https://github.com/taurgis/has-marstek-local-api/issues/128)). Non-zero GetMode energy can still fill a gap. Current and last-known `EM.GetStatus` values always win. Phase-power sensors are not duplicated.

---

### 3.7 EM (Energy Meter / CT)

| Method | Purpose | Integration use |
|--------|---------|-----------------|
| `EM.GetStatus` | CT connection, phase power, lifetime meter energy | Fast-tier; meter energy sensors exist only when those fields are present |

#### 3.7.1 EM.GetStatus

**Params**

| Property | Type | Description |
|----------|------|-------------|
| `id` | number or null | Instance ID |

**Result**

| Property | Type | Wire unit | Home Assistant |
|----------|------|-----------|----------------|
| `id` | number or null | — | — |
| `ct_state` | number or null | `0` / `1` | CT binary sensor |
| `a_power` / `b_power` / `c_power` | number or null | W | W |
| `total_power` | number or null | W | W |
| `input_energy` | number or null | **0.1 Wh** from Control generation 148, when `EM.GetStatus` is served | Wh (`raw × 0.1`) |
| `output_energy` | number or null | **0.1 Wh** from Control generation 148 | Wh (`raw × 0.1`) |

The integration creates EM lifetime energy sensors when the payload reports those fields. It applies the 0.1 Wh scale from Control generation 148 on firmware that serves `EM.GetStatus` (issue #174). Older generations leave a present value unscaled. The Rev 3.1 wire table only labeled this unit at `ver >= 150`; that gate remains for SYS and UPS, not for the meter scale.

---

### 3.8 SYS

Rev 3.1 adds system writes. **No GET methods are documented for DOD, Bluetooth advertising, or LED state.** On firmware that does not answer Rev 4.0 `Sys.GetInfo`, this integration does not invent reads and restores the last successful write (DOD defaults to **88** when nothing valid was restored; BLE/LED stay `unknown` until set). Firmware that answers `Sys.GetInfo` reports `dod`, `ble_adv_en` and `led_state`, and those controls follow the read.

| Method | Params | Semantics | HA UI |
|--------|--------|-----------|-------|
| `DOD.SET` | `value` integer **30–88**, default **88** | Depth of discharge | Number entity when SYS is supported |
| `Ble.Adv` | `enable`: **`1` enable advertising**, **`0` disable** (firmware; the PDF says the reverse) | The PDF table lists `0` enable / `1` disable, but VNSE3-0 150 and VNSA-0 150 send `AT+QBLEADVSTART` for `1` and `AT+QBLEADVSTOP` for `0` | Switch (on = advertising) |
| `Led.Ctrl` | `state`: **`1` on**, **`0` off** | Panel LED | Switch |
| `Set.Ver` | `version` | Charge/discharge power version. The select sends 800 W or the model top tier. | Select when `Sys.GetInfo` is supported and the top tier is known |
| `Reset.Factory` | `type` `1` clear totals, `2` keep totals (PDF wording) | Factory reset | **Not exposed** |

SYS writes pause coordinator polling like other controls.

#### 3.8.1 DOD.SET

| Property | Type | Description |
|----------|------|-------------|
| `value` | number | DOD 30–88. Device default 88 |

Result: `set_result` boolean.

#### 3.8.2 Ble.Adv

| Property | Type | Description |
|----------|------|-------------|
| `enable` | number | `1` enable Bluetooth advertising; `0` disable. The PDF documents the reverse; the firmware behaviour above wins. |

Result: `set_result` boolean.

#### 3.8.3 Led.Ctrl

| Property | Type | Description |
|----------|------|-------------|
| `state` | number | `1` panel LED on; `0` off |

Result: `set_result` boolean.

#### Set.Ver and Reset.Factory

`Set.Ver` is offered as the **Power version** select when `Sys.GetInfo` is supported and the model top tier is known. The select sends 800 W or that top tier. `Sys.GetInfo` reports the active version as a code, and the select maps that code to watts.

`Reset.Factory` stays unexposed. It is destructive, and this integration does not offer it as an entity, a service, or a recommended action.

---

## IV. Devices and firmware

Exact family matching matters. **Venus E mini is not Venus E.**

### 4.1 Vendor-documented protocol support (Rev 3.1 chapter 4)

| Component | Venus C / Venus E | Venus A / Venus D | Venus E mini |
|-----------|-------------------|-------------------|--------------|
| Marstek | yes | yes | yes |
| WiFi | yes | yes | yes |
| Bluetooth | yes | yes | yes |
| Battery | yes | yes | yes |
| PV | **no** | **yes** | **no** |
| ES | yes | yes | yes |
| EM | yes | yes | yes |
| SYS DOD / BLE / LED | firmware **`ver >= 150`** | firmware **`ver >= 150`** | SYS subset **without** the 150 gate |
| UPS (`ES.SetMode`) | firmware that implements it (`ver >= 150` in this integration) | same | same (`ver >= 150`; unknown `ver` → no UPS) |

Venus **E 2.0 is supported experimentally**. Setup asks for confirmation and then creates a repair you can ignore. It is the same HMG-50 profile as Venus C, not Venus E 3.0.

Observed HMG-50 Control **153/155/156** can GetDevice as `VenusC` (issue #60) or
`VenusE`. Those images have **no** Open API SYS methods and **no** UPS.
Control **158** and **158.1** (`ver` 1581) add `DOD.SET`, `Led.Ctrl` and
`Ble.Adv`. `ES.SetMode` with `ups_cfg` returns success and `ES.GetMode` then
reports `Manual`, so this integration does not offer UPS on HMG-50.
`EM.GetStatus` is a server method from **155**. The PDF row above remains the
vendor chapter-4 matrix; shipped profile behavior is in 4.2.

Discovery `device` strings may be display names (`VenusA 3.0`, `Venus D`, `VenusE 3.0`) **or** vendor SKUs (`VNSA-0`, `VNSD-0`, `VNSE3-0`, and `VNSEM-0` for the Venus E mini, which reports `ver` `301`, [#86](https://github.com/taurgis/has-marstek-local-api/issues/86)). Both map to the same families. Venus E 2.x is **HMG-50**: Open API GetDevice reports `device: "VenusE"` (not `VenusE 3.0`). Bare `VenusE`, `HMG-50`, and `VNSE2` are Venus E 2.0. They are not treated as Venus E 3.0.

### 4.2 Integration firmware-profile behavior (shipped)

Inputs: device family + integer discovery `ver`. App labels such as `148.3` and `150.9` use the leading integer (`148`, `150`). Unknown/unparseable `ver` is legacy-safe.

| Family | `ver` | PV | SYS DOD/BLE/LED | UPS | Manual slots | PV energy | PV ch1 power | EM energy scale |
|--------|-------|----|-----------------|-----|--------------|-----------|--------------|-----------------|
| Venus A | unknown | yes | no | no | 0–9 | unscaled (legacy-safe) | deciwatt → W | none |
| Venus A | <= 147 | yes | no | no | 0–9 | unscaled Wh | deciwatt → W | none |
| Venus A | 148 | yes | no | no | 0–9 | unscaled Wh | deciwatt → W | 0.1 Wh → Wh |
| Venus A | 149 | yes | no | no | 0–9 | 0.01 kWh → Wh (`×10`) | deciwatt → W | 0.1 Wh → Wh |
| Venus A | >= 150 | yes | yes | yes | 0–9 | 0.01 kWh → Wh | deciwatt → W | 0.1 Wh → Wh |
| Venus D | < 148 or unknown | yes | no | no | 0–9 | unscaled unless profile says otherwise | deciwatt → W | none |
| Venus D | 148 | yes | no | no | 0–9 | unscaled Wh | deciwatt → W | 0.1 Wh → Wh |
| Venus D | 149 | yes | no | no | 0–9 | 0.01 kWh → Wh | deciwatt → W | 0.1 Wh → Wh |
| Venus D | >= 150 | yes | yes | yes | 0–9 | 0.01 kWh → Wh | deciwatt → W | 0.1 Wh → Wh |
| Venus C | 153 (HMG-50) | no | no | no | 0–9 | n/a | n/a | no (`EM.GetStatus` is not a server method) |
| Venus C | 155 | no | no | no | 0–9 | n/a | n/a | 0.1 Wh → Wh |
| Venus C | 156 | no | no | no | 0–9 | n/a | n/a | 0.1 Wh → Wh (Open API stable) |
| Venus C / Venus E 2.0 | >= 158 | no | yes | no | 0–9 | n/a | n/a | 0.1 Wh → Wh (`ver` 1581 is generation 158; UPS stays off) |
| Venus E 2.0 | < 158 or unknown | no | no | no | 0–9 | n/a | n/a | same EM rule as Venus C on that generation |
| Venus E | < 148 or unknown | no | no | no | 0–9 | n/a (no PV) | n/a | none |
| Venus E | 148–149 | no | no | no | 0–9 | n/a | n/a | 0.1 Wh → Wh |
| Venus E | >= 150 | no | yes | yes | 0–9 | n/a | n/a | 0.1 Wh → Wh |
| Venus E mini | known integer, `< 148` | no | **yes** (no 150 gate) | no | **0–5** | n/a | n/a | none |
| Venus E mini | 148–149 | no | **yes** | no | **0–5** | n/a | n/a | 0.1 Wh → Wh |
| Venus E mini | >= 150 | no | yes | yes | **0–5** | n/a | n/a | 0.1 Wh → Wh |
| Unknown family | any | no | no | no | 0–9 | no invented scaling | deciwatt fallback unused without PV | no |

When setup, the scanner, or Reconfigure sees a `ver` or model change that unlocks or removes setup-time capabilities, the config entry reloads so entities are created or omitted. Cosmetic metadata updates do not reload.

### 4.3 Observed Venus E 3.0 firmware 150 (LAN read, 2026-09-15)

Live GET-only capture against a `VenusE 3.0` with discovery `ver` **150**. UDP timeouts on Wi-Fi are common; retries eventually returned a JSON-RPC result or error for every method below. Identifiers (MAC, SSID, IP) are omitted here.

Firmware profile this integration applies: family **Venus E**, no PV, SYS DOD/BLE/LED **yes**, UPS **yes**, manual slots **0–9**, EM energy scale **0.1 Wh → Wh**.

| Method | `params.id` | Observed |
|--------|-------------|----------|
| `Marstek.GetDevice` | — | `device`: `"VenusE 3.0"`; `ver`: `150` (integer). Display name, not SKU `VNSE3-0`. |
| `ES.GetMode` | `0` (preferred) | `mode`: `"Auto"` (string). Also `ongrid_power`, `offgrid_power`, `bat_soc`, plus Rev 3.1 `ct_state` / phase power / `input_energy` / `output_energy`. CT/power/energy were **zeros** (`ct_state=0`) at the same time `EM.GetStatus` showed a connected CT. |
| `ES.GetMode` | `1` (fallback) | Same payload shape; `result.id` echoes `1`. First attempt timed out; a retry succeeded. |
| `ES.GetStatus` | `0` | `bat_soc`, `bat_cap` (5120 Wh), `pv_power` (0), `ongrid_power`, `offgrid_power`, lifetime energy fields. **`bat_power` omitted.** `total_pv_energy` / `total_load_energy` present as `0`. Grid totals in **Wh** (not 0.01 kWh). |
| `EM.GetStatus` | `0` | Live CT: `ct_state=1`, `a_power` / `total_power` non-zero, `b_power` / `c_power` 0. `input_energy` and `output_energy` present as `0` (scaled `× 0.1` → 0 Wh). |
| `Wifi.GetStatus` | `0` | Full station fields including `wifi_mac`, `ssid`, `rssi`, `sta_ip`, `sta_gate`, `sta_mask`, `sta_dns`. Lowercase `wifi.GetStatus` did not answer. |
| `BLE.GetStatus` | `0` | `state`: `"disconnect"`; `ble_mac` present. Slow / flaky on Wi-Fi; not polled by this integration. |
| `Bat.GetStatus` | `0` | `soc` number, `charg_flag` / `dischrg_flag` booleans, `bat_temp` °C, `bat_capacity` / `rated_capacity` Wh. |
| `PV.GetStatus` | `0` | JSON-RPC **`-32601 Method not found`**. Error object may include an extra integer `data` field (observed `424`). Matches chapter 4 (no PV on Venus E). This integration does not send `PV.GetStatus` for Venus E. |

`ES.GetStatus` still reports `pv_power` / `total_pv_energy` as zero on this non-PV family; those keys are not treated as a PV array.

The Docker mock `mock-marstek-2` (`172.28.0.25`, `--ver 150`) reproduces this wire shape. `mock-marstek` (`172.28.0.20`, `--ver 145`) stays on the older Venus E profile. `mock-marstek-6` (`172.28.0.26`, `--device VenusC --ver 153`) covers issue #60: HMG-50 reporting VenusC, no SYS/UPS, no EM server, omitted `result` MACs. Venus A energy encodings are the Docker pair `mock-marstek-3` (`172.28.0.22`, `--device VenusA --ver 148`, solar Wh, PV1 deciwatts) and `mock-marstek-5` (`172.28.0.24`, `--device VenusA --ver 149`, solar 0.01 kWh with channel-1 still deciwatts). `mock-marstek-7` (`172.28.0.27:30004`, `--device VenusA --ver 150`) is firmware **150.9** from [#57](https://github.com/taurgis/has-marstek-local-api/issues/57): scaled solar, PV1 still deciwatts, SYS/UPS. `mock-marstek-8` (`172.28.0.28`, `--device "Venus E mini" --ver 145`) is SYS without the 150 gate and slots 0–5. `mock-marstek-9` (`172.28.0.29`, `--device VenusE --ver 153`) is Venus E 2.0 / HMG-50 (GetDevice `VenusE`; setup confirms it and shows the experimental warning). Additional archived Control images occupy `172.28.0.30`–`172.28.0.46`.

---

## V. Change logs

- **2025-08-09** Vendor PDF: Version number Rev 1.0 (historical).
- **2026-09-10** Vendor PDF metadata: Open API **Rev 3.1** (SYS, UPS, Venus E mini, field-specific energy units). Local reference updated to match that revision and the shipped firmware-profile integration.
- **2026-09-15** Reads accept integer `ES.GetMode` values `0–4` and fall back to instance id `1` when `id=0` fails. Writes, battery-power math, BLE-MAC unique IDs, and the `id=0` default stay this integration's contract. Vendor SKUs `VNSA-0` / `VNSD-0` / `VNSE3-0` map onto existing Venus families.
- **2026-09-15** Venus E 3.0 firmware 150 LAN capture: string `ES.GetMode` names, omitted `ES.GetStatus` `bat_power`, GetMode CT zeros vs live `EM.GetStatus`, `PV.GetStatus` `-32601`, case-sensitive `Wifi.GetStatus`. GetMode CT/energy fills empty keys only so Wi-Fi timeouts do not clobber last-known meter readings.
- **2026-09-18** Venus A Docker mocks: firmware **148** (solar Wh, channel-1 deciwatts; 148 or older) beside firmware **149** (solar 0.01 kWh, channel-1 still deciwatts). App firmware labels such as `148.3` use the leading Open API integer.
- **2026-09-19** Docker mocks: Venus A firmware **150** / **150.9** (SYS/UPS, scaled solar, PV1 deciwatts) and Venus E mini firmware **145** (SYS without the 150 gate, slots 0–5). Venus C **153** GetDevice omits result MAC fields (issue #60). Venus A **147** GetMode CT zeros and legacy EM energy keys match GitHub issue logs. Venus E 2.0 / HMG-50 **153** (`172.28.0.29`, GetDevice `VenusE`) is present so discovery cannot treat it as Venus E 3.x.
- **2026-09-19** Community Control firmware matrix: Venus C 153/155/156 follow HMG-50 (no SYS/UPS; EM server from 155; Open API stable at 156). Docker mocks cover every archived VNSE3-0 / VNSA-0 / VNSD-0 / HMG-50 Control `ver`. `VenusE Pro` 1508 stays an unknown family.
- **2026-10-16** VNSEM-0 firmware 301 report ([#104](https://github.com/taurgis/has-marstek-local-api/issues/104)): Manual `ES.SetMode` is acknowledged while the app shows slot power as `---`; Passive comes back as `Parse error` data 401 with JSON-RPC id 0. Not a capture of a working app command.
- **2026-10-16** Venus E mini Manual writes include Rev 3.1 `manual_set` and a non-negative `power` magnitude (HA services stay signed). The six-field payload that left slot power as `---` on VNSEM-0 301 omitted `manual_set`. Whether `manual_set` plus a positive magnitude stores a number is unconfirmed. Enabled 0 W sends `manual_set` 1, not auto (3). Passive is unchanged.
- **2026-12-23** Noted Open API **Rev 4.0**. Firmware **152** features are being added; this revision only probes and caches `Sys.GetInfo`, `Energy.GetData`, `Err.Get`, and `Time.Get`.
- **2026-12-23** `Sys.GetInfo` read-back: when the cached verdict is supported, poll every 10 minutes and after DOD, LED, and Bluetooth writes. Older firmware keeps the assumed SYS state.
- **2026-12-23** `Energy.GetData`: when the cached verdict is supported, poll every 5 minutes. Lifetime, day, and month charge and discharge are kWh `total_increasing` sensors. Day and month totals start disabled.
- **2026-12-23** `Err.Get`: when the cached verdict is supported, poll every 5 minutes. Fault starts enabled. Raw hex code sensors start disabled. The Rev 4.0 document does not include the error-code table, so codes stay raw.
- **2026-12-23** `Time.Get` / `Time.Set`: when the cached verdict is supported, poll every 15 minutes. Clock offset starts enabled. Sync clock is a config button. Setup sync is on by default and runs once.
- **2026-12-23** `Sys.Reboot`: when `Sys.GetInfo` is supported, Restart EMS sends the EMS target once. Poll failures during the expected reboot keep the last readings. Inverter and battery reboots stay unexposed.
- **2026-12-23** `Set.MaxChargePower` and `Set.Ver`: when `Sys.GetInfo` is supported, Max charge power limit and Power version write those methods once and read the new values back. Factory reset stays unexposed.
