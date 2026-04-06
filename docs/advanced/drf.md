---
title: Routers for Django Rest Framework
---

# Routers for Django Rest Framework

DRF offers great router classes, but implementations always assume that your main urls.py knows about all of your apps.
GDAPS lets you define one `SimpleRouter` for each of your apps, and automatically collects them into one global `DefaultRouter`.

In your global `urls.py` add:

```python

    router = PluginManager.router()
    urlpatterns = [
        # ...
        path("api/", include(router.urls)),
    ]
```

In your apps' urls.py, similar to urlpatterns, create a `router` variable:

```python

    from rest_framework.routers import SimpleRouter

    router = SimpleRouter()
    router.register(r"app", AppListViewSet)
```

...where AppListViewSet is your DRF ViewSet. That's all, GDAPS takes care of the merging.

## Browsable API

By default GDAPS uses `SimpleRouter`, which serves only JSON responses. To enable the
DRF browsable API (i.e. `DefaultRouter` with the HTML browser interface), set
`DRF_BROWSEABLE_API` in your `GDAPS` settings:

```python
# settings.py
GDAPS = {
    "DRF_BROWSEABLE_API": True,
}
```

This is independent of `DEBUG` — you can enable the browsable API in staging environments
without turning on debug mode, or keep it disabled in development if preferred.
