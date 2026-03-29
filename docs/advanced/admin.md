# Admin Site

GDAPS provides support for the Django admin site. The built-in `GdapsPlugin` model automatically are added to Django's admin site, and can be administered there.

!!! note
    As GdapsPlugin database entries must not be edited directly, they are
    shown read-only in the admin. **Please use the 'syncplugins'
    management command to update the fields from the file system.** However,
    you can enable/disable or hide/show plugins via the admin interface.

## Disabling the Built-in Admin

If you want to disable the built-in admin site for GDAPS, or provide a custom GDAPS ModelAdmin, you can do this using:

```python
GDAPS = {
    "ADMIN": False
}
```

## Custom ModelAdmin

To provide a custom ModelAdmin for GDAPS plugins:

```python
# your_app/admin.py
from django.contrib import admin
from gdaps.models import GdapsPlugin

@admin.register(GdapsPlugin)
class GdapsPluginAdmin(admin.ModelAdmin):
    list_display = ("name", "enabled", "hidden", "verbose_name")
    list_filter = ("enabled", "hidden")
    search_fields = ("name", "verbose_name")
```

## Managing Plugins

Through the Django admin, you can:

- **Enable/Disable plugins**: Toggle the `enabled` flag
- **Hide/Show plugins**: Toggle the `hidden` flag to hide plugins from being loaded
- **View plugin metadata**: See plugin name, version, author, and description

Use the `syncplugins` management command to synchronize plugin metadata from the filesystem to the database.
