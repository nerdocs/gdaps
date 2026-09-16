import django
import pytest
from pathlib import Path


def pytest_configure(config):
    from django.conf import settings

    BASE_DIR = Path(__file__).resolve().parent

    settings.configure(
        SECRET_KEY="django-insecure-gdaps-test-key-do-not-use-in-production-xxxxxxxxxxxxxxxx",
        BASE_DIR=BASE_DIR,
        DATABASES={
            "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}
        },
        INSTALLED_APPS=[
            "gdaps",
            # Activates the frontend layer, so its registry, gate and template
            # tag are covered by the test suite.
            "gdaps.frontend.svelte",
            "django.contrib.staticfiles",
            # For the permission sources of gdaps.frontend.signals.
            "django.contrib.contenttypes",
            "django.contrib.auth",
            "tests.plugins.plugin1",
            # Not a plugin — it provides the shared frontend library the
            # library tests build on.
            "tests.plugins.libprovider",
        ],
        ALLOWED_HOSTS=["testserver"],
        ROOT_URLCONF="tests.urls_empty",
        STATIC_URL="/static/",
        # gdaps.frontend.build_dir() needs somewhere to look for the built
        # runtime. Nothing is built during tests, so the import map degrades to
        # empty — which is itself worth covering.
        STATICFILES_DIRS=[BASE_DIR / "static"],
        PLUGIN1={"OVERRIDE": 20},
        PROJECT_NAME="foo_bar",
        PROJECT_TITLE="Foo Bar",
        GDAPS={"FRONTEND_ENGINE": "unknown"},
        TEMPLATES=[
            {
                "BACKEND": "django.template.backends.django.DjangoTemplates",
                "DIRS": [BASE_DIR / "templates"],
                "APP_DIRS": True,
            },
        ],
    )

    django.setup()


@pytest.fixture(autouse=True)
def reset_plugin_state():
    """Keep the plugin state snapshot from leaking between tests.

    ``gdaps.state`` caches the GdapsPlugin rows for GDAPS["PLUGIN_STATE_TTL"]
    seconds. A whole test run finishes well inside that window, so rows created
    by a django_db test would otherwise still be visible to the tests after it,
    long after the transaction was rolled back.
    """
    from gdaps import state

    state.reset()
    yield
    state.reset()
