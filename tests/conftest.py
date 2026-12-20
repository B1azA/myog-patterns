"""Shared pytest configuration."""

import pytest

from myog_patterns import set_units


@pytest.fixture(autouse=True)
def reset_project_units():
    """Every test starts and ends in millimetres."""
    set_units("mm")
    yield
    set_units("mm")
