"""Calendar platform: the spot's weekly schedule of each ventilator, plus a service to change it."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import voluptuous as vol

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from .pyvariovent.models import SCHEDULE_SLOTS, WEEKDAYS, ScheduleSlot, Ventilator

from .const import DOMAIN, MODE_LABELS
from .coordinator import VarioventConfigEntry
from .entity import VarioventEntity
from .helpers import async_write

SERVICE_SET_SCHEDULE = "set_schedule"

SLOT_SCHEMA = vol.Schema(
    {
        vol.Required("start"): cv.string,
        vol.Required("end"): cv.string,
        vol.Required("mode"): cv.string,
        vol.Optional("level", default=1): vol.All(vol.Coerce(int), vol.Range(min=0, max=4)),
    }
)
SET_SCHEDULE_SCHEMA = {
    vol.Required("weekdays"): vol.All(cv.ensure_list, [vol.In(WEEKDAYS)], vol.Length(min=1)),
    vol.Required("slots"): vol.All(cv.ensure_list, [SLOT_SCHEMA], vol.Length(max=SCHEDULE_SLOTS)),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: VarioventConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        ScheduleCalendar(coordinator, uid)
        for uid, v in coordinator.data.ventilators.items()
        if not v.is_repeater and v.schedule is not None
    )
    entity_platform.async_get_current_platform().async_register_entity_service(
        SERVICE_SET_SCHEDULE, SET_SCHEDULE_SCHEMA, "async_set_schedule"
    )


# Event title with a fan level; the translated version is "exceptions.schedule_slot" in strings.json
# (the exceptions category is the one that holds message templates with placeholders).
DEFAULT_SLOT_FORMAT = "{mode} · Stufe {level}"


async def _async_titles(hass: HomeAssistant) -> tuple[dict[str, str], str]:
    """Mode names and slot title template in the language of Home Assistant.

    The mode names are the ones of the operating mode select; the German constants only
    remain as the fallback for a missing translation.
    """
    entity = await async_get_translations(hass, hass.config.language, "entity", {DOMAIN})
    exceptions = await async_get_translations(hass, hass.config.language, "exceptions", {DOMAIN})
    modes = {
        mode: entity.get(f"component.{DOMAIN}.entity.select.mode.state.{mode}", label)
        for mode, label in MODE_LABELS.items()
    }
    return modes, exceptions.get(f"component.{DOMAIN}.exceptions.schedule_slot.message", DEFAULT_SLOT_FORMAT)


def _summary(slot: ScheduleSlot, modes: dict[str, str], slot_format: str) -> str:
    label = modes.get(slot.mode, slot.mode)
    return label if slot.mode == "aus" else slot_format.format(mode=label, level=slot.level)


def _events_of_day(
    day: date, slots: list[ScheduleSlot], modes: dict[str, str], slot_format: str
) -> list[CalendarEvent]:
    events = []
    for slot in slots:
        start = datetime.combine(day, datetime.strptime(slot.start, "%H:%M").time(), dt_util.get_default_time_zone())
        if slot.end == "23:59":  # the spot's end of day: show the slot up to midnight
            end = datetime.combine(day + timedelta(days=1), datetime.min.time(), dt_util.get_default_time_zone())
        else:
            end = datetime.combine(day, datetime.strptime(slot.end, "%H:%M").time(), dt_util.get_default_time_zone())
        events.append(CalendarEvent(start=start, end=end, summary=_summary(slot, modes, slot_format)))
    return events


class ScheduleCalendar(VarioventEntity, CalendarEntity):
    """Wochenplan: read from the spot; change it with variovent.set_schedule."""

    _attr_translation_key = "schedule"

    def __init__(self, coordinator, uid: int) -> None:
        super().__init__(coordinator, uid, "schedule")
        self._modes = dict(MODE_LABELS)
        self._slot_format = DEFAULT_SLOT_FORMAT

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._modes, self._slot_format = await _async_titles(self.hass)

    def _events(self, start: datetime, end: datetime) -> list[CalendarEvent]:
        v = self.ventilator
        schedule = v.schedule if v else None
        if not schedule:
            return []
        events: list[CalendarEvent] = []
        day = dt_util.as_local(start).date() - timedelta(days=1)
        while day <= dt_util.as_local(end).date():
            events += _events_of_day(day, schedule[WEEKDAYS[day.weekday()]], self._modes, self._slot_format)
            day += timedelta(days=1)
        return [e for e in events if e.end > start and e.start < end]

    @property
    def event(self) -> CalendarEvent | None:
        """The slot running now, else the next one within a week."""
        now = dt_util.now()
        events = self._events(now, now + timedelta(days=7))
        return events[0] if events else None

    async def async_get_events(self, hass: HomeAssistant, start_date: datetime, end_date: datetime) -> list[CalendarEvent]:
        return self._events(start_date, end_date)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        v = self.ventilator
        schedule = v.schedule if v else None
        return {
            "schedule": {day: [s.as_dict() for s in slots] for day, slots in (schedule or {}).items()},
            "editable": bool(v and v.can_edit_schedule),
            "schedule_modes": v.schedule_modes if v else [],
        }

    async def async_set_schedule(self, weekdays: list[str], slots: list[dict[str, Any]]) -> None:
        """Replace the slots of the given weekdays (validated like the spot does)."""
        v = self.ventilator
        new = [ScheduleSlot(s["start"], s["end"], s["mode"], s["level"]) for s in slots]
        if v is not None:
            try:
                v.validate_schedule_day(new)  # fail before anything is sent
            except ValueError as err:
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="invalid_schedule", translation_placeholders={"error": str(err)}
                ) from err
        days = dict.fromkeys(weekdays, new)

        def optimistic(cached: Ventilator) -> None:
            for day in weekdays:
                cached.with_schedule_day(day, new)

        await async_write(self, lambda c: c.set_schedule(self.uid, days), optimistic)
