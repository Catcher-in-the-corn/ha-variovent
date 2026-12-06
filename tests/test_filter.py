"""Filter changed button and the data source sensor (0.7.0)."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.variovent.const import CONF_DB_USERNAME, DOMAIN
from custom_components.variovent.pyvariovent import VarioventClient, VariventError

from tests.test_integration import USER_INPUT, _setup

RESET = "lueftungsgeraeteBetriebsstundenzaehlerReset"
DELETE = "fehlermeldungLoeschen"


@pytest.fixture(autouse=True)
def _count_matches_messages(fake_spot) -> None:  # noqa: ANN001
    fake_spot.count_follows_messages = True


def _writes(spot) -> list[tuple[str, int]]:  # noqa: ANN001
    return [(m, int(p[0][1])) for m, p in spot.calls if m in (RESET, DELETE)]


async def test_acknowledge_right_comes_from_the_session(fake_spot) -> None:
    client = VarioventClient("192.0.2.10", "admin", "secret")
    assert not client.may_acknowledge_messages  # no session yet
    await client.login()
    assert not client.may_acknowledge_messages  # session without UserRechte: unknown = not allowed
    fake_spot.session_rights = True
    await client.login()
    assert client.may_acknowledge_messages
    fake_spot.acknowledge_right = 0
    await client.login()
    assert not client.may_acknowledge_messages
    await client.close()


async def test_reset_filter_does_what_the_web_ui_does(fake_spot) -> None:
    """Delete the device's acknowledgeable FILTERWECHSEL messages, then reset its counter."""
    fake_spot.session_rights = True
    fake_spot.messages = [
        (17, 4, "FILTERWECHSEL", 1),  # this device: deleted
        (18, 6, "FILTERWECHSEL", 1),  # other device: kept
        (19, 4, "RAUCHALARM", 1),  # other message of this device: kept
        (20, 4, "filterwechsel", 0),  # not acknowledgeable: kept
    ]
    client = VarioventClient("192.0.2.10", "admin", "secret")
    await client.login()
    assert await client.reset_filter(4) == 1
    assert _writes(fake_spot) == [(DELETE, 17), (RESET, 4)]
    assert [m[0] for m in fake_spot.messages] == [18, 19, 20]
    await client.close()


async def test_reset_filter_keeps_a_message_whose_serial_does_not_match(fake_spot) -> None:
    """The layout of a live message is unverified: uid and serial must both name the device."""
    fake_spot.session_rights = True
    fake_spot.messages = [(17, 4, "FILTERWECHSEL", 1), (18, 4, "FILTERWECHSEL", 1)]
    fake_spot.message_serials = {17: "SOME-OTHER-DEVICE"}
    client = VarioventClient("192.0.2.10", "admin", "secret")
    await client.login()
    assert await client.reset_filter(4) == 1
    assert _writes(fake_spot) == [(DELETE, 18), (RESET, 4)]
    await client.close()


async def test_reset_filter_finds_a_message_beyond_the_first_page(fake_spot) -> None:
    fake_spot.session_rights = True
    fake_spot.messages = [(1000 + i, 6, "RAUCHALARM", 1) for i in range(450)] + [(17, 4, "FILTERWECHSEL", 1)]
    client = VarioventClient("192.0.2.10", "admin", "secret")
    await client.login()
    assert await client.reset_filter(4) == 1
    assert _writes(fake_spot) == [(DELETE, 17), (RESET, 4)]
    await client.close()


async def test_reset_filter_refuses_when_not_all_messages_could_be_read(fake_spot) -> None:
    """If the spot counts more messages than were read, do not reset on an incomplete search."""
    fake_spot.session_rights = True
    fake_spot.messages = [(17, 4, "FILTERWECHSEL", 1)]
    fake_spot.count_follows_messages = False  # the fixture counts more messages than the list holds
    client = VarioventClient("192.0.2.10", "admin", "secret")
    await client.login()
    with pytest.raises(VariventError):
        await client.reset_filter(4)
    assert _writes(fake_spot) == []
    await client.close()


def test_fehlermeldung_wire_form() -> None:
    """A message as the spot sends it (hand-written, anonymized) decodes to the documented indices."""
    from custom_components.variovent.pyvariovent.gwt import SIG_DATE, SIG_INTEGER, SIG_SHORT, parse_response
    from custom_components.variovent.pyvariovent.layouts import PKG
    from custom_components.variovent.pyvariovent.models import FM

    sig = PKG + "Fehlermeldung/4068454655"
    strings = [sig, SIG_INTEGER, SIG_SHORT, SIG_DATE, "Filterwechsel", "FILTERWECHSEL", "SN-TEST-4", "WE 1"]
    # read order (the reader walks the array backwards): sig, then the 9 fields in wire order
    read_order = [1, 5, 6, 2, 4, 7, 2, 1, 2, 17, 3, 1, 8, 4, 0]
    body = "//OK[" + ",".join(map(str, reversed(read_order))) + ",[" + ",".join(f'"{s}"' for s in strings) + "],0,7]"
    m = parse_response(body)
    assert m.fields[FM.CODE] == "FILTERWECHSEL"
    assert (m.fields[FM.VENTILATOR_UID], m.fields[FM.UID], m.fields[FM.ACKNOWLEDGEABLE]) == (4, 17, 1)
    assert m.fields[FM.SERIAL] == "SN-TEST-4"
    assert m.fields[4] == 1  # totalCount, not the uid


async def test_reset_filter_without_message_only_resets(fake_spot) -> None:
    fake_spot.session_rights = True
    client = VarioventClient("192.0.2.10", "admin", "secret")
    await client.login()
    assert await client.reset_filter(6) == 0
    assert _writes(fake_spot) == [(RESET, 6)]
    await client.close()


async def test_reset_filter_without_right_sends_nothing(fake_spot) -> None:
    fake_spot.session_rights = True
    fake_spot.acknowledge_right = 0
    fake_spot.messages = [(17, 4, "FILTERWECHSEL", 1)]
    client = VarioventClient("192.0.2.10", "admin", "secret")
    await client.login()
    with pytest.raises(VariventError):
        await client.reset_filter(4)
    assert _writes(fake_spot) == []
    await client.close()


def _buttons(hass: HomeAssistant) -> list[str]:
    return [e for e in hass.states.async_entity_ids("button") if e.endswith("_filter_changed")]


async def test_filter_buttons_only_with_the_right(hass: HomeAssistant, fake_spot) -> None:
    await _setup(hass)  # session without UserRechte
    assert _buttons(hass) == []


async def test_filter_buttons_not_offered_when_the_right_is_withdrawn(hass: HomeAssistant, fake_spot) -> None:
    fake_spot.session_rights = True
    fake_spot.acknowledge_right = 0  # UserRechte present, fehler_meldungen_quitieren = 0
    await _setup(hass)
    assert _buttons(hass) == []


async def test_filter_button_press(hass: HomeAssistant, fake_spot) -> None:
    fake_spot.session_rights = True
    await _setup(hass)
    buttons = _buttons(hass)
    assert len(buttons) == 7
    fake_spot.calls.clear()
    await hass.services.async_call("button", "press", {"entity_id": buttons[0]}, blocking=True)
    writes = _writes(fake_spot)
    assert len(writes) == 1 and writes[0][0] == RESET  # one device, nothing else sent


async def test_filter_button_reports_a_refusal(hass: HomeAssistant, fake_spot) -> None:
    fake_spot.session_rights = True
    await _setup(hass)
    fake_spot.denied = {RESET}
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("button", "press", {"entity_id": _buttons(hass)[0]}, blocking=True)


def _read_path(hass: HomeAssistant) -> str:
    [entity] = [e for e in hass.states.async_entity_ids("sensor") if e.endswith("_data_source")]
    return hass.states.get(entity).state


async def test_data_source_web_app(hass: HomeAssistant, fake_spot) -> None:
    await _setup(hass)
    assert _read_path(hass) == "web_app"


async def test_data_source_database(hass: HomeAssistant, fake_spot) -> None:
    from tests.test_db import FakeDatabase

    db = FakeDatabase()
    fake_spot.session_rights = True
    entry = MockConfigEntry(
        domain=DOMAIN, data=USER_INPUT, unique_id="0000000001", options={CONF_DB_USERNAME: "ha_read"}
    )
    entry.add_to_hass(hass)

    async def read(self, uids=None):  # noqa: ANN001
        return await db.read(uids)

    with patch("custom_components.variovent.pyvariovent.db.SpotDatabase.read", new=read):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert _read_path(hass) == "database"
