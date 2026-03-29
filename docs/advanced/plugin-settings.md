# Per-plugin Settings

GDAPS allows your application to have own settings for each plugin easily, which provide defaults, and can be overridden in the global `settings.py` file. Look at the example conf.py file (created by `./manage.py startplugin fooplugin`), and adapt to your needs:

```python
from django.test.signals import setting_changed
from gdaps.conf import PluginSettings

NAMESPACE = "FOOPLUGIN"

# Optional defaults. Leave empty if not needed.
DEFAULTS = {
    "MY_SETTING": "somevalue",
    "FOO_PATH": "django.blah.foo",
    "BAR": [
        "baz",
        "buh",
    ],
}

# Optional list of settings that are allowed to be in "string import" notation. Leave empty if not needed.
IMPORT_STRINGS = (
    "FOO_PATH"
)

# Optional list of settings that have been removed. Leave empty if not needed.
REMOVED_SETTINGS = ( "FOO_SETTING" )


fooplugin_settings = PluginSettings("FOOPLUGIN", None, DEFAULTS, IMPORT_STRINGS)
```

## Settings Attributes

`DEFAULTS`
:   The `DEFAULTS` are, as the name says, a default array of settings. If `fooplugin_setting.BLAH` is not set by 
    the user in settings.py, this default value is used.

`IMPORT_STRINGS`
:   Settings in a *dotted* notation are evaluated, they return not the string, but the object they point to. 
    If it does not exist, an `ImportError` is raised.

`REMOVED_SETTINGS`
:   A list of settings that are forbidden to use. If accessed, an `RuntimeError` is raised.
    This allows very flexible settings - as dependant plugins can easily import the `fooplugin_settings` 
    from your `conf.py`. However, the created conf.py file is not needed, so if you don't use custom settings at all, 
    just delete the file.

## Usage

Once configured, you can use the settings in your plugin:

```python
from myplugin.conf import fooplugin_settings

value = fooplugin_settings.MY_SETTING
```

## Overriding in settings.py

Users can override plugin settings in their Django `settings.py`:

```python
FOOPLUGIN = {
    "MY_SETTING": "custom_value",
}
```
