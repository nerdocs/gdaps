"""Settings of the GDAPS frontend demo.

Deliberately minimal — everything here that is not Django boilerplate exists to
show one of the things the frontend layer needs.
"""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = "django-insecure-demo-only-do-not-use-this-anywhere-real"
DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

# GDAPS requires both, see gdaps.apps.check_for_project_vars.
PROJECT_NAME = "demoproject"
PROJECT_TITLE = "GDAPS Frontend Demo"

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "gdaps",
    # Activates frontend support. Without this line the project still runs —
    # it just has no slots and no shell.
    "gdaps.frontend.svelte",
    # The app that declares the slot both plugins contribute to.
    "demoproject.core",
    # The app that ships @demo/ui, the library both plugins build against.
    # Like core, it has no PluginMeta and therefore cannot be switched off.
    "demoproject.ui",
    # Two GDAPS plugins, statically installed. In a real project they would
    # usually be separate pip packages discovered via entry points; nothing
    # about the frontend layer depends on which of the two it is.
    "plugins.weather",
    "plugins.notes",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]

ROOT_URLCONF = "demoproject.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "demoproject.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = []

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
# buildfrontend writes the shared Svelte runtime into STATICFILES_DIRS[0]. The
# plugin bundles do NOT go here — they are served through the gated bundle view.
STATICFILES_DIRS = [BASE_DIR / "static"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

GDAPS = {
    # Lowered from the default 5s so toggling a plugin in the admin shows up in
    # the browser almost immediately. In production this is the cross-worker
    # convergence window — see the gdaps.state docs before lowering it there.
    "PLUGIN_STATE_TTL": 1,
    # How often the shell re-checks the registry.
    "FRONTEND_POLL_INTERVAL": 3,
}
