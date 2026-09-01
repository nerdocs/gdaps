"""URLs of the GDAPS frontend layer.

Include them from your project's URLconf::

    urlpatterns = [
        path("gdaps/frontend/", include("gdaps.frontend.urls")),
    ]

The prefix is up to you, but the shell reads the registry URL from the import
map emitted by ``{% frontend_head %}``, so both stay in sync automatically.
"""

from django.urls import path

from gdaps.frontend import views

app_name = "gdaps-frontend"

urlpatterns = [
    path("registry.json", views.registry, name="registry"),
    path("bundle/<str:plugin>/<path:filename>", views.bundle, name="bundle"),
]
