from gdaps.exceptions import PluginError
from gdaps.api import Interface


@Interface
class ITestInterface:
    pass


class EnabledPlugin(ITestInterface):
    def enabled(self):
        return True


class AutoEnabledPlugin(ITestInterface):
    pass


class DisabledPlugin(ITestInterface):
    def enabled(self):
        return False


def test_enabled_implementations():

    assert len(ITestInterface) == 2
    for i in ITestInterface:
        # either plugins have a .enabled() method which returns True, or (per default) are enabled by
        # not having this method.
        # There may not be any disabled plugin in the list!
        assert not hasattr(i, "enabled") or i.enabled


def test_disabled_implementations():

    assert len(ITestInterface) == 3
    for i in ITestInterface.all_plugins():
        # There may not be any disabled plugin in the list!
        assert hasattr(i, "enabled") and not i.enabled


# ------------------------------------------------------------


@Interface
class INoop2:
    pass


class Baz2(INoop2):
    def enabled(self):
        return False


def test_disabled_implementations():

    for i in INoop2:
        raise PluginError("Disabled extension was returned in Interface!")
