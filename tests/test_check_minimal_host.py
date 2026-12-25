import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

spec = spec_from_file_location(
    "check_minimal_host",
    Path(__file__).resolve().parent.parent / "scripts" / "check_minimal_host.py",
)
check_minimal_host = module_from_spec(spec)
sys.modules["check_minimal_host"] = check_minimal_host
spec.loader.exec_module(check_minimal_host)


def test_a_pin_that_is_not_the_version_of_the_release_fails(tmp_path):
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("django-reststroke[gate]==0.1.0\n")
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nversion = "0.1.0a4"\n')
    with pytest.raises(check_minimal_host.CheckFailed, match="set the pin to 0.1.0a4"):
        check_minimal_host.check_the_pin(requirements, pyproject)
