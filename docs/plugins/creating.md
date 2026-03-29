# Creating Plugins

If you use git in your project, install the `gitpython` module (`pip install gitpython`). `startplugin` will determine your git user/email automatically and use it.

Create a plugin using a Django management command:

```bash
./manage.py startplugin fooplugin
```

This command asks a few questions, creates a basic Django app in the plugin path chosen in `PluginManager.find_plugins()`.

You now have two choices for this plugin:

* add it statically to `INSTALLED_APPS`: see [Static plugins](static-dynamic.md#static-plugins).
* make use of the dynamic loading feature: see [Dynamic plugins](static-dynamic.md#dynamic-plugins).
