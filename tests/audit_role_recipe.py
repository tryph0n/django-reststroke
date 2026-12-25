import re
from pathlib import Path

PAGE = Path(__file__).parents[1] / "doc" / "how-to" / "audit-database-role.md"
HEADING = "## 1. Create the app role\n"
END = "\n## Check that it works\n"


def sql_blocks() -> list[str]:
    """Return the SQL blocks of the steps of the recipe page: the role, then the grants."""
    steps = PAGE.read_text().split(HEADING)[1].split(END)[0]
    return re.findall(r"```sql\n(.*?)```", steps, re.DOTALL)


def grants_block() -> str:
    """Return the block with the REVOKE: the one that runs again after a migrate."""
    return next(block for block in sql_blocks() if "REVOKE" in block)
