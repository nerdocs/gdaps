"""What this plugin contributes to the frontend."""

from gdaps.api.interfaces import IFrontendComponent


class NotesCard(IFrontendComponent):
    slot = "demo.dashboard"
    # Mounted after the weather card, which has weight 10.
    weight = 20
    component = "NotesCard"
    label = "Notes"
