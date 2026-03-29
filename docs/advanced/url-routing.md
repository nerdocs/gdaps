# URL Routing

## App URLs

App URLs are automatically detected by GDAPS/Django and put into your app's namespace. First, you have to add a code fragment to your global urls.py file:

```python
from gdaps.pluginmanager import PluginManager
urlpatterns = PluginManager.urlpatterns() + [
    # add your usual, fixed, non-plugin paths here.
]
```

GDAPS then loads and imports all available plugins' *urls.py* files, collects their `urlpatterns` variables and merges them into your application's global urlpattern, using your plugin's `app_name` as namespace:

```python
from .views import MyUrlView, SomeViewSet
from django.views.generic import TemplateView
# fooplugin/urls.py

app_name = "foo"

# This will be included under the "foo/" namespace
urlpatterns = [
    path("", TemplateView("foo/index.html").as_view(), name="index"),
    path("detail/", MyUrlView.as_view(), name="detail"),

    # ...
]
```

## Global URLs

Sometimes, plugins need to provide top level URLs like `/about/` GDAPS also lets your plugin create those global, not namespaced URLs easily by using the `root_urlpatterns` attribute in your plugin's urls.py.
Url paths defined in `root_url_patterns` are always treated like they were in your global `urls.py`.

```python
app_name = "about"

# This will be merged into the global "/" urlpattern
root_urlpatterns = [
    path("about/", SomeViewSet.as_view(), name="api")
]

# and the ones under "/about/..."
urlpatterns =  [...]
```


!!! note
    Plugins are self-responsible for their URLs and namespaces, and that they don't collide with others.

## URL hooks

A third option which is a common pattern is that a plugin provides a extension point under which *other* plugins can 
create sub-URLs. This is needed when you e.g. create an API, or a dashboard, or administration sites that should 
be pluggable. This is easy too with GDAPS. In `your_app/api/interfaces`, create a plugin interface:

```python
class IDashboardURL(Interface):
    urlpatterns = []
```

This interface offers a urlpattern that is included dynamically into the dashboard.

In your global 'urls.py' file, you can include the interface as `dashboard/`:

```python
urlpatterns = [
    ...
]
for plugin in IDashboardURL:
    urlpatterns += plugin.urlpattern
```

Add an IDashBoardURL implementation to your plugin's urls.py, and its urlpatterns will show up in the dashboard automatically:

```python
# in myplugin
from your_app.api.interfaces import IDashboardURL
from . import views

class MyPluginDashboardURL(IDashboardURL):  # class name doesn't matter.
    urlpatterns = [
        path("about/", views.DashboardIndexView.as_view(), name="index/")
    ]
```
