"""What this plugin contributes to the frontend.

Lives next to the JavaScript sources it describes, and is imported
automatically by ``gdaps.frontend.autodiscover()``.
"""

from gdaps.api.interfaces import IFrontendComponent


class WeatherCard(IFrontendComponent):
    slot = "demo.dashboard"
    component = "WeatherCard"
    weight = 10
    label = "Weather"
