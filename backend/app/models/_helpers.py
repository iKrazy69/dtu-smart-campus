"""Small helpers shared by the model modules."""

from collections.abc import Sequence


def in_check(column: str, values: Sequence[str]) -> str:
    """SQL for a CHECK constraint that limits a text column to fixed values."""
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"
