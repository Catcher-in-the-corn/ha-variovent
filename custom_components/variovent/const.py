"""Constants for the Variovent integration."""

from datetime import timedelta

DOMAIN = "variovent"
MANUFACTURER = "Variovent / ZSA"
DEFAULT_SCAN_INTERVAL = timedelta(seconds=60)
MIN_SCAN_INTERVAL = 30
CONF_SCAN_INTERVAL = "scan_interval"

# Optional read path: poll the spot's MySQL database with a read-only user (writes stay on the web app)
CONF_DB_USERNAME = "db_username"
CONF_DB_PASSWORD = "db_password"
CONF_DB_PORT = "db_port"
DEFAULT_DB_PORT = 3306

# Betriebsarten offered for selection (the spot also knows "wochenplan" = schedule)
SELECTABLE_MODES = [
    "aus",
    "wochenplan",
    "normalbetrieb",
    "automatik",
    "sommer",
    "party",
    "abwesenheit",
    "zuluft",
    "fortluft",
    "feuchteabluft",
    "luftguete",
]

# Labels of the modes as the spot's web UI shows them (used in calendar event titles)
MODE_LABELS = {
    "aus": "Aus",
    "wochenplan": "Wochenplan",
    "normalbetrieb": "Normalbetrieb",
    "automatik": "Automatik",
    "sommer": "Sommer",
    "party": "Party",
    "abwesenheit": "Abwesenheit",
    "zuluft": "Zuluft",
    "fortluft": "Fortluft",
    "feuchteabluft": "Feuchte-Abluft",
    "luftguete": "Luftgüte",
}
