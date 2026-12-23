"""Firmware 152 mock answers Rev 4.0; older profiles stay method-not-found."""

from __future__ import annotations

from mock_device import MockMarstekDevice

from custom_components.marstek.pymarstek.rev40 import (
    parse_energy_get_data,
    parse_err_get,
    parse_sys_get_info,
    parse_time_get,
)

REV40_READS = ("Sys.GetInfo", "Energy.GetData", "Err.Get", "Time.Get")
REV40_WRITES = (
    ("Sys.Reboot", {"type": 1}),
    ("Time.Set", {"year": 2026, "month": 11, "day": 13, "hour": 17, "minute": 10, "second": 0}),
    ("Set.MaxChargePower", {"power": 800}),
    ("Set.Ver", {"version": 2}),
)


def _device(version: int) -> MockMarstekDevice:
    return MockMarstekDevice(
        simulate=False,
        device_config={"device": "VenusE 3.0", "ver": version},
    )


def test_firmware_150_rejects_rev40_reads_and_new_writes() -> None:
    """Existing Control profiles keep Method not found for the new methods."""
    device = _device(150)
    for method in REV40_READS:
        response = device.build_response(1, method, {"id": 0})
        assert response is not None
        assert response["error"]["code"] == -32601
    for method, params in REV40_WRITES:
        if method == "Set.Ver":
            continue
        response = device.build_response(1, method, params)
        assert response is not None
        assert response["error"]["code"] == -32601


def test_firmware_152_answers_rev40_reads_with_spec_fields() -> None:
    """Firmware 152 returns the Rev 4.0 field names, units, and hex codes."""
    device = _device(152)
    info = parse_sys_get_info(device.build_response(1, "Sys.GetInfo", {"id": 0}))
    energy = parse_energy_get_data(device.build_response(2, "Energy.GetData", {"id": 0}))
    errors = parse_err_get(device.build_response(3, "Err.Get", {"id": 0}))
    clock = parse_time_get(device.build_response(4, "Time.Get", {"id": 0}))

    assert info.set_ver == 0
    assert info.max_charge_power == 2500
    assert info.ems_app_ver == 152
    assert energy.total_charge is not None
    assert errors.ems_err in {0, 0x800}
    assert clock.year is not None
    raw_err = device.build_response(5, "Err.Get", {"id": 0})
    assert raw_err is not None
    assert raw_err["result"]["EMS_ERR"] in {"0x0", "0x800"}
    device.rev40.ems_err = ["0x800", "0x0"]
    device.rev40.bms_err = ""
    listed = device.build_response(6, "Err.Get", {"id": 0})
    assert listed is not None
    assert listed["result"]["EMS_ERR"] == ["0x800", "0x0"]
    assert listed["result"]["BMS_ERR"] == ""


def test_firmware_152_accepts_rev40_writes_and_reads_them_back() -> None:
    """Writes land in Sys.GetInfo / Time.Get on the firmware 152 profile."""
    device = _device(152)
    for method, params in REV40_WRITES:
        response = device.build_response(1, method, params)
        assert response is not None
        assert response["result"]["set_result"] is True

    info = parse_sys_get_info(device.build_response(2, "Sys.GetInfo", {"id": 0}))
    clock = parse_time_get(device.build_response(3, "Time.Get", {"id": 0}))
    assert info.set_ver == 2
    assert info.max_charge_power == 800
    assert clock.year == 2026
    assert clock.month == 11
    assert clock.day == 13
    assert device.rev40.reboot_type == 1


def test_firmware_152_sys_get_info_follows_dod_led_and_ble_writes() -> None:
    """Sys.GetInfo reports the DOD, LED, and Bluetooth values just written."""
    device = _device(152)
    for method, params in (
        ("DOD.SET", {"value": 60}),
        ("Led.Ctrl", {"state": 0}),
        ("Ble.Adv", {"enable": 1}),
    ):
        response = device.build_response(1, method, params)
        assert response is not None
        assert response["result"]["set_result"] is True

    info = parse_sys_get_info(device.build_response(2, "Sys.GetInfo", {"id": 0}))
    assert info.dod == 60
    assert info.led_state == 0
    assert info.ble_adv_en == 1


def test_firmware_152_energy_day_counter_resets_on_the_next_day() -> None:
    """Day charge follows the mock clock and resets when the date changes."""
    device = _device(152)
    device._static_totals["total_grid_input_energy"] = 1000.0
    first = parse_energy_get_data(device.build_response(1, "Energy.GetData", {"id": 0}))
    device._static_totals["total_grid_input_energy"] = 1500.0
    grown = parse_energy_get_data(device.build_response(2, "Energy.GetData", {"id": 0}))
    assert first.total_charge == 100
    assert grown.total_charge == 150
    assert grown.day_charge == 50

    device.rev40.set_clock(
        {
            "year": device.rev40.now().year + 1,
            "month": 1,
            "day": 2,
            "hour": 0,
            "minute": 0,
            "second": 0,
        }
    )
    rolled = parse_energy_get_data(device.build_response(3, "Energy.GetData", {"id": 0}))
    assert rolled.total_charge == 150
    assert rolled.day_charge == 0
    assert rolled.mon_charge == 0


def test_firmware_152_clock_offset_shifts_time_get() -> None:
    """Firmware 152 can start with a clock offset that Time.Set then replaces."""
    device = MockMarstekDevice(
        simulate=False,
        device_config={"device": "VenusE 3.0", "ver": 152, "clock_offset": 120},
    )
    before = parse_time_get(device.build_response(1, "Time.Get", {"id": 0}))
    assert before.second is not None
    assert device.rev40.clock_offset.total_seconds() == 120
    written = device.build_response(
        2,
        "Time.Set",
        {"year": 2026, "month": 11, "day": 13, "hour": 17, "minute": 10, "second": 0},
    )
    assert written is not None
    assert written["result"]["set_result"] is True
    clock = parse_time_get(device.build_response(3, "Time.Get", {"id": 0}))
    assert clock.year == 2026
    assert clock.hour == 17


def test_silent_firmware_drops_unknown_rev40_methods() -> None:
    """A mock that drops unknown methods stays silent on Rev 4.0 reads."""
    device = MockMarstekDevice(
        simulate=False,
        device_config={"device": "VenusE 3.0", "ver": 150, "drop_unknown_methods": True},
    )
    for method in REV40_READS:
        assert device.build_response(1, method, {"id": 0}) is None
