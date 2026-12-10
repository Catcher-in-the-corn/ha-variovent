"""Sensor platform."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    CONCENTRATION_PARTS_PER_MILLION,
    PERCENTAGE,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.components.sensor import DOMAIN as SENSOR_DOMAIN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .pyvariovent.models import (
    AIR_QUALITY_GOOD,
    AIR_QUALITY_MODERATE,
    AIR_QUALITY_POOR,
    SpotData,
    Ventilator,
)

from .const import SELECTABLE_MODES
from .coordinator import VarioventConfigEntry, VarioventCoordinator
from .entity import VarioventEntity, VarioventSpotEntity


def _not_repeater(v: Ventilator) -> bool:
    return not v.is_repeater


@dataclass(frozen=True, kw_only=True)
class VentilatorSensorDescription(SensorEntityDescription):
    value_fn: Callable[[Ventilator], Any]
    # Sensor values freeze while a device is switched off; the web UI hides them then.
    needs_active: bool = False
    exists_fn: Callable[[Ventilator], bool] = _not_repeater


VENTILATOR_SENSORS: tuple[VentilatorSensorDescription, ...] = (
    VentilatorSensorDescription(
        key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda v: v.temperature,
        needs_active=True,
    ),
    VentilatorSensorDescription(
        key="temperature_2",
        translation_key="temperature_2",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda v: v.temperature_2,
        needs_active=True,
        exists_fn=lambda v: v.temperature_2 is not None,
    ),
    VentilatorSensorDescription(
        key="humidity",
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda v: v.humidity,
        needs_active=True,
    ),
    VentilatorSensorDescription(
        key="air_quality",
        translation_key="air_quality",
        native_unit_of_measurement=CONCENTRATION_PARTS_PER_MILLION,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda v: v.air_quality,
        needs_active=True,
        exists_fn=lambda v: not v.is_repeater and v.air_quality is not None,
    ),
    VentilatorSensorDescription(
        key="air_quality_level",
        translation_key="air_quality_level",
        device_class=SensorDeviceClass.ENUM,
        options=[AIR_QUALITY_GOOD, AIR_QUALITY_MODERATE, AIR_QUALITY_POOR],
        value_fn=lambda v: v.air_quality_level,
        needs_active=True,
        exists_fn=lambda v: not v.is_repeater and v.air_quality is not None,
    ),
    VentilatorSensorDescription(
        key="active_mode",
        translation_key="active_mode",
        device_class=SensorDeviceClass.ENUM,
        options=SELECTABLE_MODES,
        value_fn=lambda v: v.active_mode if v.active_mode in SELECTABLE_MODES else None,
    ),
    VentilatorSensorDescription(
        key="filter_remaining",
        translation_key="filter_remaining",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        value_fn=lambda v: v.filter_remaining_hours,
    ),
    VentilatorSensorDescription(
        key="operating_hours",
        translation_key="operating_hours",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda v: v.operating_hours,
    ),
    VentilatorSensorDescription(
        key="signal",
        translation_key="signal",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda v: v.signal,
        exists_fn=lambda v: True,
    ),
)


@dataclass(frozen=True, kw_only=True)
class SpotSensorDescription(SensorEntityDescription):
    value_fn: Callable[[SpotData], Any]


SPOT_SENSORS: tuple[SpotSensorDescription, ...] = (
    SpotSensorDescription(
        key="error_count",
        translation_key="error_count",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.error_count,
    ),
    SpotSensorDescription(
        key="firmware_available",  # unique id kept from <= 0.5; it always was the radio program version
        translation_key="radio_firmware",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.radio_firmware,
    ),
    SpotSensorDescription(
        key="read_path",
        translation_key="read_path",
        device_class=SensorDeviceClass.ENUM,
        options=["database", "web_app"],
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.read_path,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VarioventConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    registry = er.async_get(hass)
    known = {
        e.unique_id
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        if e.domain == SENSOR_DOMAIN
    }
    added: set[str] = set()

    def new_sensors() -> list[SensorEntity]:
        # A device that is switched off reports some sensors as empty (temperatur2 = 0),
        # so judging only the first poll would drop them for good. A sensor is created when
        # its value shows up, or at once when it existed before (it then stays unavailable
        # while the device is off, rule 6).
        entities: list[SensorEntity] = []
        if coordinator.data is None:
            return entities
        for uid, v in coordinator.data.ventilators.items():
            for d in VENTILATOR_SENSORS:
                unique_id = f"{v.serial}_{d.key}"
                if unique_id in added or not (d.exists_fn(v) or unique_id in known):
                    continue
                added.add(unique_id)
                entities.append(VentilatorSensor(coordinator, uid, d))
        return entities

    async_add_entities([SpotSensor(coordinator, d) for d in SPOT_SENSORS] + new_sensors())

    @callback
    def _add_late_sensors() -> None:
        if late := new_sensors():
            async_add_entities(late)

    entry.async_on_unload(coordinator.async_add_listener(_add_late_sensors))


class VentilatorSensor(VarioventEntity, SensorEntity):
    """A value of one ventilator."""

    entity_description: VentilatorSensorDescription

    def __init__(
        self,
        coordinator: VarioventCoordinator,
        uid: int,
        description: VentilatorSensorDescription,
    ) -> None:
        super().__init__(coordinator, uid, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        if not self.entity_description.needs_active:
            return True
        v = self.ventilator
        return v is not None and v.sensors_active

    @property
    def native_value(self) -> Any:
        v = self.ventilator
        return self.entity_description.value_fn(v) if v else None


class SpotSensor(VarioventSpotEntity, SensorEntity):
    """A value of the spot itself."""

    entity_description: SpotSensorDescription

    def __init__(self, coordinator: VarioventCoordinator, description: SpotSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        data = self.coordinator.data
        return self.entity_description.value_fn(data) if data else None
