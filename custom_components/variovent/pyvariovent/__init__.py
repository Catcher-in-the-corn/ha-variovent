"""Local API client for Variovent / ZSA DUO-Live spots."""

from .client import VarioventClient
from .db import SpotDatabase
from .exceptions import (
    AuthError,
    CannotConnect,
    DatabaseAuthError,
    DatabaseError,
    DatabaseUnreachable,
    VariventError,
)

__all__ = [
    "AuthError",
    "CannotConnect",
    "DatabaseAuthError",
    "DatabaseError",
    "DatabaseUnreachable",
    "SpotDatabase",
    "VarioventClient",
    "VariventError",
]
__version__ = "0.7.0"
