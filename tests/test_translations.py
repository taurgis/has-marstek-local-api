"""Tests for translation structure validation."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import ClassVar

import pytest

from custom_components.marstek.const import (
    CONF_ACTION_CHARGE_POWER,
    CONF_ACTION_DISCHARGE_POWER,
    CONF_BATTERY_LOW_FOLLOW_CUTOFF,
    CONF_BATTERY_LOW_SOC,
    CONF_CLAMP_NEGATIVE_OFFGRID_POWER,
    CONF_FAILURE_THRESHOLD,
    CONF_PARALLEL_API_REQUESTS,
    CONF_POLL_INTERVAL_FAST,
    CONF_POLL_INTERVAL_MEDIUM,
    CONF_POLL_INTERVAL_SLOW,
    CONF_REQUEST_DELAY,
    CONF_REQUEST_TIMEOUT,
    CONF_SHOW_CAPACITY_DASHBOARD,
    CONF_SOCKET_LIMIT,
    CONF_SYNC_CLOCK_AT_SETUP,
)

# Path to custom_components/marstek
COMPONENT_DIR = Path(__file__).parent.parent / "custom_components" / "marstek"

_PLACEHOLDER_RE = re.compile(r"\{([^{}]+)\}")


def _translation_leaves(node: dict, prefix: str = "") -> dict[str, str]:
    """Flatten a translation tree to dotted path -> string."""
    leaves: dict[str, str] = {}
    for key, value in node.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            leaves.update(_translation_leaves(value, path))
        else:
            leaves[path] = value
    return leaves


@pytest.fixture
def strings_json() -> dict:
    """Load strings.json."""
    with open(COMPONENT_DIR / "strings.json", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def translations_en_json() -> dict:
    """Load translations/en.json."""
    with open(COMPONENT_DIR / "translations" / "en.json", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def translations_nl_json() -> dict:
    """Load translations/nl.json."""
    with open(COMPONENT_DIR / "translations" / "nl.json", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def translations_fr_json() -> dict:
    """Load translations/fr.json."""
    with open(COMPONENT_DIR / "translations" / "fr.json", encoding="utf-8") as f:
        return json.load(f)


class TestTranslationStructure:
    """Test translation file structure."""

    def test_strings_json_is_valid(self, strings_json: dict) -> None:
        """Test strings.json is valid JSON with expected top-level keys."""
        assert "config" in strings_json
        assert "options" in strings_json
        assert "entity" in strings_json

    def test_translations_en_json_is_valid(self, translations_en_json: dict) -> None:
        """Test translations/en.json is valid JSON with expected top-level keys."""
        assert "config" in translations_en_json
        assert "options" in translations_en_json
        assert "entity" in translations_en_json


class TestOptionsFlowSections:
    """Test options flow section translations."""

    # Define the expected section structure
    EXPECTED_SECTIONS: ClassVar[dict[str, list[str]]] = {
        "polling_settings": [
            CONF_POLL_INTERVAL_FAST,
            CONF_POLL_INTERVAL_MEDIUM,
            CONF_POLL_INTERVAL_SLOW,
        ],
        "network_settings": [
            CONF_PARALLEL_API_REQUESTS,
            CONF_REQUEST_DELAY,
            CONF_REQUEST_TIMEOUT,
            CONF_FAILURE_THRESHOLD,
        ],
        "battery_settings": [
            CONF_BATTERY_LOW_FOLLOW_CUTOFF,
            CONF_BATTERY_LOW_SOC,
        ],
        "power_settings": [
            CONF_ACTION_CHARGE_POWER,
            CONF_ACTION_DISCHARGE_POWER,
            CONF_SOCKET_LIMIT,
            CONF_CLAMP_NEGATIVE_OFFGRID_POWER,
        ],
        "dashboard_settings": [
            CONF_SHOW_CAPACITY_DASHBOARD,
        ],
        "clock_settings": [
            CONF_SYNC_CLOCK_AT_SETUP,
        ],
    }

    def _get_options_init_step(self, translations: dict) -> dict:
        """Get the options.step.init section from translations."""
        return translations["options"]["step"]["init"]

    def test_sections_exist(self, strings_json: dict) -> None:
        """Test that all expected sections exist in strings.json."""
        init_step = self._get_options_init_step(strings_json)
        assert "sections" in init_step, "Options init step must have 'sections'"

        sections = init_step["sections"]
        for section_name in self.EXPECTED_SECTIONS:
            assert section_name in sections, f"Missing section: {section_name}"

    def test_section_has_name_and_description(self, strings_json: dict) -> None:
        """Test that each section has a name and description."""
        sections = self._get_options_init_step(strings_json)["sections"]

        for section_name in self.EXPECTED_SECTIONS:
            section = sections[section_name]
            assert "name" in section, f"Section {section_name} missing 'name'"
            assert "description" in section, f"Section {section_name} missing 'description'"
            # Name should be human-readable (not the raw key)
            assert section["name"] != section_name, (
                f"Section {section_name} 'name' should be a human-readable label"
            )

    def test_section_fields_have_translations(self, strings_json: dict) -> None:
        """Test that all fields in each section have translations inside the section."""
        sections = self._get_options_init_step(strings_json)["sections"]

        for section_name, fields in self.EXPECTED_SECTIONS.items():
            section = sections[section_name]
            assert "data" in section, f"Section {section_name} missing 'data' for field labels"

            section_data = section["data"]
            for field in fields:
                assert field in section_data, (
                    f"Field '{field}' missing translation in section '{section_name}'. "
                    f"Field translations must be nested inside the section, not at the step level."
                )
                # Ensure the translation is not just the raw key
                assert section_data[field] != field, (
                    f"Field '{field}' in section '{section_name}' has raw key as label"
                )

    def test_section_fields_have_descriptions(self, strings_json: dict) -> None:
        """Test that all fields have data_description for help text."""
        sections = self._get_options_init_step(strings_json)["sections"]

        for section_name, fields in self.EXPECTED_SECTIONS.items():
            section = sections[section_name]
            assert "data_description" in section, (
                f"Section {section_name} missing 'data_description' for help text"
            )

            section_descriptions = section["data_description"]
            for field in fields:
                assert field in section_descriptions, (
                    f"Field '{field}' missing data_description in section '{section_name}'"
                )

    def test_no_orphaned_step_level_data(self, strings_json: dict) -> None:
        """Test that options.step.init does not have step-level 'data' key.

        When using sections, field translations should be inside each section,
        not at the step level. Step-level 'data' is ignored for sectioned forms.
        """
        init_step = self._get_options_init_step(strings_json)

        # With sections, there should be no step-level data/data_description
        # (they would be ignored anyway)
        if "sections" in init_step:
            assert "data" not in init_step, (
                "Step-level 'data' found in options.step.init with sections. "
                "Field translations should be inside each section, not at step level."
            )
            assert "data_description" not in init_step, (
                "Step-level 'data_description' found in options.step.init with sections. "
                "Field descriptions should be inside each section."
            )


class TestTranslationParity:
    """Test that strings.json and translations/en.json have matching structure."""

    @pytest.mark.parametrize(
        "locale_fixture",
        ["translations_en_json", "translations_nl_json", "translations_fr_json"],
    )
    def test_options_structure_matches(
        self,
        strings_json: dict,
        locale_fixture: str,
        request: pytest.FixtureRequest,
    ) -> None:
        """Test that options structure matches between strings.json and locales."""
        locale_json = request.getfixturevalue(locale_fixture)
        strings_options = strings_json["options"]["step"]["init"]
        locale_options = locale_json["options"]["step"]["init"]

        assert set(strings_options.get("sections", {}).keys()) == set(
            locale_options.get("sections", {}).keys()
        ), f"Section names differ between strings.json and {locale_fixture}"

        for section_name in strings_options.get("sections", {}):
            strings_section = strings_options["sections"][section_name]
            locale_section = locale_options["sections"][section_name]

            strings_data_keys = set(strings_section.get("data", {}).keys())
            locale_data_keys = set(locale_section.get("data", {}).keys())
            assert strings_data_keys == locale_data_keys, (
                f"Field keys in section '{section_name}' differ: "
                f"strings.json has {strings_data_keys}, "
                f"{locale_fixture} has {locale_data_keys}"
            )

    def test_config_flow_steps_match(self, strings_json: dict, translations_en_json: dict) -> None:
        """Test that config flow steps match between strings.json and en.json."""
        strings_steps = set(strings_json["config"]["step"].keys())
        en_steps = set(translations_en_json["config"]["step"].keys())
        assert strings_steps == en_steps, (
            f"Config flow steps differ: strings.json has {strings_steps}, en.json has {en_steps}"
        )

    def test_error_keys_match(self, strings_json: dict, translations_en_json: dict) -> None:
        """Test that error keys match between strings.json and en.json."""
        strings_errors = set(strings_json["config"]["error"].keys())
        en_errors = set(translations_en_json["config"]["error"].keys())
        assert strings_errors == en_errors, (
            f"Error keys differ: strings.json has {strings_errors}, en.json has {en_errors}"
        )

    def test_abort_keys_match(self, strings_json: dict, translations_en_json: dict) -> None:
        """Test that abort keys match between strings.json and en.json."""
        strings_aborts = set(strings_json["config"]["abort"].keys())
        en_aborts = set(translations_en_json["config"]["abort"].keys())
        assert strings_aborts == en_aborts, (
            f"Abort keys differ: strings.json has {strings_aborts}, en.json has {en_aborts}"
        )


class TestUpsTranslations:
    """UPS must have translated labels rather than raw keys."""

    def test_operating_mode_select_includes_ups(
        self, strings_json: dict, translations_en_json: dict
    ) -> None:
        """Operating-mode select translates ups."""
        for payload in (strings_json, translations_en_json):
            state = payload["entity"]["select"]["operating_mode"]["state"]
            assert state["ups"] == "UPS"

    def test_device_mode_sensor_includes_ups(
        self, strings_json: dict, translations_en_json: dict
    ) -> None:
        """Device-mode sensor translates ups."""
        for payload in (strings_json, translations_en_json):
            state = payload["entity"]["sensor"]["device_mode"]["state"]
            assert state["ups"] == "UPS"

    def test_mode_not_supported_exception_exists(
        self, strings_json: dict, translations_en_json: dict
    ) -> None:
        """Unsupported-mode writes have a translated exception."""
        assert "mode_not_supported" in strings_json["exceptions"]
        assert "mode_not_supported" in translations_en_json["exceptions"]


class TestLocaleKeyParity:
    """Shipped locales keep the English key tree and placeholder names."""

    @pytest.mark.parametrize(
        "locale_fixture",
        ["translations_nl_json", "translations_fr_json"],
    )
    def test_keys_and_placeholders_match_english(
        self,
        translations_en_json: dict,
        locale_fixture: str,
        request: pytest.FixtureRequest,
    ) -> None:
        """Locale files use the same keys and {placeholder} names as English."""
        locale_json = request.getfixturevalue(locale_fixture)
        english = _translation_leaves(translations_en_json)
        locale = _translation_leaves(locale_json)

        missing = sorted(set(english) - set(locale))
        extra = sorted(set(locale) - set(english))
        assert not missing and not extra, (
            f"{locale_fixture} keys differ from en.json: missing {missing}, extra {extra}"
        )

        mismatches = [
            path
            for path, text in locale.items()
            if set(_PLACEHOLDER_RE.findall(text)) != set(_PLACEHOLDER_RE.findall(english[path]))
        ]
        assert mismatches == [], (
            f"{locale_fixture} placeholder names differ from en.json: {mismatches}"
        )
