# Signals

If you are using Django signals in your plugin, we recommend to put them into a `signals` submodule. Import it then from the `AppConfig.ready()` method.

```python
def ready(self):
    # Import signals if necessary:
    from . import signals  # NOQA
```

Don't overuse the `ready()` method. Have a look at the [Django documentation of `ready()`](https://docs.djangoproject.com/en/stable/ref/applications/#django.apps.AppConfig.ready).

## Example: Creating a signals module

```python
# myplugin/signals.py
from django.db.models.signals import post_save
from django.dispatch import receiver
from myplugin.models import MyModel

@receiver(post_save, sender=MyModel)
def my_model_saved(sender, instance, created, **kwargs):
    # Do something after MyModel is saved
    pass
```

## Connecting to AppConfig

```python
# myplugin/apps.py
from gdaps.api import PluginConfig

class MyPluginConfig(PluginConfig):
    name = "myproject.plugins.myplugin"
    
    def ready(self):
        from . import signals  # NOQA
```
