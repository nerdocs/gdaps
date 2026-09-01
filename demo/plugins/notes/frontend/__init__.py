"""What this plugin contributes to the frontend."""

from gdaps.api.interfaces import IFrontendComponent, IFrontendRoute, ISlot


class NotesCard(IFrontendComponent):
    slot = "demo.dashboard"
    # Mounted after the weather card, which has weight 10.
    weight = 20
    component = "NotesCard"
    label = "Notes"


class NotesScreenSlot(ISlot):
    """The notes screen — a slot, so other plugins can add panels to it."""

    name = "notes.screen"
    description = "Everything shown on the notes screen."
    props_schema = {
        "type": "object",
        "properties": {
            "noteId": {"type": "string", "description": "From the route's :noteId."}
        },
    }


class NotesScreen(IFrontendComponent):
    slot = "notes.screen"
    component = "NotesCard"
    label = "Notes"


class NotesRoute(IFrontendRoute):
    name = "notes"
    path = "/notes"
    slot = "notes.screen"
    label = "Notes"
    nav = True
    weight = 20


class NoteDetailRoute(IFrontendRoute):
    """A route with a path parameter, which the host passes in as a prop.

    Not in the navigation: a detail screen is reachable, but does not belong in
    a menu. ``nav = False`` hides it from the menu only — it is not a security
    feature.
    """

    name = "notes.detail"
    path = "/notes/:noteId"
    slot = "notes.screen"
    label = "Note"
    weight = 30
