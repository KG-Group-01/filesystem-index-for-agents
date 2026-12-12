"""Shared authorization errors, separate from transient operating-system failures."""


class ScopeError(PermissionError):
    """A path falls outside the index's authorization or is no longer safe."""
