"""Button platform: "Filter changed" per ventilator."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import VarioventConfigEntry
from .entity import VarioventEntity
from .helpers import async_write


async def async_setup_entry(
    hass: HomeAssistant, entry: VarioventConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    # Only offered when the user may acknowledge messages: the spot refuses the reset otherwise.
    if not coordinator.client.may_acknowledge_messages:
        return
    async_add_entities(
        FilterChangedButton(coordinator, uid)
        for uid, v in coordinator.data.ventilators.items()
        if not v.is_repeater
    )


class FilterChangedButton(VarioventEntity, ButtonEntity):
    """Filter changed: acknowledge the filter-change message and reset the counter, like the web UI."""

    _attr_translation_key = "filter_changed"

    def __init__(self, coordinator, uid: int) -> None:
        super().__init__(coordinator, uid, "filter_changed")

    async def async_press(self) -> None:
        await async_write(self, lambda c: c.reset_filter(self.uid), lambda v: None)
