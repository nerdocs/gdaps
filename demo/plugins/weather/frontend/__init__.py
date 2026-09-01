"""What this plugin contributes to the frontend.

Lives next to the JavaScript sources it describes, and is imported
automatically by ``gdaps.frontend.autodiscover()``.
"""

from gdaps.api.interfaces import IFrontendComponent, IFrontendRoute, ISlot


class WeatherCard(IFrontendComponent):
    slot = "demo.dashboard"
    component = "WeatherCard"
    weight = 10
    label = "Weather"


class WeatherScreenSlot(ISlot):
    """The weather screen — a slot, so other plugins can add panels to it."""

    name = "weather.screen"
    description = "Everything shown on the weather screen."


class WeatherScreen(IFrontendComponent):
    slot = "weather.screen"
    component = "WeatherCard"
    label = "Weather"


class WeatherRoute(IFrontendRoute):
    """The client path an SPA host offers for the weather screen."""

    name = "weather"
    path = "/weather"
    slot = "weather.screen"
    label = "Weather"
    nav = True
    weight = 10
