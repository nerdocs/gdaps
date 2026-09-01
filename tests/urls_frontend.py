"""URLconf used by the frontend tests.

Mirrors what a real project does: include the frontend URLs, then merge in the
plugins' own patterns, which :meth:`PluginManager.urlpatterns` has wrapped in
the enable/disable gate.
"""

from django.urls import include, path

from gdaps.pluginmanager import PluginManager

urlpatterns = [
    path("gdaps/frontend/", include("gdaps.frontend.urls")),
]

urlpatterns += PluginManager.urlpatterns()
