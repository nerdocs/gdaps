from gdaps import api


class NotesConfig(api.PluginConfig):
    name = "plugins.notes"
    label = "notes"

    class PluginMeta:
        verbose_name = "Notes"
        description = (
            "Contributes a note card that holds unsaved input, to demonstrate "
            "the unmount veto."
        )
        version = "1.0.0"
        author = "GDAPS demo"
        category = "Demo"
        requires = "gdaps>=0.18.0"
        frontend_api_version = "1.1"
        # What this plugin built against. The registry drops its
        # components if the host ever ships an incompatible @demo/ui.
        frontend_libraries = {"@demo/ui": "1.0"}
