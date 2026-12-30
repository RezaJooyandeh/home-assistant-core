"""Tests for the outlet switches."""

from unittest.mock import MagicMock

from govee_ble_plug import AuthenticationError, H5082Outlet, PlugTimeoutError
import pytest
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from . import KEY, inject, service_info, setup_integration

LEFT = "switch.ihoment_h5082_0001_left_outlet"
RIGHT = "switch.ihoment_h5082_0001_right_outlet"


@pytest.mark.parametrize(
    ("flags", "left", "right"),
    [
        pytest.param(0x00, STATE_OFF, STATE_OFF, id="both_off"),
        pytest.param(0x01, STATE_OFF, STATE_ON, id="right_on"),
        pytest.param(0x02, STATE_ON, STATE_OFF, id="left_on"),
        pytest.param(0x03, STATE_ON, STATE_ON, id="both_on"),
    ],
)
async def test_states_from_advertisements(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    flags: int,
    left: str,
    right: str,
) -> None:
    """Each outlet follows its bit in the advertisement."""
    await setup_integration(hass, mock_config_entry)
    await inject(hass, service_info(flags=flags))
    assert hass.states.get(LEFT).state == left
    assert hass.states.get(RIGHT).state == right


async def test_unknown_until_reported(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Advertisements without state data leave the outlets unknown."""
    await setup_integration(hass, mock_config_entry)
    assert hass.states.get(LEFT).state == STATE_UNKNOWN
    assert hass.states.get(RIGHT).state == STATE_UNKNOWN


@pytest.mark.parametrize(
    ("service", "entity", "outlet", "on", "expected"),
    [
        pytest.param(
            SERVICE_TURN_ON, LEFT, H5082Outlet.LEFT, True, STATE_ON, id="left_on"
        ),
        pytest.param(
            SERVICE_TURN_OFF, RIGHT, H5082Outlet.RIGHT, False, STATE_OFF, id="right_off"
        ),
    ],
)
async def test_turn_on_off(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_plug: MagicMock,
    service: str,
    entity: str,
    outlet: H5082Outlet,
    on: bool,
    expected: str,
) -> None:
    """A command uses the stored key and shows the new state until the next report."""
    await setup_integration(hass, mock_config_entry, flags=0x01)
    await hass.services.async_call(
        SWITCH_DOMAIN, service, {ATTR_ENTITY_ID: entity}, blocking=True
    )
    mock_plug.set_outlet.assert_awaited_once_with(outlet, on, KEY)
    assert hass.states.get(entity).state == expected


async def test_report_replaces_assumed_state(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """An unchanged report after a command still replaces the assumed state."""
    await setup_integration(hass, mock_config_entry, flags=0x00)
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: LEFT}, blocking=True
    )
    assert hass.states.get(LEFT).state == STATE_ON

    await inject(hass, service_info(flags=0x00))
    assert hass.states.get(LEFT).state == STATE_OFF


async def test_command_failure(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_plug: MagicMock
) -> None:
    """A library error surfaces as a Home Assistant error and keeps the state."""
    await setup_integration(hass, mock_config_entry, flags=0x00)
    mock_plug.set_outlet.side_effect = PlugTimeoutError("no ack")
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: LEFT}, blocking=True
        )
    assert err.value.translation_key == "command_failed"
    assert hass.states.get(LEFT).state == STATE_OFF


async def test_rejected_key_starts_reauth(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_plug: MagicMock
) -> None:
    """A rejected key raises a clear error and asks the user to pair again."""
    await setup_integration(hass, mock_config_entry, flags=0x00)
    mock_plug.set_outlet.side_effect = AuthenticationError("rejected")
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: LEFT}, blocking=True
        )
    assert err.value.translation_key == "authentication_failed"
    [flow] = mock_config_entry.async_get_active_flows(hass, {SOURCE_REAUTH})
    assert flow["step_id"] == "reauth_confirm"
