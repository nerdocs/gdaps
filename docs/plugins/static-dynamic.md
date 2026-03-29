# Static vs Dynamic Plugins

## Static plugins

In most of the cases, you will ship your application with a few "standard" plugins that are statically installed. These plugins must be loaded *after* the `gdaps` app.

```python 
# ...

INSTALLED_APPS = [
    # ... standard Django apps and GDAPS
    "gdaps",

    # put "static" plugins here too:
    "myproject.plugins.fooplugin",
]
```

This plugin app is loaded as usual, but your GDAPS enhanced Django application can make use of it's GDAPS features.

## Dynamic plugins

By installing a plugin with pip, you can make your application aware of that plugin too:

```bash
pip install -e myproject/plugins/fooplugin
```

This installs the plugin as python module into the site-packages and makes it discoverable using setuptools. From this moment on it should be already registered and loaded after a Django server restart.

Of course this also works when plugins are installed from PyPi or from other directories, they don't have to be in the project's `plugins`folder. You can conveniently start developing plugins in there, and later move them into their own repository.
