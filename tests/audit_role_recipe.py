import re
from pathlib import Path

PAGE = Path(__file__).parents[1] / "doc" / "how-to" / "host-advice.md"
HEADING = "### A database role that cannot change the audit\n"


def sql_blocks() -> list[str]:
    """Return the SQL blocks of the recipe on the host page: the role, then the grants."""
    section = PAGE.read_text().split(HEADING)[1].split("\n### ")[0]
    return re.findall(r"```sql\n(.*?)```", section, re.DOTALL)


def grants_block() -> str:
    """Return the block with the REVOKE: the one that runs again after a migrate."""
    return next(block for block in sql_blocks() if "REVOKE" in block)
