"""Typed view on the spot's raw DTOs.

Field indices refer to the wire order of firmware V2.08 (see layouts.py) and
were mapped by comparing live data with the spot's own web UI.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .gwt import GwtObject, JInteger, JShort, unbox


class OperatingMode(StrEnum):
    """Betriebsarten as used by the spot."""

    OFF = "aus"
    SCHEDULE = "wochenplan"
    NORMAL = "normalbetrieb"
    AUTO = "automatik"
    SUMMER = "sommer"
    PARTY = "party"
    AWAY = "abwesenheit"
    SUPPLY = "zuluft"
    EXHAUST = "fortluft"
    HUMIDITY = "feuchteabluft"
    AIR_QUALITY = "luftguete"


FAN_LEVEL_MIN = 0
FAN_LEVEL_MAX = 4

# The spot only accepts a fan level while a manual mode is active ("aus" and
# "wochenplan" are rejected with a misleading "no permission" error).
MODES_WITHOUT_FAN_LEVEL = {OperatingMode.OFF, OperatingMode.SCHEDULE}
# Sensor driven modes forbid the extreme levels (web UI rule).
MODES_WITHOUT_EXTREME_LEVELS = {OperatingMode.AIR_QUALITY, OperatingMode.HUMIDITY}

_ALL_TYPES = {1, 2, 3, 10, 11, 20, 21, 23}
_NOT_EXHAUST_ONLY = _ALL_TYPES - {23}
# Which device types support which mode (from the web UI, firmware V2.08).
MODE_DEVICE_TYPES: dict[str, set[int]] = {
    OperatingMode.OFF: _ALL_TYPES,
    OperatingMode.SCHEDULE: _ALL_TYPES,
    OperatingMode.EXHAUST: _ALL_TYPES,
    OperatingMode.HUMIDITY: _ALL_TYPES,
    OperatingMode.SUPPLY: _NOT_EXHAUST_ONLY,
    OperatingMode.AWAY: _NOT_EXHAUST_ONLY,
    OperatingMode.NORMAL: _NOT_EXHAUST_ONLY,
    OperatingMode.AIR_QUALITY: _NOT_EXHAUST_ONLY,
    OperatingMode.SUMMER: {10, 11},
    OperatingMode.PARTY: {1, 2, 3},
    OperatingMode.AUTO: {1, 2, 3},
}


class R:
    """Indices in UserRechteLueftungsgeraete (per-device user rights, 1 = allowed)."""

    MODE: dict[str, int] = {
        OperatingMode.AWAY: 1,
        OperatingMode.OFF: 2,
        OperatingMode.AUTO: 3,
        OperatingMode.HUMIDITY: 4,
        OperatingMode.EXHAUST: 5,
        OperatingMode.AIR_QUALITY: 6,
        OperatingMode.NORMAL: 7,
        OperatingMode.PARTY: 8,
        OperatingMode.SUMMER: 9,
        OperatingMode.SCHEDULE: 10,
        OperatingMode.SUPPLY: 11,
    }
    FAN_LEVEL = 14
    FAN_LEVEL_0 = 15  # .. 19 for level 4
    UID = 20
    SCHEDULE = 24  # wochenplan_zeitplan (may edit the weekly schedule)


class UR:
    """Indices in UserRechte (general user rights, UserSession field 20). Names from docs/field-names.md."""

    ACKNOWLEDGE_MESSAGES = 2  # fehler_meldungen_quitieren (delete messages, reset the filter counter)


class FM:
    """Indices in Fehlermeldung (a spot message). Names from docs/field-names.md."""

    CODE = 1  # fehlercode
    VENTILATOR_UID = 2  # lueftungsgeraet_uid
    SERIAL = 3  # seriennr (independent cross-check of the device assignment)
    UID = 5  # uid
    ACKNOWLEDGEABLE = 6  # wegquitierbar (1 = the user may delete it)


FILTER_CHANGE_MESSAGE = "FILTERWECHSEL"


class LG:
    """Indices in Lueftungsgeraet (15 fields). Names from docs/field-names.md."""

    ADDRESS = 0  # adresse (radio address, not the serial number)
    OPERATING_HOURS = 1  # betriebsstunden (hours since last filter change)
    NAME = 2  # bezeichnung
    PARTNER_UID = 5  # paarisch_zugehoerig_zu_lg_uid (DUO partner device)
    PARAMS = 6  # parameter
    ROOM_TYPE = 8  # raumart_string
    SERIAL = 10  # seriennr
    UID = 12  # uid
    DWELLING = 13  # wohneinheit_string


class P:
    """Indices in LueftungsgeraetParameter (155 fields). Names from docs/field-names.md.

    Index == GWT wire position == alphabetical order of the Java field name.
    """

    # 13-15, 17, 19-23: operating mode settings, see MODE_SETTINGS
    MODE_SET = 26  # betriebsart: set mode (incl. 'wochenplan' / 'aus')
    MODE_CONFIRMED = 27  # betriebsart_ist: mode the device confirmed by radio
    MODE_SCHEDULE = 28  # betriebsart_wochenplan: mode the weekly schedule dictates
    HUMIDITY = 29  # feuchte1
    HUMIDITY_SENSOR_OK = 31  # feuchtesensor1_ok
    HUMIDITY_2 = 30  # feuchte2
    FILTER_INTERVAL = 33  # filterwechselintervall (hours, sign encodes "reset pending")
    FROST_ALARM = 34  # frost_alarm
    SCHEDULES = 54  # liste_zeitplaene
    FAN_LEVEL_ACTUAL = 108  # luefter_stufe_ist (confirmed by the device)
    FAN_LEVEL = 109  # luefter_stufe_soll: target level, written to change the speed
    DEVICE_TYPE = 110  # luefter_typ
    AMPEL_THRESHOLD_MODERATE = 112  # luftguete_ampel_rauchsensor_innen_wert1
    AMPEL_THRESHOLD_POOR = 113  # luftguete_ampel_rauchsensor_innen_wert2
    AIR_SENSOR_OK = 118  # rauchsensor_innen_ok
    AIR_QUALITY = 119  # rauchsensor_innen_wert (inner air/smoke sensor reading)
    SIGNAL = 127  # signalstaerke
    TEMP_INT = 132  # temperatur1
    TEMP1_ALARM = 133  # temperatur1_alarm
    TEMP_FRAC = 134  # temperatur1_nachkomma
    TEMP_SENSOR_OK = 135  # temperatur1_ok
    TEMP2_INT = 136  # temperatur2
    TEMP2_ALARM = 137  # temperatur2_alarm
    TEMP2_FRAC = 138  # temperatur2_nachkomma
    TEMP2_SENSOR_OK = 139  # temperatur2_ok


DEVICE_TYPES = {
    1: "DUO-Live",
    2: "DUO-Live Silent (Links)",
    3: "DUO-Live Silent (Rechts)",
    10: "DUO-Smart",
    11: "DUO-Smart Silent",
    20: "MONO-Smart",
    21: "MONO-Smart Silent",
    23: "MONO-Smart Silent Abluft",
    30: "Repeater",
}
DEVICE_TYPE_REPEATER = 30

class Z:
    """Indices in Zeitplan (28 fields, one weekday). Names from docs/field-names.md."""

    ACTIVE = 0  # aktiv1 .. aktiv5 -> 0 .. 4
    MODE = 5  # betriebsart1 .. betriebsart5 -> 5 .. 9
    LEVEL = 10  # luefter_stufe1 .. luefter_stufe5 -> 10 .. 14
    PARAMS_UID = 15  # lueftungsgeraete_parameter_uid
    UID = 16  # uid
    WEEKDAY = 17  # wochentag ('mo' .. 'so')
    END = 18  # zeitspanne1_bis; slot n (0-based): 18 + 2n
    START = 19  # zeitspanne1_von; slot n (0-based): 19 + 2n


WEEKDAYS = ("mo", "di", "mi", "do", "fr", "sa", "so")  # values of Zeitplan.wochentag, Monday first
SCHEDULE_SLOTS = 5
DAY_END = "23:59"  # the spot has no 24:00; a slot ending the day ends at 23:59:00


def _minutes(t: str) -> int:
    """'HH:MM' or 'HH:MM:SS' -> minutes since midnight; ValueError if invalid."""
    parts = t.split(":")
    if len(parts) not in (2, 3) or not all(p.isdigit() and len(p) == 2 for p in parts):
        raise ValueError(f"invalid time {t!r}, expected HH:MM")
    h, m = int(parts[0]), int(parts[1])
    if h == 24 and m == 0 and (len(parts) == 2 or parts[2] == "00"):
        return 24 * 60  # accepted as end of day, stored as 23:59
    if not (0 <= h <= 23 and 0 <= m <= 59) or (len(parts) == 3 and int(parts[2]) > 59):
        raise ValueError(f"invalid time {t!r}, expected HH:MM")
    return h * 60 + m


def _hhmm(minutes: int) -> str:
    minutes = min(minutes, 23 * 60 + 59)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


@dataclass(frozen=True)
class ScheduleSlot:
    """One active time slot of a weekday: from `start` to `end` ('HH:MM') run `mode` at `level`."""

    start: str
    end: str
    mode: str
    level: int

    def as_dict(self) -> dict[str, Any]:
        return {"start": self.start, "end": self.end, "mode": self.mode, "level": self.level}


AIR_QUALITY_GOOD = "good"
AIR_QUALITY_MODERATE = "moderate"
AIR_QUALITY_POOR = "poor"


def _v(obj: GwtObject, idx: int) -> Any:
    return unbox(obj.fields[idx])


def _temp(p: GwtObject, i: int, f: int) -> float | None:
    whole, frac = _v(p, i), _v(p, f)
    if whole is None:
        return None
    frac = max(0, min(99, frac or 0))
    return round(whole + (frac / 100 if whole >= 0 else -frac / 100), 1)


@dataclass(frozen=True)
class ModeSetting:
    """One value of an operating mode's settings dialog in the web UI."""

    key: str
    mode: str
    index: int  # field in LueftungsgeraetParameter
    minimum: int
    maximum: int
    integer: bool = False  # java.lang.Integer instead of Short
    unit: str | None = None


# Settings per operating mode, mapped from the web UI's dialogs (firmware V2.08).
# All values of one mode are saved together.
MODE_SETTINGS: tuple[ModeSetting, ...] = (
    # "Wenn Abluftfeuchtigkeit über X % steigt, wird die Lüfterstufe um N erhöht;
    #  über Y % vorübergehend Fortluft (Stufe 3); unter Z % wieder normale Stufe"
    ModeSetting("humidity_rise", OperatingMode.HUMIDITY, 13, 0, 100, unit="%"),
    ModeSetting("humidity_fall", OperatingMode.HUMIDITY, 14, 0, 100, unit="%"),
    ModeSetting("humidity_exhaust", OperatingMode.HUMIDITY, 15, 0, 100, unit="%"),
    ModeSetting("humidity_steps", OperatingMode.HUMIDITY, 17, 1, 3),
    # "Wenn Luftgüte über X steigt, wird die Lüfterstufe um 1 erhöht; unter Y wieder normal"
    ModeSetting("air_quality_rise", OperatingMode.AIR_QUALITY, 20, 0, 65535, integer=True),
    ModeSetting("air_quality_fall", OperatingMode.AIR_QUALITY, 21, 0, 65535, integer=True),
    # "Wenn Abluftfeuchtigkeit unter X % fällt, wird auf Betriebsart Automatik gewechselt"
    ModeSetting("exhaust_humidity_fall", OperatingMode.EXHAUST, 19, 0, 100, unit="%"),
    # "für X Stunden Lüfterstufe N, danach ist die Betriebsart Automatik aktiv"
    ModeSetting("party_duration", OperatingMode.PARTY, 22, 1, 24, unit="h"),
    ModeSetting("party_level", OperatingMode.PARTY, 23, 1, 4),
)
MODE_SETTINGS_BY_KEY = {s.key: s for s in MODE_SETTINGS}

# value of the first key must be higher than the value of the second (web UI rules)
_MUST_BE_HIGHER = (
    ("humidity_rise", "humidity_fall"),
    ("humidity_exhaust", "humidity_rise"),
    ("air_quality_rise", "air_quality_fall"),
)


def validate_mode_settings(values: dict[str, int]) -> None:
    """Raise ValueError if values violate the web UI's rules."""
    for key, value in values.items():
        s = MODE_SETTINGS_BY_KEY[key]
        if not s.minimum <= value <= s.maximum:
            raise ValueError(f"{key} must be between {s.minimum} and {s.maximum}")
    for higher, lower in _MUST_BE_HIGHER:
        if higher in values and lower in values and values[higher] <= values[lower]:
            raise ValueError(f"{higher} ({values[higher]}) must be higher than {lower} ({values[lower]})")


@dataclass
class Ventilator:
    """One Lüftungsgerät connected to the spot."""

    raw: GwtObject
    rights: GwtObject | None = None  # UserRechteLueftungsgeraete of the logged-in user

    @property
    def params(self) -> GwtObject:
        return self.raw.fields[LG.PARAMS]

    def p(self, idx: int) -> Any:
        return _v(self.params, idx)

    # identity -----------------------------------------------------------
    @property
    def uid(self) -> int:
        return _v(self.raw, LG.UID)

    @property
    def serial(self) -> str:
        """Serial number; used as the Home Assistant unique_id.

        The fallback stays the radio address (as before this constant was renamed) so
        the unique_id of an existing install never changes, and because the address is
        a stable device property while the uid is only a database row id.
        """
        return _v(self.raw, LG.SERIAL) or str(_v(self.raw, LG.ADDRESS))

    @property
    def name(self) -> str:
        return _v(self.raw, LG.NAME) or f"Lüfter {self.uid}"

    @property
    def room_type(self) -> str | None:
        return _v(self.raw, LG.ROOM_TYPE) or None

    @property
    def dwelling(self) -> str | None:
        return _v(self.raw, LG.DWELLING) or None

    @property
    def partner_uid(self) -> int | None:
        return _v(self.raw, LG.PARTNER_UID)

    @property
    def device_type(self) -> int | None:
        return self.p(P.DEVICE_TYPE)

    @property
    def model(self) -> str:
        return DEVICE_TYPES.get(self.device_type or -1, f"Typ {self.device_type}")

    # state --------------------------------------------------------------
    @property
    def mode(self) -> str | None:
        return self.p(P.MODE_SET)

    @property
    def active_mode(self) -> str | None:
        """The mode actually in effect: under a weekly schedule the scheduled mode,
        otherwise the set mode."""
        if self.mode == OperatingMode.SCHEDULE:
            return self.p(P.MODE_SCHEDULE)
        return self.mode

    @property
    def fan_level(self) -> int | None:
        return self.p(P.FAN_LEVEL)

    @property
    def is_on(self) -> bool:
        return self.mode != OperatingMode.OFF or bool(self.fan_level)

    # sensors ------------------------------------------------------------
    @property
    def temperature(self) -> float | None:
        if self.p(P.TEMP_SENSOR_OK) == 0:
            return None
        return _temp(self.params, P.TEMP_INT, P.TEMP_FRAC)

    @property
    def temperature_2(self) -> float | None:
        if self.p(P.TEMP2_SENSOR_OK) == 0 or not self.p(P.TEMP2_INT):
            return None
        return _temp(self.params, P.TEMP2_INT, P.TEMP2_FRAC)

    @property
    def humidity(self) -> int | None:
        if self.p(P.HUMIDITY_SENSOR_OK) == 0:
            return None
        return self.p(P.HUMIDITY)

    @property
    def is_repeater(self) -> bool:
        return self.device_type == DEVICE_TYPE_REPEATER

    @property
    def sensors_active(self) -> bool:
        """The web UI hides sensor tiles while the effective mode is 'aus'."""
        return self.active_mode != OperatingMode.OFF and self.mode != OperatingMode.OFF

    @property
    def air_quality(self) -> int | None:
        if self.p(P.AIR_SENSOR_OK) != 1:
            return None
        value = self.p(P.AIR_QUALITY)
        return value if value is not None and value >= 0 else None

    @property
    def air_quality_level(self) -> str | None:
        value = self.air_quality
        if value is None:
            return None
        if value >= (self.p(P.AMPEL_THRESHOLD_POOR) or 1200):
            return AIR_QUALITY_POOR
        if value >= (self.p(P.AMPEL_THRESHOLD_MODERATE) or 800):
            return AIR_QUALITY_MODERATE
        return AIR_QUALITY_GOOD

    @property
    def signal(self) -> int | None:
        return self.p(P.SIGNAL)

    @property
    def operating_hours(self) -> int | None:
        return _v(self.raw, LG.OPERATING_HOURS)

    @property
    def filter_interval(self) -> int | None:
        value = self.p(P.FILTER_INTERVAL)
        return abs(value) if value is not None else None

    @property
    def filter_remaining_hours(self) -> int | None:
        if self.filter_interval is None or self.operating_hours is None:
            return None
        return self.filter_interval - self.operating_hours

    @property
    def filter_due(self) -> bool:
        remaining = self.filter_remaining_hours
        return remaining is not None and remaining <= 0

    @property
    def has_error(self) -> bool:
        return any(self.p(i) == 1 for i in (P.FROST_ALARM, P.TEMP1_ALARM, P.TEMP2_ALARM))

    # capabilities ---------------------------------------------------------
    def _right(self, idx: int) -> bool:
        if self.rights is None:
            return True  # unknown: let the spot decide
        return _v(self.rights, idx) == 1

    @property
    def allowed_modes(self) -> list[str]:
        """Modes this device type supports and the user may set (UI order)."""
        return [
            str(m)
            for m in OperatingMode
            if (self.device_type in MODE_DEVICE_TYPES[m] or self.device_type is None)
            and self._right(R.MODE[m])
        ]

    @property
    def can_set_fan_level(self) -> bool:
        return not self.is_repeater and self._right(R.FAN_LEVEL)

    def allowed_fan_levels(self, mode: str | None = None) -> list[int]:
        """Levels accepted in `mode` (default: the mode a level change will run in)."""
        if not self.can_set_fan_level:
            return []
        mode = mode or self.mode_for_fan_level
        return [
            lvl
            for lvl in range(FAN_LEVEL_MIN, FAN_LEVEL_MAX + 1)
            if self._right(R.FAN_LEVEL_0 + lvl)
            and not (mode in MODES_WITHOUT_EXTREME_LEVELS and lvl in (FAN_LEVEL_MIN, FAN_LEVEL_MAX))
        ]

    @property
    def mode_for_fan_level(self) -> str:
        """Mode the device has to be in for a fan level change."""
        if self.mode in MODES_WITHOUT_FAN_LEVEL or self.mode is None:
            allowed = self.allowed_modes
            for candidate in (OperatingMode.NORMAL, OperatingMode.EXHAUST):
                if candidate in allowed:
                    return candidate
            return OperatingMode.NORMAL
        return self.mode

    # mutation helpers (modify the raw DTO in place and return it) -------------
    def with_fan_level(self, level: int) -> GwtObject:
        if not FAN_LEVEL_MIN <= level <= FAN_LEVEL_MAX:
            raise ValueError(f"fan level must be {FAN_LEVEL_MIN}..{FAN_LEVEL_MAX}")
        if self.rights is not None and level not in self.allowed_fan_levels():
            raise ValueError(f"fan level {level} is not allowed for {self.name} in mode {self.mode_for_fan_level}")
        self.params.fields[P.FAN_LEVEL] = JShort(level)
        return self.raw

    def with_mode(self, mode: str) -> GwtObject:
        mode = str(OperatingMode(mode))
        if self.device_type is not None and mode not in self.allowed_modes:
            raise ValueError(f"mode {mode} is not available for {self.name} ({self.model})")
        self.params.fields[P.MODE_SET] = mode
        return self.raw

    # operating mode settings ------------------------------------------------
    def mode_settings(self, mode: str) -> dict[str, int | None]:
        """Current settings of one operating mode, e.g. 'feuchteabluft'."""
        return {s.key: self.p(s.index) for s in MODE_SETTINGS if s.mode == mode}

    @property
    def available_mode_settings(self) -> list[ModeSetting]:
        """Settings of the modes this device supports."""
        modes = set(self.allowed_modes)
        return [s for s in MODE_SETTINGS if s.mode in modes]

    def with_mode_settings(self, mode: str, changes: dict[str, int]) -> GwtObject:
        """Apply changes to one mode's settings (validated together with the rest)."""
        values = self.mode_settings(mode)
        unknown = set(changes) - set(values)
        if unknown:
            raise ValueError(f"not a setting of mode {mode}: {', '.join(sorted(unknown))}")
        values.update(changes)
        validate_mode_settings({k: v for k, v in values.items() if v is not None})
        for key, value in changes.items():
            s = MODE_SETTINGS_BY_KEY[key]
            self.params.fields[s.index] = JInteger(value) if s.integer else JShort(value)
        return self.raw

    # weekly schedule ------------------------------------------------------
    def _day_plans(self) -> dict[str, GwtObject]:
        plans = self.params.fields[P.SCHEDULES]
        items = getattr(plans, "items", None) or []
        return {_v(z, Z.WEEKDAY): z for z in items if isinstance(z, GwtObject)}

    @property
    def schedule(self) -> dict[str, list[ScheduleSlot]] | None:
        """Active slots per weekday ('mo' .. 'so'), sorted by start; None if the spot sent none."""
        plans = self._day_plans()
        if not plans:
            return None
        result: dict[str, list[ScheduleSlot]] = {}
        for day in WEEKDAYS:
            z = plans.get(day)
            slots = []
            for n in range(SCHEDULE_SLOTS if z is not None else 0):
                if _v(z, Z.ACTIVE + n) != 1:
                    continue
                slots.append(ScheduleSlot(
                    start=(_v(z, Z.START + 2 * n) or "00:00")[:5],
                    end=(_v(z, Z.END + 2 * n) or "00:00")[:5],
                    mode=_v(z, Z.MODE + n) or "",
                    level=_v(z, Z.LEVEL + n) or 0,
                ))
            result[day] = sorted(slots, key=lambda s: s.start)
        return result

    @property
    def can_edit_schedule(self) -> bool:
        return not self.is_repeater and self._right(R.SCHEDULE)

    @property
    def schedule_modes(self) -> list[str]:
        """Modes a schedule slot may use (the schedule cannot call itself)."""
        return [m for m in self.allowed_modes if m != OperatingMode.SCHEDULE]

    def validate_schedule_day(self, slots: list[ScheduleSlot]) -> list[ScheduleSlot]:
        """Check slots like the spot does; return them sorted, times normalized to HH:MM."""
        if len(slots) > SCHEDULE_SLOTS:
            raise ValueError(f"at most {SCHEDULE_SLOTS} time slots per day")
        checked = []
        for slot in slots:
            start, end = _minutes(slot.start), _minutes(slot.end)
            if start >= end:
                raise ValueError(f"slot {slot.start}-{slot.end}: start must be before end (no slot across midnight)")
            if slot.mode not in self.schedule_modes:
                raise ValueError(f"mode {slot.mode!r} is not available in a schedule for {self.name}")
            if slot.level not in self.allowed_fan_levels(slot.mode):
                raise ValueError(f"fan level {slot.level} is not allowed in mode {slot.mode} for {self.name}")
            checked.append(ScheduleSlot(_hhmm(start), _hhmm(end), slot.mode, slot.level))
        checked.sort(key=lambda s: s.start)
        for a, b in zip(checked, checked[1:]):
            if _minutes(b.start) < _minutes(a.end):
                raise ValueError(f"slots {a.start}-{a.end} and {b.start}-{b.end} overlap")
        return checked

    def with_schedule_day(self, day: str, slots: list[ScheduleSlot]) -> GwtObject:
        """Replace one weekday's slots. Unused slots are only deactivated (their times stay valid)."""
        if day not in WEEKDAYS:
            raise ValueError(f"unknown weekday {day!r}, expected one of {', '.join(WEEKDAYS)}")
        if self.rights is not None and not self.can_edit_schedule:
            raise ValueError(f"no permission to edit the weekly schedule of {self.name}")
        z = self._day_plans().get(day)
        if z is None:
            raise ValueError(f"the spot sent no schedule for {day} of {self.name}")
        checked = self.validate_schedule_day(slots)
        for n in range(SCHEDULE_SLOTS):
            if n < len(checked):
                slot = checked[n]
                z.fields[Z.ACTIVE + n] = JShort(1)
                z.fields[Z.START + 2 * n] = f"{slot.start}:00"
                z.fields[Z.END + 2 * n] = f"{slot.end}:00"
                z.fields[Z.MODE + n] = slot.mode
                z.fields[Z.LEVEL + n] = JShort(slot.level)
            else:
                z.fields[Z.ACTIVE + n] = JShort(0)
                # the spot checks the time format of inactive slots too
                for idx in (Z.START + 2 * n, Z.END + 2 * n):
                    try:
                        _minutes(z.fields[idx] or "")
                    except ValueError:
                        z.fields[idx] = "00:00:00"
        return self.raw

    def as_dict(self) -> dict[str, Any]:
        keys = (
            "uid", "serial", "name", "model", "room_type", "dwelling", "partner_uid",
            "mode", "active_mode", "fan_level", "temperature", "temperature_2", "humidity",
            "air_quality", "air_quality_level", "sensors_active", "signal", "operating_hours",
            "filter_interval", "filter_remaining_hours", "filter_due", "has_error",
            "allowed_modes", "can_set_fan_level",
        )  # fmt: skip
        return {k: getattr(self, k) for k in keys}


@dataclass(frozen=True)
class SpotInfo:
    name: str
    series: str | None
    serial: str


@dataclass
class SpotData:
    """Everything the integration polls in one go."""

    ventilators: dict[int, Ventilator]
    error_count: int | None
    firmware: str | None
    radio_firmware: str | None  # mk_version: version of the radio program DuoSpot (installed, not "available")
    read_path: str = "web_app"  # where this snapshot came from: "database" or "web_app"
