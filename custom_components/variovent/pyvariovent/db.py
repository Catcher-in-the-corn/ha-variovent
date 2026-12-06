"""Read the spot's state straight from its MySQL database (read-only).

The web app (Tomcat/GWT) and the radio program (DuoSpot) only talk through this database,
so it always holds the current state. Reading it directly avoids the web app's
one-session-per-user limit for polling. Writes still go through the web app.

The reader builds the very DTOs the web app would send (``Lueftungsgeraet`` with its
``LueftungsgeraetParameter`` and ``Zeitplan`` list), so everything downstream
(``models.Ventilator``) is unchanged. It reproduces what the web app's device-list read
does on top of the plain rows (derived from the server classes, see
docs/direct-db-architecture.md):

* room type and dwelling names come from the ``raumarten`` / ``wohneinheiten`` tables,
  ``lueftertyp_string`` is not selected and stays empty;
* a fixed set of service parameters (PWM tables, radio routes and thresholds, ...) is
  sent as 0;
* the filter interval is negated unless a ``FILTERWECHSEL`` message exists;
* without a relevant message (``anzahl >= relevante_anzahl``) of the matching kind, the
  sensor/fan "ok" flags are reported as 1 and the alarm flags as 0.

Only ``SELECT`` is ever sent. Use a database user that can do nothing else.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .dto_fields import LUEFTUNGSGERAET, LUEFTUNGSGERAETPARAMETER, ZEITPLAN
from .exceptions import DatabaseAuthError, DatabaseError, DatabaseUnreachable
from .gwt import GwtObject, JInteger, JList, JLong, JShort
from .layouts import PKG

_LOGGER = logging.getLogger(__name__)

DATABASE = "zsalivespotwebapp"
DEFAULT_PORT = 3306
TABLES = (
    "lueftungsgeraete",
    "lueftungsgeraete_parameter",
    "zeitplaene",
    "lueftungsgeraete_fehlermeldungen",
    "raumarten",
    "wohneinheiten",
    "kommunikation",
)

SIG_DEVICE = PKG + "Lueftungsgeraet/3252019805"
SIG_PARAMS = PKG + "LueftungsgeraetParameter/2221229652"
SIG_SCHEDULE = PKG + "Zeitplan/461838795"

# Service parameters the web app's device-list read always sends as 0.
ZEROED_IN_LIST_READ = frozenset(
    {
        "funk_nb_aktivierung_sec", "funk_nb_frostschutz_schwelle",
        "funk_nb_frostschutz_schwelle_wieder_einschalten", "funk_nb_ok_schwelle_vdiode",
        "funk_nb_pwm_aus_fuer_pa", "funk_rs_ok_schwelle", "funk_rs_reinigung_drehzahl_bq",
        "funk_rs_reinigung_drehzahl_pa", "funk_rs_reinigung_intervall_bei_alarm", "funk_rs_schwelle_alarm",
        "funk_rs_schwelle_kein_alarm", "funk_ts_schwelle_alarm",
        "kondenswasserschutz_erhoehung_stufe_prozent", "kondenswasserschutz_schwelle",
        "kondenswasserschutz_schwelle_aus",
        "luefter2_raus_stufe1_pwm", "luefter2_raus_stufe2_pwm", "luefter2_raus_stufe3_pwm",
        "luefter2_raus_stufe4_pwm", "luefter2_rein_stufe1_pwm", "luefter2_rein_stufe2_pwm",
        "luefter2_rein_stufe3_pwm", "luefter2_rein_stufe4_pwm", "luefter2_reserve_pwm", "luefter2_stufe0_pwm",
        "luefter_raus_stufe1_pwm", "luefter_raus_stufe2_pwm", "luefter_raus_stufe3_pwm",
        "luefter_raus_stufe4_pwm", "luefter_rein_stufe1_pwm", "luefter_rein_stufe2_pwm",
        "luefter_rein_stufe3_pwm", "luefter_rein_stufe4_pwm", "luefter_reserve_pwm", "luefter_stufe0_pwm",
        "route1", "route2", "route3", "route4", "route5",
        "silent_umschaltzeit_stufe1", "silent_umschaltzeit_stufe2", "silent_umschaltzeit_stufe3",
        "silent_umschaltzeit_stufe4",
        "zweitraumanschluss_bogen_pascal", "zweitraumanschluss_pascal_zu_pwm", "zweitraumanschluss_rohr_pascal",
    }
)

# Without a relevant message of this kind the web app forces these flags to this value.
MESSAGE_OVERRIDES: dict[str, tuple[int, tuple[str, ...]]] = {
    "RAUCHDEFEKT": (1, ("rauchsensor_aussen_ok", "rauchsensor_innen_ok")),
    "RAUCHALARM": (0, ("rauchsensor_aussen_alarm", "rauchsensor_innen_alarm")),
    "TEMPFEUCHTEDEFEKT": (
        1,
        ("temperatur1_ok", "temperatur2_ok", "temperatur3_ok", "feuchtesensor1_ok", "feuchtesensor2_ok"),
    ),
    "TEMPERATURALARM": (0, ("temperatur1_alarm", "temperatur2_alarm", "temperatur3_alarm")),
    "LUEFTERDEFEKT": (
        1,
        ("luefter1_ok", "luefter2_ok", "luefter_bq1_ok", "luefter_bq2_ok", "luefter_bq3_ok", "luefter_bq4_ok"),
    ),
    "FROSTALARM": (0, ("frost_alarm",)),
}
FILTER_MESSAGE = "FILTERWECHSEL"

_BOX = {"Integer": JInteger, "Short": JShort, "Long": JLong}


def _value(java: str, v: Any) -> Any:
    """A database value as the web app would put it into the DTO."""
    if v is None:
        return None
    if java in _BOX:
        return _BOX[java](int(v))
    if java == "String":
        if isinstance(v, dt.timedelta):  # TIME columns arrive as timedelta
            s = int(v.total_seconds())
            return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"
        if isinstance(v, (bytes, bytearray)):
            return v.decode("utf-8")
        if isinstance(v, Decimal):
            return str(v)
        return str(v)
    raise DatabaseError(f"unsupported field type {java}")


def _dto(sig: str, layout: tuple[tuple[str, str], ...], row: dict[str, Any], **extra: Any) -> GwtObject:
    fields = []
    for name, java in layout:
        if name in extra:
            fields.append(extra[name])
        else:
            fields.append(_value(java, row.get(name)))
    return GwtObject(sig, fields)


def build_device(
    device: dict[str, Any],
    params: dict[str, Any],
    schedules: list[dict[str, Any]],
    messages: list[dict[str, Any]],
    total: int,
) -> GwtObject:
    """One ``Lueftungsgeraet`` DTO from its rows, as the web app's device list sends it."""
    p = dict(params)
    for name in ZEROED_IN_LIST_READ:
        p[name] = 0
    relevant = {m["fehlercode"].upper() for m in messages if m["anzahl"] >= m["relevante_anzahl"]}
    for code, (value, names) in MESSAGE_OVERRIDES.items():
        if code not in relevant:
            for name in names:
                p[name] = value
    if p.get("filterwechselintervall") is not None and not any(
        m["fehlercode"].upper() == FILTER_MESSAGE for m in messages
    ):
        p["filterwechselintervall"] = -int(p["filterwechselintervall"])
    plans = JList([_dto(SIG_SCHEDULE, ZEITPLAN, z) for z in schedules])
    parameter = _dto(SIG_PARAMS, LUEFTUNGSGERAETPARAMETER, p, liste_zeitplaene=plans)
    return _dto(
        SIG_DEVICE,
        LUEFTUNGSGERAET,
        device,
        lueftertyp_string="",
        parameter=parameter,
        totalLueftungsgeraeteCount=JInteger(total),
    )


@dataclass
class DatabaseSnapshot:
    devices: list[GwtObject]
    error_count: int
    firmware: str | None
    radio_firmware: str | None


class SpotDatabase:
    """Read-only access to the spot's MySQL database (PyMySQL, run in a worker thread)."""

    def __init__(self, host: str, username: str, password: str, port: int = DEFAULT_PORT, timeout: float = 10):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.timeout = timeout

    async def read(self, uids: set[int] | None = None) -> DatabaseSnapshot:
        """Devices (only ``uids`` if given), relevant message count and firmware versions."""
        return await asyncio.to_thread(self._read, uids)

    async def check(self) -> None:
        """Connect and read one row of every table used; raises on missing access."""
        await asyncio.to_thread(self._check)

    # ------------------------------------------------------------------ blocking part

    def _connect(self):
        import pymysql  # imported lazily: only needed when the database path is configured

        try:
            return pymysql.connect(
                host=self.host,
                port=self.port,
                user=self.username,
                password=self.password,
                database=DATABASE,
                charset="utf8",
                cursorclass=pymysql.cursors.DictCursor,
                connect_timeout=self.timeout,
                read_timeout=self.timeout,
                autocommit=True,
            )
        except pymysql.err.OperationalError as err:
            code = err.args[0] if err.args else None
            if code in (1044, 1045):  # access denied for user / to database
                raise DatabaseAuthError(f"database {self.host}:{self.port}: {err.args[-1]}") from err
            raise DatabaseUnreachable(f"database {self.host}:{self.port}: {err.args[-1]}") from err

    @staticmethod
    def _rows(cur, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
        cur.execute(sql, args)
        return list(cur.fetchall())

    def _check(self) -> None:
        import pymysql

        conn = self._connect()
        try:
            with conn.cursor() as cur:
                for table in TABLES:
                    try:
                        cur.execute(f"SELECT * FROM `{table}` LIMIT 1")  # noqa: S608 - fixed table names
                        cur.fetchall()
                    except pymysql.err.MySQLError as err:
                        raise DatabaseAuthError(f"database: no read access to {table}: {err.args[-1]}") from err
        finally:
            conn.close()

    def _read(self, uids: set[int] | None) -> DatabaseSnapshot:
        import pymysql

        conn = self._connect()
        try:
            with conn.cursor() as cur:
                return self._snapshot(cur, uids)
        except pymysql.err.MySQLError as err:
            raise DatabaseError(f"database read failed: {err.args[-1]}") from err
        except (KeyError, ValueError, TypeError, ArithmeticError) as err:
            # unexpected rows or columns (other schema, odd value): the web app is still there
            raise DatabaseError(f"database content not understood: {type(err).__name__}: {err}") from err
        finally:
            conn.close()

    def _snapshot(self, cur, uids: set[int] | None) -> DatabaseSnapshot:
        devices = self._rows(
            cur,
            "SELECT lg.*, ra.bezeichnung AS raumart_string, we.bezeichnung AS wohneinheit_string "
            "FROM lueftungsgeraete lg "
            "LEFT JOIN raumarten ra ON ra.uid = lg.raumart_uid "
            "LEFT JOIN wohneinheiten we ON we.uid = lg.wohneinheit_uid "
            "ORDER BY lg.bezeichnung",
        )
        if uids is not None:
            devices = [d for d in devices if d["uid"] in uids]
        params = {p["lueftungsgeraete_uid"]: p for p in self._rows(cur, "SELECT * FROM lueftungsgeraete_parameter")}
        schedules: dict[int, list[dict[str, Any]]] = {}
        for z in self._rows(cur, "SELECT * FROM zeitplaene ORDER BY uid"):
            schedules.setdefault(z["lueftungsgeraete_parameter_uid"], []).append(z)
        messages: dict[int, list[dict[str, Any]]] = {}
        for m in self._rows(
            cur, "SELECT lueftungsgeraet_uid, fehlercode, anzahl, relevante_anzahl FROM lueftungsgeraete_fehlermeldungen"
        ):
            messages.setdefault(m["lueftungsgeraet_uid"], []).append(m)

        built = []
        for d in devices:
            p = params.get(d["uid"])
            if p is None:
                _LOGGER.debug("ventilator %s has no parameter row, skipped", d["uid"])
                continue
            built.append(build_device(d, p, schedules.get(p["uid"], []), messages.get(d["uid"], []), len(devices)))

        visible = {d["uid"] for d in devices}
        error_count = sum(
            1
            for uid, ms in messages.items()
            if uid in visible
            for m in ms
            if m["anzahl"] >= m["relevante_anzahl"]
        )
        system = self._rows(cur, "SELECT version_tw, version_mk FROM kommunikation WHERE lueftungsgeraete_uid = 0")
        firmware = radio = None
        if system:  # tw = web app, mk = radio program DuoSpot (both installed versions)
            firmware = system[0]["version_tw"] or None
            radio = system[0]["version_mk"] or None
        return DatabaseSnapshot(built, error_count, firmware, radio)
