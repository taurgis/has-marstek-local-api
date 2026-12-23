"""Rev 4.0 parsers accept the spec examples and mixed wire types."""

from __future__ import annotations

from custom_components.marstek.pymarstek.rev40 import (
    ENERGY_GETDATA_KWH,
    parse_energy_get_data,
    parse_err_get,
    parse_error_codes,
    parse_int,
    parse_sys_get_info,
    parse_time_get,
)

SYS_GETINFO_EXAMPLE = {
    "id": 1,
    "src": "VNSE3-0-2cf8ec6c466a",
    "result": {
        "id": 0,
        "dod": 60,
        "ble_state": 0,
        "ble_adv_en": 0,
        "led_state": 1,
        "ems_app_ver": 1516,
        "boot_ver": 18,
        "set_ver": 2,
        "bms_ver": 115,
        "inv_ver": 2111,
        "max_charge_power": 800,
    },
}
ENERGY_GETDATA_EXAMPLE = {
    "id": 1,
    "src": "Venus-mac",
    "result": {
        "id": 0,
        "day_charge": 12,
        "day_discharge": 45,
        "mon_charge": 380,
        "mon_discharge": 1120,
        "total_charge": 5600,
        "total_discharge": 18400,
    },
}
ERR_GET_EXAMPLE = {
    "id": 1,
    "src": "VNSE3-0-3c1acc36b327",
    "result": {
        "id": 0,
        "EMS_ERR": "0x800",
        "BMS_ERR": "0x0",
        "INV_ERR": "0x0",
        "MPPT_ERR": "0x0",
    },
}
TIME_GET_EXAMPLE = {
    "id": 1,
    "src": "VNSE3-0-2cf8ec6c466a",
    "result": {
        "id": 0,
        "year": 2026,
        "month": 11,
        "day": 13,
        "hour": 17,
        "minute": 10,
        "second": 17,
    },
}


def test_parse_sys_get_info_matches_the_spec_example() -> None:
    """Sys.GetInfo keeps set_ver codes 0-5 and the documented field names."""
    parsed = parse_sys_get_info(SYS_GETINFO_EXAMPLE)
    assert parsed.dod == 60
    assert parsed.ble_state == 0
    assert parsed.ble_adv_en == 0
    assert parsed.led_state == 1
    assert parsed.ems_app_ver == 1516
    assert parsed.boot_ver == 18
    assert parsed.set_ver == 2
    assert parsed.bms_ver == 115
    assert parsed.inv_ver == 2111
    assert parsed.max_charge_power == 800


def test_parse_sys_get_info_drops_an_out_of_range_set_ver() -> None:
    """The Set.Ver example sends 2500; that is not a set_ver code."""
    payload = {
        "result": {**SYS_GETINFO_EXAMPLE["result"], "set_ver": 2500, "dod": "60"},
    }
    parsed = parse_sys_get_info(payload)
    assert parsed.set_ver is None
    assert parsed.dod == 60


def test_parse_energy_get_data_keeps_centi_kwh_and_converts() -> None:
    """Energy.GetData counters stay in 0.01 kWh until as_kwh()."""
    parsed = parse_energy_get_data(ENERGY_GETDATA_EXAMPLE)
    assert parsed.day_charge == 12
    assert parsed.total_discharge == 18400
    assert parsed.as_kwh()["day_charge"] == 12 * ENERGY_GETDATA_KWH
    assert parsed.as_kwh()["total_charge"] == 56.0


def test_parse_err_get_accepts_hex_strings_and_numbers() -> None:
    """The table says number; the example sends hex strings such as 0x800."""
    parsed = parse_err_get(ERR_GET_EXAMPLE)
    assert parsed.ems_err == 0x800
    assert parsed.bms_err == 0
    numeric = parse_err_get(
        {"result": {"EMS_ERR": 2048, "BMS_ERR": "0", "INV_ERR": 0, "MPPT_ERR": 0}}
    )
    assert numeric.ems_err == 2048
    assert numeric.bms_err == 0


def test_parse_error_codes_accepts_empty_zero_and_lists() -> None:
    """Empty, 0, 0x0, and lists of hex strings all parse."""
    assert parse_error_codes("") == (0,)
    assert parse_error_codes("0") == (0,)
    assert parse_error_codes("0x0") == (0,)
    assert parse_error_codes([]) == (0,)
    assert parse_error_codes(["0x800", "0"]) == (0x800, 0)
    assert parse_error_codes("nope") is None
    assert parse_error_codes(["0x800", "nope"]) is None


def test_parse_time_get_matches_the_spec_example() -> None:
    """Time.Get clock fields parse from the spec example."""
    parsed = parse_time_get(TIME_GET_EXAMPLE)
    assert parsed.year == 2026
    assert parsed.month == 11
    assert parsed.day == 13
    assert parsed.hour == 17
    assert parsed.minute == 10
    assert parsed.second == 17


def test_parse_int_rejects_bools_and_partial_numbers() -> None:
    """Booleans and non-integral floats are not Open API integers."""
    assert parse_int(True) is None
    assert parse_int(1.5) is None
    assert parse_int("0x800") == 0x800
    assert parse_int(2.0) == 2
    assert parse_int("nope") is None
    assert parse_int("") is None
    assert parse_int(["1"]) is None
    assert parse_sys_get_info(None).dod is None
    assert parse_energy_get_data({"result": "nope"}).day_charge is None
