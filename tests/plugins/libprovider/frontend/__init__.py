"""The shared library this fixture app offers to the test plugins."""

from pathlib import Path

from gdaps.frontend.libraries import IFrontendLibrary


class TestUI(IFrontendLibrary):
    name = "test-ui"
    specifiers = ["@test/ui", "@test/ui/"]
    version = "1.2.0"
    marker = "__TEST_UI_BUILD__"

    @classmethod
    def source_dir(cls) -> Path:
        return Path(__file__).parent / "library"
