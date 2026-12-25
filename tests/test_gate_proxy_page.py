import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
PAGE = ROOT / "doc" / "how-to" / "gate-on-other-machines.md"
TEMPLATE = ROOT / "docker" / "idp-https" / "proxy.conf.template"


def test_the_nginx_block_of_the_page_is_the_file_that_the_ci_runs():
    block = re.search(r"```nginx\n(.*?)```", PAGE.read_text(), re.DOTALL)
    assert block
    lines = TEMPLATE.read_text().splitlines()
    while lines[0].startswith("#"):
        lines.pop(0)

    assert block[1].splitlines() == lines
