import re
from importlib.metadata import version

import ci_doctor


def test_version_looks_like_a_version():
    # Three numbers separated by dots, e.g. 0.1.0 or 12.3.45.
    assert re.fullmatch(r"\d+\.\d+\.\d+", ci_doctor.__version__)


def test_installed_package_has_same_version():
    # Proves that the build reads the version from __init__.py.
    assert version("ci-doctor") == ci_doctor.__version__
