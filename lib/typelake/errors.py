"""Errors meant to be read by the user. The CLI prints them without a traceback."""


class TypelakeError(Exception):
    pass


class ModelError(TypelakeError):
    """A table definition is not valid."""


class SqlError(TypelakeError):
    """A SQL template is not valid."""


class ProjectError(TypelakeError):
    """Tables and transforms do not fit together."""


class ClusterError(TypelakeError):
    """Trino refused a statement or cannot be reached."""
