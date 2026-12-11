# Visual tour

This page walks through the integration the way you meet it in Home Assistant: finding the battery, reading battery health, adding the cards, linking a smart plug, driving charge and discharge, and hooking the Energy dashboard. Each step has a screenshot.

The pictures use two lab batteries, **Venus E (3.0)** and **Venus A**, plus a stand-in energy meter. Your device names and numbers will differ. The fleet card pictures are the card on its own, with example readings. Two of them show both batteries with an estimate. One shows Venus A still measuring. The Home Assistant pictures keep Venus A collecting its first runs.

The overview is the [README](../README.md). The calculation behind the estimate is [Battery health](usable-capacity.md#how-it-works-under-the-hood).

## Discovery and setup

Turn on **Open API** in the Marstek app first. It is the local interface the integration talks to ([glossary](guide/glossary.md#open-api-local-api)). Keep Home Assistant on the same network as the battery, so discovery can find it. Then:

1. Go to **Settings** > **Devices & services**.
2. Choose **Add integration** and search for **Marstek**.
3. Pick the battery from the discovered list.

<img src="screenshots/device-discovery.png" alt="A Marstek battery discovered on the local network, with the brand icon." width="340" />

When discovery finds nothing, or every discovered battery is already added, Home Assistant asks for the **IP address** and the **port**. The port in the Marstek app is **30000** unless you changed it. The full steps, including what happens when the IP changes later, are in [Configuration](configuration.md).

After setup, Marstek shows on the Integrations page with one device per battery.

<img src="screenshots/device-list.png" alt="Marstek on the Integrations page after setup, with two batteries." width="340" />

The device page groups the sensors, the operating-mode select, and the controls.

<img src="screenshots/device-details.png" alt="Venus E device page with battery sensors and controls." width="560" />

A few diagnostic sensors, including **Battery temperature**, start disabled. The request behind them has been suspected of resetting some batteries, so the integration waits until you opt in. To turn one on, go to the device page, show disabled [entities](guide/glossary.md#entity), and open **Battery temperature** (or another battery-detail entity). Then open the gear and turn **Enabled** on. On recent firmware the integration starts asking for that data on its own. On older firmware those entities are not offered at all. The full list is in [Entities](entities.md).

<details class="details custom-block">
<summary>Technical details</summary>

The battery-detail entities come from the `Bat.GetStatus` request. The integration only sends it while at least one of those entities is enabled ([#14](https://github.com/taurgis/has-marstek-local-api/issues/14)).

</details>

## Battery health sidebar dashboard

The sidebar dashboard compares every Marstek battery. It is off until you turn it on.

1. Go to **Settings** > **Devices & services** > **Marstek**.
2. Open a device and choose **Configure**.
3. Open **Battery health dashboard**.
4. Turn on **Show Battery health in the sidebar** and submit.

<img src="screenshots/options-battery-health-dashboard.png" alt="Configure dialog with Battery health dashboard expanded and Show Battery health in the sidebar turned on." width="720" />

The helper text on that toggle is the whole contract: the page compares every Marstek battery, it starts off, and turning it off again hides the sidebar entry and keeps the dashboard. Reload the browser if **Battery health** does not appear. In Dutch the title is **Batterijgezondheid**.

**Your batteries** is the fleet card. With two or more batteries it shows a combined overview. The header counts the batteries. The figures add up usable capacity, energy stored now, room left, and battery power. One battery hides that summary. What each figure means is on the [Battery health](usable-capacity.md#what-the-dashboard-shows) page.

<img src="screenshots/battery-health-fleet-overview-desktop.png" alt="Marstek battery fleet card for two batteries. The header says 2 batteries. Usable is 6.84 kWh, stored now is 4.01 kWh (59%), room left is 2.83 kWh, and battery power is 350 W discharging, with a line for charging 450 W and discharging 800 W. Venus E (3.0) at the plug is 720 W to the house. A combined bar sits above a row for Venus A, charging, and Venus E (3.0), discharging." width="840" />

The picture is the fleet card on its own, with example readings. Venus A is charging while Venus E (3.0) discharges, so **battery power** is the net and the line under it names both directions. **at the plug** names Venus E, the battery whose plug reported that power. The bar under the figures is energy stored now against room left. The rows share one kWh scale, so a longer bar is a larger battery.

On a phone the same figures sit in two columns, and each bar moves under the battery's name.

<img src="screenshots/battery-health-fleet-overview-mobile.png" alt="Marstek battery fleet card at phone width. The totals sit in two columns: usable and stored now, then room left and battery power, with the plug figure on the next row. Each battery's bar is under its name." width="360" />

While a battery is still measuring, it stays in the header count and out of the totals. The labels then say how many batteries they cover.

<img src="screenshots/battery-health-fleet-overview-partial.png" alt="Marstek battery fleet card while Venus A is still measuring. The header says 2 batteries. Usable, stored now (34%), and room left are each marked 1 of 2 batteries. Venus E (3.0) is discharging at 485 W and 34%, at 95% health." width="840" />

The sidebar page places the fleet card across the top and one card per battery below it. The fleet card in this capture is an earlier layout. The combined overview is pictured above.

<img src="screenshots/battery-health-dashboard-desktop.png" alt="Battery health sidebar in Home Assistant. Venus A is still measuring. Venus E is Healthy, with a capacity bar, insights, and a weekly chart. The fleet card at the top of this capture is an earlier layout." width="840" />

Each battery card has a band: **Healthy** (90% or more), **Fading** (80% up to 90%), **Worn** (below 80%), **Measuring** until charge and discharge runs both back the estimate, or **Uncertain** while the charge-level drift is 5% or more or the runs disagree by 10% or more. Venus E on the sidebar capture holds **4.86 kWh**, **95%** of its **5.12 kWh** rating, with the weekly chart on the **Capacity** tab. What each insight sentence means is on the [Battery health](usable-capacity.md#what-the-dashboard-shows) page.

On a phone the same page stacks the cards. The fleet card in this capture is an earlier layout.

<img src="screenshots/battery-health-mobile.png" alt="Battery health sidebar at phone width. The cards are stacked, and the Venus E card with its weekly chart follows Venus A. The fleet card in this capture is an earlier layout." width="280" />

## Battery health cards on any dashboard

The same two cards can go on a dashboard you already have. The integration adds the cards to Home Assistant for you. After you install or upgrade, reload the browser and the cards are in the picker. You don't need to add a dashboard resource by hand.

1. Open the dashboard and choose **Edit dashboard**, then **Add card**.
2. Open **By card**.
3. Type `Marstek` in **Search cards**, or scroll down to **Custom cards**.
4. Choose **Marstek battery health** (`custom:marstek-battery-health-card`) for one battery, or **Marstek battery fleet** (`custom:marstek-battery-fleet-card`) for the comparison.

<img src="screenshots/battery-health-card-picker.png" alt="Add card dialog on the By card tab, with Marstek typed in Search cards. Marstek battery fleet and Marstek battery health are the results." width="840" />

The visual editor asks for the battery, an optional title, whether the detail tabs show, and which tab opens first.

<img src="screenshots/battery-health-card-editor.png" alt="Card editor with Venus E selected, Show the detail tabs on, Tab shown first set to Capacity, and a live preview of the Healthy card." width="840" />

The picker keeps the English card names in every language. The words on the card follow your Home Assistant language (English and Dutch).

### Capacity, Runs, and Energy

**Capacity** is the weekly chart: the estimate as a line, each run as a dot, and the rating as a dashed line. **Download weekly estimates (CSV)** saves the weeks. The chart stays empty until the first estimate is published, which is what Venus A shows.

**Runs** lists every run, newest first. A run is a charge or discharge that moves the state of charge by 20 percentage points. The list shows eight runs to a page, with **All**, **Charge**, and **Discharge** filters. Each row compares that run with the median for its direction. **Download runs (CSV)** saves every kept run.

<img src="screenshots/battery-health-runs-desktop.png" alt="Runs tab listing charge and discharge runs with dates, capacities, and the difference from the median, plus Download runs (CSV)." width="840" />

**Energy** shows lifetime **Charged from AC** and **Delivered to AC**. **Solar** appears on models with solar inputs ([PV](guide/glossary.md#pv)), such as Venus A. **Backup socket** appears once the off-grid output has delivered energy. The last line is equivalent full cycles, or "less than one full cycle" until the battery has delivered as much energy as its rated capacity.

<img src="screenshots/battery-health-energy-desktop.png" alt="Energy tab. Venus E has a large AC charge and delivery history, about 216 full cycles, and a tiny backup-socket total. Venus A shows solar and backup-socket energy and less than one full cycle." width="840" />

### Why the card says Still measuring

A first estimate needs three runs in one direction. Each run has to move the state of charge by 20 points, all charging or all discharging. The card counts the runs so far in each direction and shows progress on the open run, for example "3 of 20 points so far." The band stays on **Measuring** until both directions have three runs. The plain-language version is [Why does my card say Still measuring?](usable-capacity.md#why-does-my-card-say-still-measuring).

## Link a smart plug

A plug between the battery and the mains measures the round trip the battery's own sensors cannot, because those sensors miss the power the battery uses to stay awake. Use a HomeWizard Energy Socket, a Shelly plug, or any meter with two total-energy sensors. The plug has to see only this battery, not the whole house.

1. On the plug's device page, enable the export sensor. On HomeWizard it is named **Energy export**, and Home Assistant leaves it disabled until you enable it. **Energy import** is energy into the battery.
2. Open **Settings** > **Devices & services** > **Marstek** > your battery > **Configure**.
3. Open **Energy meter (optional)**.
4. Set **Energy into the battery** and **Energy out of the battery**. Fill both, or leave both empty, and pick two different sensors.
5. Submit.

<img src="screenshots/options-energy-meter.png" alt="Energy meter section with Energy into the battery and Energy out of the battery each set to a total-energy sensor. The description names HomeWizard Energy import and Energy export." width="720" />

The lab meter in the screenshot is named Mock energy plug. On a HomeWizard socket the two sensors are **Energy import** and **Energy export**.

After the next matching state of charge, the cards can show:

- Live plug watts, in the card header and as **at the plug** on **Your batteries**.
- Round-trip efficiency measured at the plug, standby included, written as what comes back from every 10 kWh charged.
- Standby draw: the usual plug reading while idle, in watts and in kWh a day at that rate. Wake pulses are not included.

Details and the rules (both sensors, or neither) are in [Options](options.md#energy-meter-optional) and [Link a smart plug](usable-capacity.md#link-a-smart-plug).

## Controlling the battery

**Auto**, **AI**, and, on firmware that allows it, **UPS** are on the operating-mode select on the device page. **Manual** and **Passive** need a power, a duration, or time slots, so they are [services](guide/glossary.md#service-action) rather than a dropdown choice. The [glossary](guide/glossary.md#operating-modes) explains what each mode does.

In an automation, choose the action type **Device** (a [device action](guide/glossary.md#device-action)), pick the battery, and use **Charge battery**, **Discharge battery**, or **Stop charging/discharging**. Empty power fields use the defaults from [Options](options.md#power-settings).

<img src="screenshots/automation-action.png" alt="Automation editor with a Marstek device action for charging or discharging the battery." width="520" />

`marstek.set_passive_mode` charges or discharges at a fixed power, in watts, for a number of seconds. Negative power charges, positive power discharges.

<img src="screenshots/automation-passive.png" alt="Automation calling marstek.set_passive_mode with a power and a duration." width="520" />

`marstek.set_manual_schedule` fills one time slot. `marstek.set_manual_schedules` fills several from a YAML list. `marstek.clear_manual_schedules` clears them.

<img src="screenshots/automation-manual-schedule-single.png" alt="Automation configuring one manual schedule slot with start time, end time, days, and power." width="520" />
<img src="screenshots/automation-manual-schedule-multiple.png" alt="Automation configuring several manual schedule slots from a YAML list." width="520" />

Ready-to-copy YAML is in [Automations and services](services.md).

## Energy dashboard and Repairs

Home Assistant's Energy dashboard needs sensors that count energy over the battery's whole lifetime. For a Marstek battery:

1. Open **Settings** > **Dashboards** > **Energy**.
2. Under **Home battery storage**, add **Total grid input energy** as energy going in to the battery and **Total grid output energy** as energy coming out. They count the battery's own AC connection, not your house's grid connection.
3. For the grid, use your house meter, or **Meter input energy** and **Meter output energy** when the [CT meter](guide/glossary.md#ct-meter-ct002-ct003) reports them.
4. On Venus A or Venus D, read [solar and the battery row](energy_dashboard.md#venus-a-and-venus-d-solar-and-the-battery-row) before adding **Total solar energy**.
5. Leave **Total load energy** off that dashboard. Its meaning depends on the device, so the integration does not recommend it as home consumption.

The entity names, units, and the cases where firmware counters stall are in [Energy dashboard](energy_dashboard.md). Official setup of the dashboard itself is [Home Assistant Energy](https://www.home-assistant.io/docs/energy/).

When Home Assistant loses the battery, [Repairs](guide/glossary.md#repairs) (**Settings** > **System** > **Repairs**) offers a guided fix. You enter the new IP address and port. The integration checks that it is still the same battery, then reconnects.

<img src="screenshots/repair-list.png" alt="Home Assistant repairs list with a Marstek connection issue." width="340" />
<img src="screenshots/repair-detail.png" alt="Update device connection form with the IP address and port, showing Unable to connect to the device." width="340" />
<img src="screenshots/repair-fix.png" alt="Success message: the issue is repaired." width="340" />

Firmware warnings, including Venus C sharing a Wi-Fi channel with its meter, are described in [Repairs](repairs.md) and [Troubleshooting](troubleshooting.md).
