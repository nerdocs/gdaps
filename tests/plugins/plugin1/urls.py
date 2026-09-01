"""URLs of the test plugin, used to exercise the URL gate."""

from django.http import HttpResponse
from django.urls import path

app_name = "plugin1"


def ping(request):
    return HttpResponse("pong")


urlpatterns = [
    path("ping/", ping, name="ping"),
]

#: A pattern living at the project root rather than under the plugin's
#: namespace. It must be gated just like the namespaced ones.
root_urlpatterns = [
    path("plugin1-root/", ping, name="plugin1-root"),
]
