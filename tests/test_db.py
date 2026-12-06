"""The optional database read path: it must build exactly what the web app sends."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from custom_components.variovent.pyvariovent.client import SESSION_RIGHTS, VarioventClient, find_all
from custom_components.variovent.pyvariovent.db import (
    MESSAGE_OVERRIDES,
    ZEROED_IN_LIST_READ,
    DatabaseSnapshot,
    SpotDatabase,
    build_device,
)
from custom_components.variovent.pyvariovent.dto_fields import LUEFTUNGSGERAET, LUEFTUNGSGERAETPARAMETER, ZEITPLAN
from custom_components.variovent.pyvariovent.exceptions import (
    AuthError,
    CannotConnect,
    DatabaseAuthError,
    DatabaseError,
    DatabaseUnreachable,
)
from custom_components.variovent.pyvariovent.gwt import GwtObject, JInteger, JList, parse_response, unbox
from custom_components.variovent.pyvariovent.layouts import PKG
from custom_components.variovent.pyvariovent.models import LG, P, R

FIXTURES = Path(__file__).parent / "fixtures"


def _devices() -> list[GwtObject]:
    return find_all(parse_response((FIXTURES / "devices.txt").read_text(encoding="utf-8")), "Lueftungsgeraet")


def _row(obj: GwtObject, layout) -> dict[str, Any]:
    return {name: unbox(obj.fields[i]) for i, (name, _) in enumerate(layout)}


def _rows_of(device: GwtObject) -> tuple[dict, dict, list[dict], list[dict]]:
    """The database rows that the web app turned into this device (inverse of build_device)."""
    dev = _row(device, LUEFTUNGSGERAET)
    params = _row(device.fields[LG.PARAMS], LUEFTUNGSGERAETPARAMETER)
    params["lueftungsgeraete_uid"] = dev["uid"]
    del params["liste_zeitplaene"]
    plans = device.fields[LG.PARAMS].fields[54]
    schedules = [_row(z, ZEITPLAN) for z in (plans.items if plans else [])]
    messages = []
    if params["filterwechselintervall"] is not None and params["filterwechselintervall"] > 0:
        messages.append({"fehlercode": "FILTERWECHSEL", "anzahl": 1, "relevante_anzahl": 1})
    if params["filterwechselintervall"] is not None:
        params["filterwechselintervall"] = abs(params["filterwechselintervall"])  # stored positive
    return dev, params, schedules, messages


def _flat(v: Any, path: str = "", out: dict | None = None) -> dict:
    """Every leaf with its Java type, so Short vs Integer differences are caught too."""
    out = {} if out is None else out
    if isinstance(v, GwtObject):
        out[path + "#sig"] = v.sig
        for i, f in enumerate(v.fields):
            _flat(f, f"{path}.{i}", out)
    elif isinstance(v, JList):
        out[path + "#len"] = len(v.items)
        for i, f in enumerate(v.items):
            _flat(f, f"{path}[{i}]", out)
    else:
        out[path] = (type(v).__name__, v)
    return out


def test_dto_tables_match_the_models() -> None:
    """The generated field table and the hand-written indices agree (protection rule 2)."""
    assert len(LUEFTUNGSGERAET) == 15 and len(LUEFTUNGSGERAETPARAMETER) == 155 and len(ZEITPLAN) == 28
    assert LUEFTUNGSGERAET[LG.UID][0] == "uid" and LUEFTUNGSGERAET[LG.PARAMS][0] == "parameter"
    assert LUEFTUNGSGERAETPARAMETER[P.FAN_LEVEL][0] == "luefter_stufe_soll"
    assert LUEFTUNGSGERAETPARAMETER[P.FILTER_INTERVAL][0] == "filterwechselintervall"
    assert LUEFTUNGSGERAETPARAMETER[54][0] == "liste_zeitplaene"
    names = {n for n, _ in LUEFTUNGSGERAETPARAMETER}
    assert ZEROED_IN_LIST_READ <= names
    assert all(set(fields) <= names for _, fields in MESSAGE_OVERRIDES.values())


def test_rows_rebuild_the_web_app_dto() -> None:
    """Recorded web app devices -> their database rows -> build_device gives the same DTO."""
    devices = _devices()
    assert devices
    for device in devices:
        dev, params, schedules, messages = _rows_of(device)
        built = build_device(dev, params, schedules, messages, total=unbox(device.fields[11]))
        assert _flat(built) == _flat(device)


def test_raw_rows_rebuild_the_web_app_dto() -> None:
    """Rows as the database holds them, not as the web app already shows them.

    ``_rows_of`` takes the web app's output as the rows, so service fields are already 0 and the
    flags already forced. Here every field the web app rewrites on reading is put back to a raw
    value (service fields non-zero, flags in the opposite state); ``build_device`` must still
    produce exactly what the web app recorded.
    """
    for device in _devices():
        dev, params, schedules, messages = _rows_of(device)
        assert not [m for m in messages if m["fehlercode"] != "FILTERWECHSEL"]  # no alarm in the fixture
        for name in ZEROED_IN_LIST_READ:
            params[name] = 7
        for value, names in MESSAGE_OVERRIDES.values():
            for name in names:
                params[name] = 1 - value
        built = build_device(dev, params, schedules, messages, total=unbox(device.fields[11]))
        assert _flat(built) == _flat(device)


def _one(**param_overrides: Any) -> tuple[dict, dict]:
    device = _devices()[0]
    dev, params, _, _ = _rows_of(device)
    params.update(param_overrides)
    return dev, params


def _param(obj: GwtObject, name: str) -> Any:
    names = [n for n, _ in LUEFTUNGSGERAETPARAMETER]
    return unbox(obj.fields[LG.PARAMS].fields[names.index(name)])


def test_filter_interval_sign_follows_the_filter_message() -> None:
    dev, params = _one(filterwechselintervall=2160)
    assert _param(build_device(dev, params, [], [], 1), "filterwechselintervall") == -2160
    due = [{"fehlercode": "FILTERWECHSEL", "anzahl": 5, "relevante_anzahl": 1}]
    assert _param(build_device(dev, params, [], due, 1), "filterwechselintervall") == 2160


def test_alarm_flags_only_with_a_relevant_message() -> None:
    dev, params = _one(rauchsensor_innen_alarm=1, rauchsensor_innen_ok=0, frost_alarm=1)
    clean = build_device(dev, params, [], [], 1)
    assert _param(clean, "rauchsensor_innen_alarm") == 0
    assert _param(clean, "rauchsensor_innen_ok") == 1
    assert _param(clean, "frost_alarm") == 0

    pending = [{"fehlercode": "RAUCHALARM", "anzahl": 1, "relevante_anzahl": 3}]
    assert _param(build_device(dev, params, [], pending, 1), "rauchsensor_innen_alarm") == 0

    relevant = [
        {"fehlercode": "RAUCHALARM", "anzahl": 3, "relevante_anzahl": 3},
        {"fehlercode": "RAUCHDEFEKT", "anzahl": 1, "relevante_anzahl": 1},
        {"fehlercode": "FROSTALARM", "anzahl": 2, "relevante_anzahl": 1},
    ]
    alarm = build_device(dev, params, [], relevant, 1)
    assert _param(alarm, "rauchsensor_innen_alarm") == 1
    assert _param(alarm, "rauchsensor_innen_ok") == 0
    assert _param(alarm, "frost_alarm") == 1


def test_service_parameters_are_sent_as_zero() -> None:
    dev, params = _one(route1=634706922, luefter_rein_stufe1_pwm=147, funk_rs_schwelle_alarm=1500)
    built = build_device(dev, params, [], [], 1)
    assert _param(built, "route1") == 0
    assert _param(built, "luefter_rein_stufe1_pwm") == 0
    assert _param(built, "funk_rs_schwelle_alarm") == 0


def test_time_columns_become_strings() -> None:
    device = _devices()[0]
    dev, params, schedules, messages = _rows_of(device)
    assert schedules, "fixture device without schedule"
    schedules[0]["zeitspanne1_von"] = dt.timedelta(hours=7, minutes=5)
    built = build_device(dev, params, schedules, messages, 1)
    plan = built.fields[LG.PARAMS].fields[54].items[0]
    names = [n for n, _ in ZEITPLAN]
    assert plan.fields[names.index("zeitspanne1_von")] == "07:05:00"


# ---------------------------------------------------------------------- SpotDatabase


class FakeCursor:
    """Answers the reader's SELECTs from in-memory rows."""

    def __init__(self, tables: dict[str, list[dict]]) -> None:
        self.tables = tables
        self.sql: list[str] = []
        self._result: list[dict] = []

    def execute(self, sql: str, args: tuple = ()) -> None:
        self.sql.append(sql)
        if "FROM lueftungsgeraete lg" in sql:
            self._result = self.tables["devices"]
        elif "FROM lueftungsgeraete_parameter" in sql:
            self._result = self.tables["params"]
        elif "FROM zeitplaene" in sql:
            self._result = self.tables["schedules"]
        elif "FROM lueftungsgeraete_fehlermeldungen" in sql:
            self._result = self.tables["messages"]
        elif "FROM kommunikation" in sql:
            self._result = self.tables["system"]
        else:
            raise AssertionError(sql)

    def fetchall(self) -> list[dict]:
        return self._result


def _tables() -> dict[str, list[dict]]:
    tables: dict[str, list[dict]] = {"devices": [], "params": [], "schedules": [], "messages": [], "system": []}
    for device in _devices():
        dev, params, schedules, messages = _rows_of(device)
        tables["devices"].append(dev)
        tables["params"].append(params)
        tables["schedules"] += [dict(z, lueftungsgeraete_parameter_uid=params["uid"]) for z in schedules]
        tables["messages"] += [dict(m, lueftungsgeraet_uid=dev["uid"]) for m in messages]
    tables["system"] = [{"version_tw": "2.08", "version_mk": "2.09"}]
    return tables


def test_snapshot_reads_everything_with_select_only() -> None:
    tables = _tables()
    uids = [d["uid"] for d in tables["devices"]]
    tables["messages"].append({"lueftungsgeraet_uid": uids[0], "fehlercode": "RAUCHALARM", "anzahl": 1,
                               "relevante_anzahl": 5})  # not yet relevant: not counted
    cur = FakeCursor(tables)
    snap = SpotDatabase("192.0.2.10", "reader", "pw")._snapshot(cur, None)
    assert sorted(unbox(d.fields[LG.UID]) for d in snap.devices) == sorted(uids)
    assert snap.firmware == "2.08" and snap.radio_firmware == "2.09"
    filter_messages = sum(1 for m in tables["messages"] if m["fehlercode"] == "FILTERWECHSEL")
    assert snap.error_count == filter_messages
    assert all(s.lstrip().upper().startswith("SELECT") for s in cur.sql)


def test_snapshot_only_returns_permitted_devices() -> None:
    tables = _tables()
    keep = tables["devices"][0]["uid"]
    snap = SpotDatabase("192.0.2.10", "reader", "pw")._snapshot(FakeCursor(tables), {keep})
    assert [unbox(d.fields[LG.UID]) for d in snap.devices] == [keep]
    assert all(unbox(d.fields[11]) == 1 for d in snap.devices)  # total count of the visible list


class FakeConnection:
    def __init__(self, tables: dict[str, list[dict]]) -> None:
        self.cursor_ = FakeCursor(tables)
        self.closed = False

    def cursor(self) -> "FakeConnection":
        return self

    def __enter__(self) -> FakeCursor:
        return self.cursor_

    def __exit__(self, *exc: object) -> None:
        return None

    def close(self) -> None:
        self.closed = True


def _break_missing_column(tables: dict[str, list[dict]]) -> None:
    del tables["params"][0]["lueftungsgeraete_uid"]


def _break_bad_number(tables: dict[str, list[dict]]) -> None:
    tables["devices"][0]["bezeichnung"] = "x"
    tables["params"][0]["filterwechselintervall"] = "not a number"


def _break_bad_bytes(tables: dict[str, list[dict]]) -> None:
    tables["devices"][0]["bezeichnung"] = b"\xff\xfe"


@pytest.mark.parametrize("break_it", [_break_missing_column, _break_bad_number, _break_bad_bytes])
def test_unexpected_content_is_a_database_error(break_it) -> None:
    """Whatever the rows hold, a bad read must end in the web app fallback, not an unexpected error."""
    tables = _tables()
    break_it(tables)
    conn = FakeConnection(tables)
    db = SpotDatabase("192.0.2.10", "reader", "pw")
    with patch.object(db, "_connect", return_value=conn):
        with pytest.raises(DatabaseError):
            db._read(None)
    assert conn.closed


@pytest.mark.parametrize(
    ("code", "error"), [(1045, DatabaseAuthError), (1044, DatabaseAuthError), (2003, DatabaseUnreachable)]
)
def test_connect_errors_are_database_errors(code: int, error: type) -> None:
    import pymysql

    with patch("pymysql.connect", side_effect=pymysql.err.OperationalError(code, "nope")):
        with pytest.raises(error):
            SpotDatabase("192.0.2.10", "reader", "pw")._connect()
    # a database problem must never look like wrong spot credentials (protection rule 7)
    assert issubclass(error, DatabaseError) and not issubclass(error, (AuthError, CannotConnect))


# ---------------------------------------------------------------------- client


class FakeDatabase:
    def __init__(self) -> None:
        self.fail: Exception | None = None
        self.asked: list[set[int] | None] = []

    async def read(self, uids: set[int] | None = None) -> DatabaseSnapshot:
        self.asked.append(uids)
        if self.fail:
            raise self.fail
        tables = _tables()
        snap = SpotDatabase("x", "y", "z")._snapshot(FakeCursor(tables), uids)
        return snap


def _session_with_rights(uids: list[int]) -> GwtObject:
    rights = []
    for uid in uids:
        fields: list[Any] = [None] * 25
        fields[R.UID] = JInteger(uid)
        rights.append(GwtObject(PKG + "UserRechteLueftungsgeraete/1048840838", fields))
    session: list[Any] = [None] * 23
    session[SESSION_RIGHTS] = JList(rights)
    return GwtObject(PKG + "UserSession/2592594343", session)


async def test_client_reads_the_database_and_respects_rights(fake_spot) -> None:
    db = FakeDatabase()
    client = VarioventClient("192.0.2.10", "admin", "secret", database=db)
    uids = [d["uid"] for d in _tables()["devices"]]
    client.user_session = _session_with_rights(uids[:2])
    data = await client.fetch_data()
    assert db.asked == [set(uids[:2])]
    assert set(data.ventilators) == set(uids[:2])
    assert all(v.rights is not None for v in data.ventilators.values())
    assert data.firmware == "2.08" and data.radio_firmware == "2.09"
    assert not any(m == "lueftungsgeraeteReadRange" for m, _ in fake_spot.calls)
    await client.close()


async def test_client_without_rights_list_does_not_read_all_devices(fake_spot) -> None:
    db = FakeDatabase()
    client = VarioventClient("192.0.2.10", "admin", "secret", database=db)
    client.user_session = _session_with_rights([])
    data = await client.fetch_data()
    assert db.asked == []  # never an unfiltered read (protection rule 5)
    assert data.ventilators and client.database_error
    assert any(m == "lueftungsgeraeteReadRange" for m, _ in fake_spot.calls)
    await client.close()


async def test_client_falls_back_to_the_web_app(fake_spot, caplog) -> None:
    fake_spot.session_rights = True
    db = FakeDatabase()
    db.fail = DatabaseUnreachable("down")
    client = VarioventClient("192.0.2.10", "admin", "secret", database=db)
    data = await client.fetch_data()
    assert data.ventilators and client.database_error
    assert any(m == "lueftungsgeraeteReadRange" for m, _ in fake_spot.calls)
    await client.fetch_data()
    assert sum("Reading the spot database failed" in r.message for r in caplog.records) == 1  # logged once
    db.fail = None
    await client.fetch_data()
    assert client.database_error is None
    await client.close()
