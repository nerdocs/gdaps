"""
This module provides the `gdaps_settings` object, that is used to access
GDAPS settings, checking for user settings first, then falling
back to the defaults.
"""

from importlib import import_module

from django.conf import settings
from django.test.signals import setting_changed

# Copied shamelessly from Graphene-Django, with little adaptions

NAMESPACE = "GDAPS"

DEFAULTS = {
    "ADMIN": True,
    "DRF_BROWSEABLE_API": False,
    "ENFORCE_PLUGIN_NAMESPACE": True,
    "PLUGIN_SIGNING_PUBKEY": None,  # single key string (simple config)
    "PLUGIN_SIGNING_PUBKEYS": [],  # list of key strings (rotation support)
    "REQUIRE_SIGNED_PLUGINS": False,
    # Seconds a worker may serve a cached plugin enabled/hidden state before
    # re-reading it. Also the cross-worker convergence window — see gdaps.state.
    "PLUGIN_STATE_TTL": 5,
    # --- frontend -----------------------------------------------------------
    # How often (seconds) the JS shell re-reads the registry on its own. A
    # fallback: a host with a push channel forwards gdaps.frontend.signals.
    # registry_changed and calls window.gdaps.refresh() instead. 0 disables it.
    "FRONTEND_POLL_INTERVAL": 120,
    # Package manager for buildfrontend. None = autodetect per plugin.
    "FRONTEND_PKG_MANAGER": None,
    # Where buildfrontend writes the shared runtime. None = STATICFILES_DIRS[0]
    # + "gdaps/frontend".
    "FRONTEND_BUILD_DIR": None,
    # A plugin bundle larger than this (bytes) is assumed to have inlined the
    # framework runtime, which would break the single-runtime guarantee.
    "FRONTEND_MAX_BUNDLE_SIZE": 300 * 1024,
    # Serve bundles from running Vite dev servers instead of built files.
    # Refused unless DEBUG is True.
    "FRONTEND_DEV": False,
    # Dev server base URL per plugin app label, e.g.
    # {"fooplugin": "http://localhost:5173"}. `buildfrontend --dev` prints the
    # exact mapping for the servers it starts.
    "FRONTEND_DEV_SERVERS": {},
    # Offload bundle delivery to the web server: None, "nginx" (X-Accel-Redirect)
    # or "apache" (X-Sendfile).
    "FRONTEND_SENDFILE": None,
    # Internal location prefix nginx maps to the bundle root, e.g. "/protected/".
    "FRONTEND_SENDFILE_ROOT": "",
}

# List of settings that may be in string import notation.
IMPORT_STRINGS: list[str] = []

# List of settings that have been removed
REMOVED_SETTINGS: list[str] = []


def perform_import(val, setting_name):
    """
    If the given setting is a string import notation,
    then perform the necessary import or imports.
    """
    if val is None:
        return None
    elif isinstance(val, str):
        return import_from_string(val, setting_name)
    elif isinstance(val, (list, tuple)):
        return [import_from_string(item, setting_name) for item in val]
    return val


def import_from_string(val, setting_name):
    """
    Attempt to import a class from a string representation.
    """
    try:
        # Nod to tastypie's use of importlib.
        parts = val.split(".")
        module_path, class_name = ".".join(parts[:-1]), parts[-1]
        module = import_module(module_path)
        return getattr(module, class_name)
    except (ImportError, AttributeError) as e:
        msg = f"Could not import '{val}' for plugin setting '{setting_name}'.{e.__class__.__name__}: {e}."
        raise ImportError(msg)


class PluginSettings:
    """
    A settings object, that allows app specific settings to be accessed as properties.
    For example:
        settings.py:
            GDAPS = { "FOO_SETTING": "blah" }

        anywhere else:
            from gdaps.conf import gdaps_settings
            print(gdaps_settings.FOO_SETTING)

    Any setting with string import paths will be automatically resolved
    and return the class, rather than the string literal.
    """

    def __init__(
        self,
        namespace: str = None,
        user_settings: list = None,
        defaults: dict = None,
        import_strings=None,
        removed_settings=None,
    ):
        if user_settings:
            self._user_settings = user_settings
        self.defaults = defaults or DEFAULTS
        if isinstance(import_strings, str):
            import_strings = (import_strings,)
        if isinstance(removed_settings, str):
            removed_settings = (removed_settings,)
        self.import_strings = import_strings or IMPORT_STRINGS
        self.removed_settings = removed_settings or REMOVED_SETTINGS

        if not namespace:
            raise RuntimeError(
                "GDAPS plugin settings must be namespaced. Please define one."
            )
        if not namespace == namespace.upper():
            raise RuntimeError("Django settings must be UPPERCASE.")
        self._namespace = namespace

        setting_changed.connect(self.reload)

    @property
    def user_settings(self):
        if not hasattr(self, "_user_settings"):
            user_settings = getattr(settings, self._namespace, None)
            if user_settings is None:
                # Not (yet) defined: a host may read these settings from inside
                # its own settings module, before the dict is assigned (e.g.
                # ``alter_installed_apps`` in a settings module that a test
                # settings module star-imports). Answer the defaults without
                # remembering them, so the dict counts once it exists.
                return {}
            self._user_settings = user_settings
        return self._user_settings

    def __getattr__(self, attr):
        if attr in self.removed_settings:
            raise AttributeError(
                f"Invalid plugin settings attribute: '{self._namespace}' has invalid (removed) key '{attr}'."
            )
        if attr not in self.defaults:
            raise AttributeError(
                f"Invalid plugin settings attribute: '{self._namespace}' doesn't allow key '{attr}'"
            )

        try:
            # Check if present in user settings
            val = self.user_settings[attr]
        except KeyError:
            # Fall back to defaults
            val = self.defaults[attr]

        # Coerce import strings into classes
        if attr in self.import_strings:
            val = perform_import(val, attr)

        # Cache only once the user settings were found, see ``user_settings``.
        if "_user_settings" in self.__dict__:
            setattr(self, attr, val)
        return val

    def reload(self, *args, **kwargs):
        setting = kwargs["setting"]
        if setting == self._namespace:
            # Use __dict__ directly to avoid triggering __getattr__, which would
            # re-populate _user_settings before we finish clearing the cache.
            cached = self.__dict__
            cached.pop("_user_settings", None)
            for key in self.defaults:
                cached.pop(key, None)


gdaps_settings = PluginSettings(NAMESPACE, None, DEFAULTS, IMPORT_STRINGS)
