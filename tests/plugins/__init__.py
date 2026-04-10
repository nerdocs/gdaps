from tests.plugins.plugin1.api.interfaces import IFirstInterface


class Foo(IFirstInterface):
    def first_method(self):
        return "first"
