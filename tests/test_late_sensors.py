"""Sensors that a switched-off device reports empty at startup (temperatur2 = 0)."""

from __future__ import annotations

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.variovent.pyvariovent.gwt import JShort
from custom_components.variovent.pyvariovent.models import P

from tests.test_integration import _setup


def _temperature_2_ids(hass: HomeAssistant) -> set[str]:
    return {
        e.unique_id
        for e in er.async_get(hass).entities.values()
        if e.platform == "variovent" and e.unique_id.endswith("_temperature_2")
    }


async def test_temperature_2_appears_when_the_value_does(hass: HomeAssistant, fake_spot) -> None:
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    before = _temperature_2_ids(hass)
    missing = [v for v in coordinator.data.ventilators.values()
               if f"{v.serial}_temperature_2" not in before and not v.is_repeater]
    assert missing, "fixture needs a device without temperatur2"
    v = missing[0]

    v.params.fields[P.TEMP2_INT] = JShort(20)
    v.params.fields[P.TEMP2_SENSOR_OK] = JShort(1)
    coordinator.async_set_updated_data(coordinator.data)
    await hass.async_block_till_done()

    after = _temperature_2_ids(hass)
    assert after == before | {f"{v.serial}_temperature_2"}
    # a second update must not add it twice
    coordinator.async_set_updated_data(coordinator.data)
    await hass.async_block_till_done()
    assert _temperature_2_ids(hass) == after


async def test_known_sensor_survives_a_restart_while_off(hass: HomeAssistant, fake_spot) -> None:
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    v = next(v for v in coordinator.data.ventilators.values()
             if not v.is_repeater and v.temperature_2 is None)
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "sensor", "variovent", f"{v.serial}_temperature_2", config_entry=entry,
        suggested_object_id="known_temperature_2",
    )

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.known_temperature_2")
    assert state is not None
    assert not state.attributes.get("restored")  # a live entity, not a leftover
    if not entry.runtime_data.data.ventilators[v.uid].sensors_active:
        assert state.state == STATE_UNAVAILABLE
