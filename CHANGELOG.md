# Changelog

## 1.16.0

### Minor Changes

- 5cdab74: Probe Marstek Open API Rev 4.0 read methods after setup and cache which ones the device supports.
- 265226b: Read depth of discharge, the panel LED, and Bluetooth advertising back from Sys.GetInfo when the battery supports it. Add diagnostic version and Bluetooth sensors, disabled by default, and a Max charge power sensor that starts enabled.
- 27d330d: Add Energy.GetData charge and discharge sensors in kWh when the battery supports that read. Lifetime, day, and month totals use total_increasing. Lifetime totals start enabled. Day and month totals start disabled.
- 8375deb: Add a Fault sensor and raw Err.Get code sensors when the battery supports that read. Fault starts enabled. The raw code sensors start disabled.
- 2893009: Add a clock offset sensor and a Sync clock button when the battery supports Time.Get and Time.Set. Setup can set the clock once. Fault ignores negative codes and unreadable fields.
- 7e649c3: Add a Restart EMS button when the battery supports Sys.GetInfo. The button sends the EMS reboot once and keeps the last readings while the battery restarts. Clock offset, Err.Get, and Time.Set validation follow the phase 5 review.
- 1910386: Add Max charge power limit and Power version controls when the battery supports Sys.GetInfo. The number follows the charge limit the battery reports, and the select offers 800 W and the model top tier. EMS reboot recovery now waits for a failed poll or the end of the reboot window.

### Patch Changes

- 940ec63: Add screenshots of the combined overview on the battery fleet card.

## 1.15.0

### Minor Changes

- 10fae39: Add a combined usable, stored, room-left, and net-power overview to the battery fleet card for two or more batteries, hide that summary when only one battery is set up, and keep a missing charge level out of the combined state of charge.

### Patch Changes

- 9e09fda: Fix device actions with a mistyped type running as "stop": an unknown type, an unknown option or a negative power is now rejected when the automation is checked.

## 1.14.0

### Minor Changes

- 28c59b3: Add French translations for the integration.

### Patch Changes

- 68f93ec: Add a Buy Me a Coffee link in the README, the docs navbar, and GitHub funding.

## 1.13.5

### Patch Changes

- 2d95533: Add a guide, with screenshots, for building a live battery dashboard from Home Assistant's built-in cards.
- 6f2b35b: Fix meter input and output energy reading 10 times too high on firmware 148, including Venus E 3.0. Energy Dashboard history from before this fix stays too high, and the first corrected reading can show up as a spike; adjust it under Developer tools > Statistics.

## 1.13.4

### Patch Changes

- 0aecfea: Add the Marstek brand icon so Home Assistant shows the integration icon from the local brand folder.

## 1.13.3

### Patch Changes

- cb2d3c8: Allow every polling interval to be set as low as 5 seconds.
- febbb9c: Document Companion Live Activity automations for charge progress and a discharge session, and note that each entity ID and the phone's notify.mobile_app action are copied from the UI.

## 1.13.2

### Patch Changes

- b40eb98: Correct the Venus E 2.0 note: the battery can be added as experimental after confirmation, and fix documentation links that did not resolve.
- e80c736: Fix standby draw so it shows the usual idle reading at the plug instead of an average that includes wake pulses and short charges.
- 049d707: Clarify connection errors, polling options, and schedule slots, reject invalid times and out-of-range action power as validation errors, and keep API success-rate counters out of history.

## 1.13.1

### Patch Changes

- 925f408: Fix the integration failing to load on Home Assistant 2025.10 through 2026.7 by importing Home Assistant symbols from their public packages.

## 1.13.0

### Minor Changes

- 0db1b43: Add Battery low and Charging sensors so Home Assistant battery automations can target a Marstek battery.
- 10d37b4: Add depth of discharge, the panel LED and Bluetooth advertising on Venus C firmware 158 and 158.1, and add Venus E 2.0 with an experimental-support warning. Every add path asks you to confirm first. Ignoring that warning stays ignored across a reload and a restart.

## 1.12.0

### Minor Changes

- f08b499: Add the reasons behind the usable-capacity confidence to the sensor (`confidence_limits`, `run_scatter_pct`, `windows_used`) and the card footer, and lower the confidence when runs disagree, come from one direction only, ran at very different charge and discharge power, were mostly solar-charged, or the charge level drifts.
- f08b499: Add the estimation method and each week's nameplate to the weekly capacity CSV download.

### Patch Changes

- 6c91ddc: Change the battery health card's Restarts tab to show eight rows a page with Newer and Older buttons, like the Runs tab, so the card keeps its height on a dashboard instead of growing with each "Show more" press.
- f08b499: Change the battery health card to keep the band on Measuring until charge and discharge runs both back the estimate, label a one-direction figure as a first estimate with progress per direction, show Uncertain under large counting drift or run scatter, show no band without a rating, and show a faded part only when it exceeds the run scatter.
- f08b499: Fix the counting-drift figure leaving out a correction the card still named, and replace drift figures above 30% with a plain warning.
- f08b499: Fix the fleet card's totals and capacity share not saying when some batteries are still measuring, and compare round trips only between batteries of the same model with at least a 5-point gap.
- f08b499: Fix full charges going uncounted when polls were lost on the way to 100%, keep a brief Home Assistant restart from leaving them unchecked, show how many of them could be checked, and warn when a battery has not been fully charged since tracking began.
- f08b499: Fix the implied round-trip efficiency appearing after a single charge and discharge run; it now needs three runs in each direction, and the card hides values outside 50 to 100%.
- f08b499: Fix an added expansion module reading as a worn battery for weeks: a nameplate change of more than 10% now starts a new usable-capacity series, and a new nameplate counts only after three polls in a row report it.
- f08b499: Fix the battery health card overstating time to empty and understating time to full by leaving out the conversion loss between the battery and the AC side and the unit's own draw.
- f08b499: Fix state-of-charge glitches of one or two polls, small spikes, and steps over poll gaps longer than two minutes being recorded as charge-level corrections and inflating the counting-drift figure.
- f08b499: Fix the capacity trend comparing weeks calculated with a different method or for a different nameplate, which could hide real fade or report a change that did not happen.
- f08b499: Fix the battery health docs on self-consumption, counting drift and the 0.93 conversion factor, and document the confidence checks, the nameplate reset and the glitch filter.
- b66af3b: Fix documentation claims that did not match the integration, including option labels and defaults, which sensors each model gets, the reset-prone firmware list, and retake the options and device page screenshots on integration 1.11.0.
- 005ba6f: Add documentation answers on Modbus, zero grid import, peak shaving and energy statistics after firmware updates, and correct the Venus E mini notes.
- e7eb1b3: Improve the documentation site on phones with larger menu text, 44 px navigation tap targets, readable tables, and screenshots that open full size when tapped.
- 2af654f: Rewrite the documentation in plain language for non-technical readers, with technical detail moved into collapsible sections.
- 0103e58: Add a documentation website at marstek.rhino-inquisitor.com with a beginner's getting started guide, a supported devices check, limitations, a FAQ, a glossary, and a comparison with other Marstek integrations, and point the integration's Documentation link there.
- 3c7f04f: Fix docs that listed depth of discharge, LED, Bluetooth and UPS controls for Venus C, and list the full set of firmware treated as reset-prone.
- d596476: Fix the automation and logger YAML examples in the docs, which were indented with tabs and failed when pasted into Home Assistant, and correct doc claims about the mode dropdown, Venus E mini controls, and HMG-50 retransmits.
- 3c7f04f: Fix the Energy dashboard guide, which put the battery's own "Total grid input/output energy" counters on the grid rows; they belong under Home battery storage.
- 005ba6f: Fix diagnostics downloads that included the battery's Wi-Fi network name, IP address, gateway, subnet mask and DNS server.

## 1.11.0

### Minor Changes

- 7c7fbba: Add a Corrections tab to the battery health card that charts and lists each charge-level correction with its kind and signed size, the 30-day counts, the last full charge and what the counting drift means for the runs, with a short explanation behind a disclosure.

### Patch Changes

- 8ff1439: Fix the charge-level correction insight naming the start of the 15-point check (often 85%) as where the correction began; it now says the correction happened on reaching 100%.
- 87245a5: Add a documentation page that explains, in plain language with technical notes, every way a battery can drop offline: dropouts, brief network resets, full restarts, a switched-off Local API and factory resets.
- c6e78f7: Fix the Battery health page jumping up the screen when readings refresh or when you switch tabs, run filters, or pages while scrolled down.
- Change the Restarts tab to list a brief network reset (the battery dropping off the network for a few seconds and running its start-up check without restarting) separately, with a plain explanation, instead of counting it as a restart.
- d50717e: Fix charge-level corrections being missed on slow solar charges, counted twice after a mid-range jump, or reported as holds on honest batteries that taper near full, and stop calling the drift figure a bound on the capacity error.
- 7cbe421: Fix the charge-level drift bound under-reporting corrections where the battery holds at 99%, by measuring each correction against the median for its own direction.

## 1.10.0

### Minor Changes

- 7a97757: Add a Restarts sensor and a Restarts tab on the battery health card that tell a device restart apart from a Wi-Fi or network dropout, using the boot self-test a linked smart plug sees when there is one.

## 1.9.0

### Minor Changes

- 31246c6: Detect when the battery's BMS corrects its charge level near 100% (a jump, a creep or a hold at 99%), report it on the battery health card with the counting-drift bound it implies, lower the capacity confidence when that drift is large, and restart the smart-plug round trip after a correction.

### Patch Changes

- f44a635: Add a visual guide for the Battery health dashboard, Lovelace cards, and smart-plug options.
- 7cc2879: Lead the README with monitoring and control, and show the Marstek logo in the device, automation, and repair screenshots.

## 1.8.2

### Patch Changes

- 96c09a7: Hide the solar row on batteries without a solar counter, and show backup-socket energy only after that socket has delivered energy.

## 1.8.1

### Patch Changes

- 8f096b5: Line the battery health power subtitle up with the device name.
- 4c36768: Move the battery health status to the top right and put live power under the device name.
- 16af792: Fix meter energy sensors sticking at 0 Wh when ES.GetMode reports placeholder zeros before the real EM.GetStatus totals.
- 4a4824a: Line up the battery fleet figures in two columns on a phone.
- 3241faf: Keep an in-progress battery health run across a missed status poll, a two-point state-of-charge tick, and a brief same-sign power dip.

## 1.8.0

### Minor Changes

- ccea124: Add CSV downloads of the weekly estimates and the runs to the battery health card, and stop its discharge time at the depth-of-discharge floor.
- f465697: Add an optional energy meter link (a HomeWizard Energy Socket, a Shelly plug or any meter with total energy sensors) that measures a battery's real round-trip efficiency and standby draw, and show the plug's live power on the battery health cards.

## 1.7.0

### Minor Changes

- 8f33c2c: Add pages and a charge/discharge filter to the battery health card's Runs tab, show older runs by their size instead of "— to —", and stop showing "−0.0%" next to runs that match the median.

### Patch Changes

- c0c7285: Fix crowded text on the battery health card: the chart's value and Rating labels no longer overlap, chart text stays readable on phones, the health status sits above the headline, and a battery measured at or above its rating no longer reads as "101% of its rating".

## 1.6.0

### Minor Changes

- 75367b9: Add Marstek battery health and battery fleet Lovelace cards, plus an optional Battery health sidebar dashboard, that show each battery's usable capacity against its rating with plain-language insights.

## 1.5.0

### Minor Changes

- 7753c0b: Report charge and discharge medians and the implied round-trip efficiency on usable capacity, and stop applying the inverter efficiency to PV charging power.

## 1.4.2

### Patch Changes

- 59f8db2: Fix usable capacity windows reading up to 5% off by starting each window on the first poll after the whole-percent state of charge changes.

## 1.4.1

### Patch Changes

- abcac2a: Add the Venus E mini PMU 301 image, boot it in the firmware emulator until it answers the Open API itself, and match its quirks in the mock (silent unknown methods, Passive parse error, VNSEM-0 source, replies to the first three octets of its IP plus .255, any manual slot acknowledged).
- abcac2a: Fix Passive mode on Venus E mini firmware 301 by hiding it from the operating-mode select and refusing the Set passive mode action, since that firmware has no Passive mode and only answers with a parse error.

## 1.4.0

### Minor Changes

- 0f231fe: Add a usable-capacity sensor that estimates degraded battery size in Wh from state of charge and battery power, plus state of health against the nameplate.

### Patch Changes

- 62b55ea: Fix usable capacity so a missed battery-status reply cannot count old watts, and a long run in one direction cannot drop the other.

## 1.3.3

### Patch Changes

- 2317c53: Fix the scanner replacing a working host with the stale IP Venus E firmware keeps reporting after a DHCP change.

## 1.3.2

### Patch Changes

- 0cd8c90: Send Venus E mini Manual `ES.SetMode` with documented `manual_set` and a non-negative power magnitude (Home Assistant services stay signed).
- ccc7c52: Show a Venus E mini parse error for Passive mode instead of a request timeout when the device answers with JSON-RPC id 0.

## 1.3.1

### Patch Changes

- 45e482f: Add Venus A Control 151 and 149.1 (ver 1491) to the firmware catalog, mocks, and emulators. Both keep the Open API behaviour of 150 and 149.

## 1.3.0

### Minor Changes

- 91fb75d: Add an optional setting that shows 0 W on the Off-grid power sensor instead of small negative readings.

### Patch Changes

- bcac6dd: Fix DHCP discovery treating a battery as a new device when its network MAC differs from its BLE MAC, and keep an ignored discovery ignored.
- 0584ac7: Fix off-grid power reading about 65 kW, and battery power spiking with it, when firmware sends a small negative value as unsigned 16-bit.

## 1.2.3

### Patch Changes

- c010295: Retry setup when the Open API UDP socket cannot be bound.

## 1.2.2

### Patch Changes

- 52e04ea: Correct the Venus A 1509 mock Open API src to the SKU form and record the matching firmware string diffs.

## 1.2.1

### Patch Changes

- fa1e1e0: Fix stored firmware version not updating after a device firmware upgrade.
- c1034a9: Recover more Wi-Fi Open API reads by sending further copies at 2.5 s and 5 s, after the firmware's post-reply busy window, when the 0.5 s copy also goes unanswered.

## 1.2.0

### Minor Changes

- 26225a7: Add a delete option for a device a config entry no longer represents, so a battery whose identity MAC changed can be cleared from the device registry.

### Patch Changes

- b28fb1e: Fix battery capacity and state of charge dropping to 0 while the battery management system stops reporting, by keeping the last real reading instead.
- 061c001: Fix `marstek.clear_manual_schedules` stopping at the first slot that failed, so the remaining slots are still cleared and the failed slots are reported together.
- b28fb1e: Fix commands being dropped by the device by sending requests as compact JSON, which makes manual schedules far more likely to be accepted.
- 50f55c5: Cap and rotate container logs for every devcontainer service, which Docker leaves unbounded by default.
- 26225a7: Register each device's Wi-Fi and Bluetooth MAC with the device registry, so Home Assistant links the battery to the same hardware seen by DHCP and router integrations instead of showing it twice.
- 3c8a162: Discover Marstek devices that listen on Open API port 30004 without a manual IP entry.
- 9815152: Ignore stray datagrams that are not JSON objects during a discovery sweep, so unrelated traffic on the Open API port no longer aborts the search.
- b2f8b08: Read the network interface table in a worker thread and ask Home Assistant which adapters are enabled, so a discovery sweep no longer blocks the event loop and reaches every adapter Home Assistant knows about.
- 1619a53: Listen on every discovery port at once instead of polling them in turn, so a reply is never delayed or dropped by a quiet port, and resolve a hostname once per query rather than blocking the event loop on every received datagram.
- ab6cb6d: Leave replies without a device identity out of the discovery picker, so unrelated traffic on the Open API port no longer offers a phantom device that cannot be added.
- 26225a7: Document the integration's known limitations, its use cases, and how to remove it.
- 5038902: Add a README test matrix showing which device and firmware versions run as real firmware or mock-only in Docker, with an issue form for reporting a missing version.
- 99aa716: Remove the unused household consumption placeholder from device status, which no parser filled and no entity read.
- a840389: Remove grid meter power sensors on firmware that never answers EM.GetStatus, such as HMG-50 reporting as Venus C below 155, where they could only ever read unknown.
- 8aa389e: Ignore impossible lifetime energy spikes so a bad grid, solar, load, or meter reading cannot freeze Home Assistant at a huge total.
- 26225a7: Move the entity wiring every platform repeats into a single `entity.py` base class, so unique ids and device info are built in one place.
- 35e00e7: Warn about reset-prone firmware before the first poll, skip Bat.GetStatus on those builds, and serialize their UDP requests.
- fc2caa5: Add Venus A 150 and Venus E mini Docker mocks that match GitHub-issue Open API wire shapes.
- 9815152: Read a firmware version sent as a JSON number the same way as its dotted text label, so a Rev 3.1 device keeps its SYS and UPS entities.
- 104b768: Warn on Control firmware below 150 that can disable Local API, skip JSON-RPC id 0, and ignore parallel requests on those builds.
- 88874e0: Keep older firmware safer during IP changes and discovery pauses, and skip polling Venus E2.0 entries that were added before that guard existed.
- 2b3f74f: Harden older-firmware Open API traffic: wait out in-flight polls before writes, skip Venus E2.0, and keep reset protections if unload fails.
- 37ba52c: Fix adding a device through "Add integration" aborting with "already in progress" when the scanner had already offered the same device; the user's choice now adds it and the pending discovery card goes away.
- 12c3fb6: Fix the derived battery power on devices that omit `bat_power` (Venus A and Venus E) ignoring the off-grid (EPS) socket load, which overstated charging and understated discharging.
- 08df242: Fix the Bluetooth advertising switch sending the inverted `Ble.Adv` value, so turning it on stopped advertising; the firmware uses 1 to enable and 0 to disable, the reverse of the Open API PDF.
- 0f0c008: Fix broadcast discovery in the config flow and IP-change scanner missing devices on a port an existing entry already uses, by reading the paused pooled socket instead of binding a second socket that split the replies with it.
- 715a16c: Fix solar energy reading 10× too low on Venus A firmware 1487 (app 148.7) and Venus D firmware 149 and 1492, which already report it in 0.01 kWh.
- 9a7fca5: Fix the device registry listing the Wi-Fi access point's MAC as the battery's network MAC, which let the access point's DHCP lease start a Marstek discovery; existing devices drop that connection on the next setup.
- 0f0c008: Fix the IP-change scanner and config flow matching batteries by the reported `wifi_mac`, which is the access point's BSSID, so one battery's entry could move to another battery on the same access point and a second battery could not be added.
- 13858a5: Fix Venus E mini devices that report `VNSEM-0` being treated as an unknown model, which hid the UPS mode and the depth of discharge, Bluetooth advertising and panel LED controls.
- 1ea7966: Keep the integration compatible with Home Assistant 2026.9: use current device-registry identifier APIs, and map Open API mode names like Auto onto enum sensor and select options. Home Assistant 2025.10 remains supported.
- 41143f1: Align the config flow, runtime data and setup errors with Home Assistant core review conventions: the manual step now collects errors and shows one form at the end like the other steps, config_flow.py lists its steps in walk-through order with the helpers below them, runtime data is frozen, and setup and polling failures carry translated messages.
- fae8dd8: Match the Venus E 2.0 mock to HMG-50 Control 153: GetDevice identity VenusE, and no Open API EM.GetStatus until firmware 155.
- 758a44b: Keep Open API traffic minimal on HMG-50 Control (Venus C 2.0), where the Local API shares one Wi-Fi receive channel with the device's own UDP meter client (a Marstek CT or a Shelly): parallel requests and Wi-Fi retransmits now stay off on every HMG-50 build including 156, and a repair warning explains why Self-consumption charging can stall.
- 1ea048f: Reject Venus E 2.0 devices that report as HMG-50 or bare VenusE instead of treating them as Venus E 3.0.
- c8048c6: Drop the unused `marstek` logger name from the manifest, so enabling debug logging no longer targets a namespace the integration never writes to.
- 472f503: Match mock Open API replies to archived Control firmware: HMG-50 Wifi.SetConfig, 153 bat_power, and Set.Ver only where the recv list includes it.
- 1c4e23f: Add per-family pack sizes and rated power, conversion losses, inverter ramp limiting and a thermal model to the mock device, plus `--house-pv-wp` and `--phases` to configure the simulated home.
- 50f55c5: Stop the mock device answering JSON-RPC replies, so a shared UDP port can no longer spin it into a packet storm that fills the disk with log output.
- 1c4e23f: Make the mock devices emit physically realistic values: report `ongrid_power` as the inverter's own AC port instead of the meter reading, regulate Auto mode as a closed loop on the simulated P1/CT, and give the simulated home a two-peak load curve and a rooftop PV array.
- 7f80923: Ship pymarstek.network in the mock Docker image so LAN reply-port behavior matches firmware.
- 061c001: Change the Venus E mini mock to follow the firmware 301 UDP rules: broadcast replies to the API port, no answer to other source ports, broadcast discovery or unknown methods, and remaining energy in `bat_cap`.
- f192dc4: Restore the Venus E 3.0 firmware 150 LAN capture entry in the Open API reference and list the current modules in the contributor code map.
- 8d1bd2f: Fix a poll cycle aborting when a device answers with an unexpected payload shape by making every response parser return defaults instead of raising.
- b2f8b08: Declare PARALLEL_UPDATES on the sensor and binary sensor platforms, which Home Assistant's quality scale requires every platform to set explicitly.
- b2f8b08: Keep a failed status read from ending a parallel poll early and leaving its sibling reads sending to a device whose poll is already over.
- b8aed1c: Share the solar channel sum with the poll validity check, so a channel that reports a non-numeric value no longer fails the whole update.
- b28fb1e: Fix requests timing out right after a device answers by waiting 2 seconds after its last reply before sending the next one.
- b8aed1c: Read the per-channel solar breakdown when a device also reports an array total, instead of dropping channels 2-4 and reporting channel 1 at a tenth of its real power.
- 9815152: Keep polling when a solar channel reports a value that is not a number, instead of losing the whole update for that device.
- be8cf97: Fix Venus A PV and battery power flipping to 0 W and idle on every poll between PV reads when the firmware reports an ES.GetStatus PV power of 0.
- 2d7f74a: Record the missing docs-triggers and docs-conditions quality scale rules as exempt and document both coverage floors in the README and contributor guide.
- 26225a7: Log routine setup, discovery and service activity at debug level, so the default log keeps only the connection-loss, recovery and device-change events worth reading.
- b2f8b08: Log one warning when a device stops answering and one line when it comes back, instead of a warning for every failed request of every failed poll, and stop republishing the same repair issue each cycle.
- 198cd80: Refresh the README and docs against the current code: rebuild the stale project-structure tree, document the power options and per-family power caps, list the scanned Open API discovery ports, correct the socket-limit device families, and re-verify the community-integration comparison table as of 2026-09-20.
- 7a419bf: Fix a glitched device reply permanently poisoning sensor values by rejecting non-finite numbers at the UDP boundary and in the status merge.
- a840389: Set a device up exactly once when its address changes, instead of twice from discovery and repairs or not at all when a reconfigure corrected an unreachable device, and stop Home Assistant logging a deprecation warning about this integration on every reauth or reconfigure.
- 660a53b: Add a `ruff format` gate to the quality workflow and apply the formatter across the project, with ruff pinned so local runs and CI agree.
- b2f8b08: Stop a running discovery sweep from holding up a Home Assistant shutdown, and debounce repeat discovery of unconfigured devices on a UTC clock so a daylight saving change cannot skip or repeat an hour of it.
- c8048c6: Report a numeric sensor as unknown when firmware answers with a placeholder string or a boolean instead of a number, so a reading is no longer dropped with a traceback on every poll, while a number the device quoted is still read as a number.
- 2d7f74a: Raise validation errors instead of generic errors when a mode or depth-of-discharge value is rejected, so Home Assistant shows the reason without a stack trace.
- 3467776: Release the Open API UDP socket when setup fails after the client is leased, without dropping sockets held for SETUP_RETRY.
- 61d1c89: Build every device dict, device identifier and discovery port list from one shared helper so discovery, the scanner and the config flow cannot drift apart.
- 7b1d047: Send every device write through one retry loop and one polling-pause helper, and share the SYS entity, schema and command-builder code that the number, switch, select, service and device-action paths had each copied, so a fix to the write path now reaches all of them.
- 43650aa: Treat only real MAC addresses as device identity and abort duplicate setup when BLE and Wi-Fi identities overlap.
- b28fb1e: Fix depth of discharge, panel LED and Bluetooth advertising changes failing on a single lost reply by retrying the write up to three times.
- e1b3053: Keep the integration's shared state behind one typed `HassKey` so the UDP client pool, its locks and the lease bookkeeping are reached by attribute instead of by string key.
- 2d7f74a: Annotate the options flow with the integration's typed config entry and drop two unreachable guards from the config flow, so the setup path matches Home Assistant's runtime-data rule under strict typing.
- 67e1ed9: Split the Open API UDP client and the config flow into focused modules — reply routing, request pacing, poll gating, firmware marks, command statistics, poll composition and the options flow — so each behaviour can be changed and tested on its own.
- 21a562f: Move broadcast discovery out of the Open API UDP client into its own module so the sweep, the reply mapping and the discovery cache can be changed without touching the socket and unicast paths.
- 8c20ffa: Keep the Open API UDP listener running after an unexpected decode error so polling does not stall.
- 4619d4b: Read the whole UDP datagram a device sends, so a long schedule reply is no longer truncated into broken JSON and reported as an unreachable device.
- eee2dc9: Match Open API replies to the sending device, keep stale sensors off when there is no cache, and reject Venus E 2.0 during connection repairs.
- 016c7df: Fix UDP wire handling and firmware gating: send datagrams through the event loop instead of blocking on a non-blocking socket, throttle hosts that merely end in `.255`, exempt real subnet broadcasts of any prefix length, keep the reply deadline from being spent on the per-device throttle, stop broadcast discovery dropping replies from its final interval, reload a config entry when a firmware update changes a measurement scale, and treat every HMG-50 Control build from generation 153 as HMG-50.
- a982274: Match Venus C 153 and later to HMG-50 Control: no SYS/UPS, poll EM.GetStatus only from firmware 155, and treat Open API as reset-prone until 156.
- 061c001: Fix Venus E mini battery capacity by reading `ES.GetStatus` `bat_cap` as the remaining energy, so a drained pack reads 0 Wh and no misleading total-capacity sensor is created.
- 15ff778: Retransmit read-only Open API unicasts on known-safe firmware (Control 150+ / HMG-50 156+) after a silent 500 ms wait, staying inside the configured request timeout, so Wi-Fi timeouts recover without extra copies on writes, LAN, or unknown firmware.
- 3f069fa: Fix Wi-Fi identity matching, serialize discovery traffic, and release UDP sockets when a retrying device is removed.
- 26225a7: Give the Wi-Fi IP address, gateway, subnet mask and DNS sensors icons instead of leaving them blank.

## 1.1.3

### Patch Changes

- a8b1188: Document Chrome DevTools restore (Chrome 136+ non-default profile) and CDP-first Home Assistant UI testing. Extend `ha_cdp.py` for config-entry delete/re-add, discovery flow wait, live entity updates, device actions (`execute_script`), automations, reconfigure/options/diagnostics, and script upsert (HA rejects `id` in the script body).
- 387cbac: Teach the HA Chrome CDP helper to disable and re-enable config entries, devices, and entities, list repair issues, and drive the cannot-connect Fix flow used when a device drops off the network.
- c894f06: Fix PV1 showing 10× too high on firmware 150.9 by keeping channel-1 deciwatt scaling, independent of the solar-energy fix.
- f402adb: Fix setup and polling by sending UDP from each device's configured Open API port so firmware that replies there can answer, including mixed custom ports. Reuse the existing UDP client for same-port GetDevice during manual add and Confirm device instead of binding a second socket.
- c10d660: Teach the HA Chrome CDP helper to cover Home Assistant surfaces the integration already participates in but had not been live-tested: Ignore discovery, system options, repair ignore, setup_retry, device rename/area/labels, hide entity, Assist expose, history, debug logging, and energy validation.
- 5bccdae: Count ignored config entries when deciding which BLE MACs are already configured so Ignore then Unignore can rediscover the device on the next scan.

## 1.1.2

### Patch Changes

- 12265ed: Add Venus A firmware 148 and 149 Docker mocks so 1.1.0 keeps 148 on the 1.0.0 encodings and 149 on the scaled solar unit.
- ecda43c: Treat dotted firmware labels such as 148.3 as the Open API integer prefix so Venus A 148 keeps legacy energy and PV scales.

## 1.1.1

### Patch Changes

- e0ec8e8: Fix set_passive_mode failing with Device not found when Home Assistant device IDs are truncated or passed as a config entry ID, MAC, or entity ID.

## 1.1.0

### Minor Changes

- ddb13d4: Add Open API Rev 3.1 firmware-profile support with UPS mode, SYS DOD/Bluetooth/LED controls, field-specific energy scaling, EM lifetime energy sensors, and automatic reload when firmware capabilities change.

### Patch Changes

- e2399f1: Make the Bat.GetStatus polling call opt-in: the battery detail entities (temperature, remaining/rated capacity, charge/discharge permission) are now disabled by default, and the integration only sends Bat.GetStatus while at least one of them is enabled. The call is suspected to trigger spontaneous device resets on some Marstek firmwares (#14). Existing installations keep their currently enabled entities; disable the battery detail entities manually to stop the call.
- 668878e: Add a shared firmware profile contract with versioned mock and device-specific schedule limits.
- 56e61e9: Fix Venus A firmware 149+ solar energy totals that were stored about 10× too low.
- 3bf94af: Accept integer ES.GetMode values and instance id 1 as read fallbacks, and map VNSA/VNSD/VNSE3 discovery names, without changing string SetMode writes or the id=0 default.
- 00fc5b9: Keep last-known CT readings when Venus E 3.0 firmware 150 GetMode reports zeros, and add a matching firmware 150 Docker mock beside the existing firmware 145 Venus E.

## 1.0.0

### Patch Changes

- 5e8e22c: Document that LED light switch support is unavailable until Marstek exposes a stable local API for it.
- 07e7d8a: Fix grid input and output energy sensors when device counters stop advancing.
- c452cd6: Fix discovery to normalize leading-zero IPv4 addresses before storing device hosts.
- 713f12d: Fix automated GitHub release creation after Changesets publishes a tag.
- d61c79e: Fix Venus A passive mode validation to allow commands up to 1500 W.
- 321f528: Avoid misleading Venus A energy totals when firmware reports contradictory zero values.

All notable changes to this project will be documented in this file.

## [1.0.0-rc8] - 2026-03-19

### Added

- Manual IP/port entry in the config flow
- Multi-port discovery support for devices using custom Open API ports

### Changed

- Battery icon handling now follows Home Assistant's battery device class behavior

### Fixed

- Preserved custom ports during discovery and device info lookups
- Wrapped UDP request IDs to 16-bit values and accepted wrapped `id = 0` responses

### Maintenance

- Refined discovery internals and development mocks
- Updated typing compatibility for the latest Home Assistant/Python environment

## [1.0.0-rc7] - 2026-03-03

### Added

- Parallel API request option for faster polling
- Marstek PV sensor data preparation
- Automated issue labeling workflow
- Slow response troubleshooting guidance
- Agent workflow documentation

### Fixed

- Corrected idle battery power behavior when the device omits status

### Maintenance

- Ensured service setup on initialization
- Expanded tests for config entry reload, service persistence, and reauth/discovery reload

## [1.0.0-rc6] - 2026-02-09

### Added

- API command stability sensors
- Device metadata updates from discovery

### Changed

- Increased max duration option ranges

### Fixed

- Standardized sensor existence checks

### Maintenance

- Refined discovery/service error handling
- Refactored UDP operations to asyncio loop
- Kept services registered for integration lifetime
- Organized code into helper modules
- Expanded tests and snapshots; improved reliability and coverage
- Clarified failure threshold documentation

## [1.0.0-rc5] - 2026-02-07

### Added

- Autodiscovery support for automatic device detection

### Fixed

- Device action now uses real power values instead of absolute values
- Battery power API failure no longer sets battery to idle incorrectly
- Grid power field values are now preserved correctly on API failures

### Maintenance

- Updated device naming
- Updated CONTRIBUTING with verification info
- Code cleanup and refactoring
- Test adjustments

## [1.0.0-rc4] - 2026-02-06

### Added

- Device action configuration validation
- Official Docs Researcher agent and expanded researcher tooling

### Changed

- Refined entity naming and battery sensor default visibility; updated quality scale

### Fixed

- Preserve `bat_capacity` and `bat_rated_capacity` values
- Ensure entities are created even if the API fails on first fetch
- Keep previous values correctly on API failures
- Translation message adjustment

### Maintenance

- Energy dashboard documentation and troubleshooting/bug report updates
- Research guidelines and Marstek research source documentation
- Tests for failed API fallback and test setup cleanup

## [1.0.0-rc3] - 2026-02-01

### Added

- Mock device state persistence
- Command diagnostics for UDP client
- GitHub issue templates for bugs and feature requests

### Changed

- Enhanced PV and battery power reporting (including Venus A PV support)
- Refined grid/on-grid sensor naming for clarity
- Expanded error messaging with new translation keys
- Simplified diagnostics command stats

### Fixed

- Aligned battery power behavior to Home Assistant Energy dashboard expectations
- Corrected PV power scaling and inaccurate pv_power reporting

### Maintenance

- Improved test helpers and coverage enforcement
- Documentation updates (Venus A/D PV support, comparisons, dev/testing guidance)
- Cleanup: unused imports and logger definition; repository layout tweaks

## [1.0.0-rc2] - 2026-01-29

### Added

- Device actions now support configurable power settings
- Release automation via GitHub Actions

### Changed

- Enhanced IP change detection with event-driven scans (faster response to network changes)
- Dynamically adjusted device action timings for better reliability
- Lowered API request delay for improved responsiveness
- Adjusted scanner discovery frequency

### Maintenance

- Enforced strict typing across the codebase
- Updated Home Assistant entity callbacks to latest patterns
- Added comprehensive test suite for integration
- Updated quality scale compliance documentation
- Added release management skill for standardized releases

## [1.0.0-rc1] - 2026-01-28

Initial release.
