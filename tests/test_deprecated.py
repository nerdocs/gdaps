import pytest

from gdaps.api import Interface


def test_service():
    """Declaring an interface with "__service__" attribute is deprecated."""
    with pytest.deprecated_call():

        @Interface
        class IFoo:  # noqa
            __service__ = False
