"""The extension points this demo offers to plugins."""

from gdaps.api.interfaces import ISlot


class DashboardCardsSlot(ISlot):
    """One column of cards on the dashboard, filled by plugins."""

    name = "demo.dashboard"
    description = "Cards shown in the dashboard column, ordered by weight."
    props_schema = {
        "type": "object",
        "properties": {
            "user": {"type": "string", "description": "Name of the current user."}
        },
    }
