from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView

from gdaps.pluginmanager import PluginManager

urlpatterns = [
    path("", TemplateView.as_view(template_name="index.html"), name="index"),
    # An SPA-ish page: no server-rendered slots, the plugins' client routes
    # decide what is on screen.
    path("routes/", TemplateView.as_view(template_name="routes.html"), name="routes"),
    path("admin/", admin.site.urls),
    # The registry and the gated bundle view.
    path("gdaps/frontend/", include("gdaps.frontend.urls")),
]

# Each plugin's own URLs, wrapped in the gate that makes them 404 while the
# plugin is disabled.
urlpatterns += PluginManager.urlpatterns()
