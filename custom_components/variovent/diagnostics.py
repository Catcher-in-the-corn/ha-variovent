"""Diagnostics: credentials and personal data redacted, raw values kept for bug reports."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .pyvariovent.gwt import GwtObject, unbox

from .const import CONF_DB_PASSWORD, CONF_DB_USERNAME
from .coordinator import VarioventConfigEntry

TO_REDACT = {CONF_PASSWORD, CONF_USERNAME, CONF_HOST, CONF_DB_PASSWORD, CONF_DB_USERNAME, "serial", "dwelling", "name"}


def _raw(obj: GwtObject) -> list[Any]:
    return [f"<{f.name}>" if isinstance(f, GwtObject) else repr(unbox(f)) for f in obj.fields]


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: VarioventConfigEntry
) -> dict[str, Any]:
    data = entry.runtime_data.data
    client = entry.runtime_data.client
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": async_redact_data(dict(entry.options), TO_REDACT),
        "read_path": "database" if client.database is not None and client.database_error is None else "web app",
        "database_error": client.database_error,
        "firmware": data.firmware,
        "radio_firmware": data.radio_firmware,
        "error_count": data.error_count,
        "ventilators": [
            {
                "state": async_redact_data(v.as_dict(), TO_REDACT),
                "raw_params": _raw(v.params),
            }
            for v in data.ventilators.values()
        ],
    }
