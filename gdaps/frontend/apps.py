from django.apps import AppConfig, apps

import gdaps
from gdaps.api import require_app
from gdaps.exceptions import PluginError
from gdaps.apps import GdapsConfig


class FrontendPluginMeta:
    version = gdaps.__version__
    visible = False
    author = GdapsConfig.PluginMeta.author
    email = GdapsConfig.PluginMeta.author_email
    category = GdapsConfig.PluginMeta.category


class FrontendConfig(AppConfig):
    name = "gdaps.frontend"
    label = "gdaps_frontend"
    verbose_name = "GDAPS frontend"

    PluginMeta = FrontendPluginMeta

    def ready(self):

        require_app
        if "webpack_loader" not in [app.name for app in apps.get_app_configs()]:
            raise PluginError(
                "The 'gdaps.frontend' module relies on django-webpack-loader. "
                "Please add 'webpack_loader' to your INSTALLED_APPS."
            )

        from pkg_resources import iter_entry_points
        for entry_point in iter_entry_points(group="gdaps.plugins", name=None):
            # load all gdaps plugins - it is enough to have them instantiated,
            # as they are remembered internally in their interface.
            entry_point.load()
