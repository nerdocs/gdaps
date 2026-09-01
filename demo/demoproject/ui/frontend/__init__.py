"""The shared library this demo offers to its plugins."""

from pathlib import Path

from gdaps.frontend.libraries import IFrontendLibrary


class DemoUI(IFrontendLibrary):
    """One store and one component, shared by every plugin bundle.

    The point of the demo: ``weather`` increments ``count`` and ``notes`` reads
    it, from two separately built bundles. If each bundle carried its own copy
    of this library, the number would simply never move in the other card — and
    nothing would report it.
    """

    name = "demo-ui"
    specifiers = ["@demo/ui", "@demo/ui/"]
    version = "1.0.0"
    marker = "__DEMO_UI_BUILD__"

    @classmethod
    def source_dir(cls) -> Path:
        return Path(__file__).parent / "library"
