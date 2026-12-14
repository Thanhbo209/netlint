import pytest

from app.parsers.yaml_loader import yaml_loader


@pytest.fixture
def s1():
    """Load a fresh copy so each test can safely change the input dictionaries."""
    return yaml_loader("S1")
