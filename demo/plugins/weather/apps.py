from gdaps import api


class WeatherConfig(api.PluginConfig):
    name = "plugins.weather"
    label = "weather"

    class PluginMeta:
        verbose_name = "Weather"
        description = "Contributes a weather card to the dashboard slot."
        version = "1.0.0"
        author = "GDAPS demo"
        category = "Demo"
        requires = "gdaps>=0.18.0"
        # Without this, the plugin's components are excluded from the registry:
        # a plugin that never stated which frontend API it was built against
        # cannot be assumed to match the current one.
        frontend_api_version = "1.1"
        # What this plugin built against. The registry drops its
        # components if the host ever ships an incompatible @demo/ui.
        frontend_libraries = {"@demo/ui": "1.0"}
