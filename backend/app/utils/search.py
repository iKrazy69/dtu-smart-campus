"""Safe "contains" search for SQL LIKE.

Values are always sent to PostgreSQL as parameters, so search text cannot inject
SQL. But inside a LIKE pattern, % and _ are wildcards: searching for "%" would
match everything. We escape them so the user's text is matched literally.
"""

ESCAPE = "\\"


def contains_pattern(text: str) -> str:
    escaped = (
        text.lower()
        .replace(ESCAPE, ESCAPE * 2)
        .replace("%", ESCAPE + "%")
        .replace("_", ESCAPE + "_")
    )
    return f"%{escaped}%"
