"""Exceptions raised by pyvariovent."""


class VariventError(Exception):
    """Base error."""


class CannotConnect(VariventError):
    """The spot could not be reached."""


class AuthError(VariventError):
    """Login failed or session expired."""


class DatabaseError(VariventError):
    """The optional database read path failed (never a reason to re-enter spot credentials)."""


class DatabaseAuthError(DatabaseError):
    """The database refused the user or one of the tables."""


class DatabaseUnreachable(DatabaseError):
    """The database port could not be reached."""
