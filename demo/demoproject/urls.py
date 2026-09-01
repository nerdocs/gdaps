from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView

from gdaps.pluginmanager import PluginManager

urlpatterns = [
    path("", TemplateView.as_view(template_name="index.html"), name="index"),
    path("admin/", admin.site.urls),
    # The registry and the gated bundle view.
    path("gdaps/frontend/", include("gdaps.frontend.urls")),
]

# Each plugin's own URLs, wrapped in the gate that makes them 404 while the
# plugin is disabled.
urlpatterns += PluginManager.urlpatterns()
