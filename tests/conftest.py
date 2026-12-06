"""Shared fixtures: a fake spot that answers RPC calls with recorded responses."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> str:
    return (FIXTURES / f"{name}.txt").read_text(encoding="utf-8")


class FakeSpot:
    """Replaces VarioventClient.raw_call; records write calls."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, list[tuple[str, Any]]]] = []
        self.fail_login = False
        self.offline = False
        self.stale_session_calls = 0  # next N session calls fail like after a login elsewhere
        self.denied: set[str] = set()  # methods the user has no right for
        self.logins = 0
        self.schedules: dict[int, Any] = {}  # uid -> stored liste_zeitplaene (written by the integration)
        self.discard_schedule = False  # accept schedule writes but keep the old values (seen live)
        self.session_rights = False  # the login session carries a rights list (every right granted)
        self.acknowledge_right = 1  # UserRechte.fehler_meldungen_quitieren in that session
        self.messages: list[tuple[int, int, str, int]] = []  # (uid, ventilator uid, code, wegquitierbar)
        self.count_follows_messages = False  # fehlermeldungenReadCount = len(messages), not the fixture value
        self.message_serials: dict[int, str] = {}  # message uid -> serial override (default: the device's)

    def _session(self) -> Any:
        from custom_components.variovent.pyvariovent.client import SESSION_RIGHTS, find_all
        from custom_components.variovent.pyvariovent.gwt import GwtObject, JInteger, JList, parse_response
        from custom_components.variovent.pyvariovent.layouts import PKG
        from custom_components.variovent.pyvariovent.models import LG, R, UR

        session: list[Any] = [None] * 23
        if self.session_rights:
            rights = []
            for device in find_all(parse_response(_load("devices")), "Lueftungsgeraet"):
                fields: list[Any] = [JInteger(1)] * 25  # every right allowed
                fields[R.UID] = device.fields[LG.UID]
                rights.append(GwtObject(PKG + "UserRechteLueftungsgeraete/1048840838", fields))
            # UserRechte (docs/field-names.md): 18 fields, per-device rights list at 10
            general: list[Any] = [JInteger(1)] * 18
            general[UR.ACKNOWLEDGE_MESSAGES] = JInteger(self.acknowledge_right)
            general[10] = JList(rights)
            session[SESSION_RIGHTS] = GwtObject(PKG + "UserRechte/4230333573", general)
        return GwtObject(PKG + "UserSession/2592594343", session)

    async def raw_call(self, client, service, method: str, params):  # noqa: ANN001
        from custom_components.variovent.pyvariovent.exceptions import CannotConnect
        from custom_components.variovent.pyvariovent.gwt import GwtObject, parse_response
        from custom_components.variovent.pyvariovent.layouts import PKG

        if self.offline:
            raise CannotConnect("offline")
        self.calls.append((method, params))
        if method in self.denied:
            from custom_components.variovent.pyvariovent.exceptions import VariventError

            raise VariventError(f"{method} failed: Sie besitzen nicht die Berechtigung")
        if method not in ("loginLiveSpot", "checkSpotIstDa") and self.stale_session_calls:
            from custom_components.variovent.pyvariovent.gwt import JEnum

            self.stale_session_calls -= 1
            result = parse_response(_load("ping"))
            code = result.fields[21]
            result.fields[21] = JEnum(code.sig, 1)  # error without any message text
            return result
        if method == "loginLiveSpot":
            self.logins += 1
            if self.fail_login:
                return parse_response(_load("ping"))  # MyResult without a session
            return self._session()
        if method == "raspberrypiReadEingeschraenkt":
            fields: list[Any] = [None] * 18
            fields[0], fields[1], fields[10] = "DUO-LiveSpot Lueftung", "X-Serie", "0000000001"
            return GwtObject(PKG + "Raspberrypi/1348886694", fields)
        if method == "fehlermeldungenReadRange":
            from custom_components.variovent.pyvariovent.gwt import JInteger, JList, JShort

            from custom_components.variovent.pyvariovent.client import find_all
            from custom_components.variovent.pyvariovent.gwt import unbox
            from custom_components.variovent.pyvariovent.models import LG

            serials = {
                unbox(d.fields[LG.UID]): d.fields[LG.SERIAL]
                for d in find_all(parse_response(_load("devices")), "Lueftungsgeraet")
            }
            items = []
            start, count = int(params[2][1]), int(params[3][1])  # (sort, descending, start, count)
            for uid, lg_uid, code, ack in self.messages[start : start + count]:
                fields: list[Any] = [None] * 9  # Fehlermeldung (docs/field-names.md)
                fields[1], fields[2], fields[5], fields[6] = code, JInteger(lg_uid), JInteger(uid), JShort(ack)
                fields[3] = self.message_serials.get(uid, serials.get(lg_uid))
                items.append(GwtObject(PKG + "Fehlermeldung/4068454655", fields))
            return JList(items)
        if method == "fehlermeldungLoeschen":
            uid = int(params[0][1])
            self.messages = [m for m in self.messages if not (m[0] == uid and m[3] == 1)]
        responses = {
            "checkSpotIstDa": "ping",
            "lueftungsgeraeteReadRange": "devices",
            "lueftungsgeraeteReadByUids": "devices",
            "fehlermeldungenReadCount": "error_count",
            "versionInfosRead": "versions",
        }
        if method == "lueftungsgeraeteZeitplaeneUndLuefterstufeUpdate" and not self.discard_schedule:
            for device in params[0][1].items:
                self.schedules[device.fields[12]] = device.fields[6].fields[54]
        result = parse_response(_load(responses.get(method, "ping")))
        if method == "fehlermeldungenReadCount" and self.count_follows_messages:
            from custom_components.variovent.pyvariovent.client import MR_INT
            from custom_components.variovent.pyvariovent.gwt import JInteger

            result.fields[MR_INT] = JInteger(len(self.messages))
        if method in ("lueftungsgeraeteReadRange", "lueftungsgeraeteReadByUids") and self.schedules:
            from custom_components.variovent.pyvariovent.client import find_all

            for device in find_all(result, "Lueftungsgeraet"):
                stored = self.schedules.get(device.fields[12])
                if stored is not None:
                    device.fields[6].fields[54] = copy.deepcopy(stored)
        return result


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):  # noqa: ANN001
    yield


@pytest.fixture
def fake_spot():
    spot = FakeSpot()

    async def raw_call(client, service, method, params):  # noqa: ANN001
        return await spot.raw_call(client, service, method, params)

    with patch(
        "custom_components.variovent.pyvariovent.client.VarioventClient.raw_call",
        new=raw_call,
    ):
        yield spot
