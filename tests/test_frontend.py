"""Tests for the frontend layer: registry resolution, gating and invalidation."""

import json

import pytest
from django.test import Client, override_settings

from gdaps import state
from gdaps.api.interfaces import IFrontendComponent, ISlot
from gdaps.frontend import active_engine
from gdaps.frontend.registry import (
    build,
    incompatible_plugins,
    is_compatible,
    resolve,
    version_of,
)
from gdaps.models import GdapsPlugin
from tests.plugins.plugin1.apps import Plugin1Meta

PLUGIN1 = "tests.plugins.plugin1"

frontend_urls = override_settings(ROOT_URLCONF="tests.urls_frontend")


class DashboardSlot(ISlot):
    name = "test.dashboard"
    description = "Slot used by the frontend tests."


class _Component(IFrontendComponent):
    """Base for the test components, so they all appear to ship with plugin1."""

    __abstract__ = True

    slot = "test.dashboard"
    frontend_api_version = "1.0"


class SecondCard(_Component):
    component = "SecondCard"
    weight = 20
    label = "Second"


class FirstCard(_Component):
    component = "FirstCard"
    weight = 10
    label = "First"


class HiddenFromUser(_Component):
    component = "HiddenFromUser"
    weight = 30

    @classmethod
    def is_available(cls, request):
        return getattr(request, "may_see_it", False)


class FromTheFuture(_Component):
    component = "FromTheFuture"
    weight = 40
    frontend_api_version = "99.0"


class Exploding(_Component):
    component = "Exploding"
    weight = 50

    @classmethod
    def is_available(cls, request):
        raise RuntimeError("is_available is broken")


# The implementations are registered as classes, so patching __module__ makes
# them look like they were declared inside plugin1 — which is what binds them
# to that plugin's enabled/hidden state.
for _component in (
    SecondCard,
    FirstCard,
    HiddenFromUser,
    FromTheFuture,
    Exploding,
):
    _component.__module__ = PLUGIN1


@pytest.fixture
def request_(rf):
    return rf.get("/")


@pytest.fixture(autouse=True)
def plugin1_enabled(monkeypatch):
    """Start every test from a known plugin state."""
    monkeypatch.setattr(Plugin1Meta, "enabled", True, raising=False)
    monkeypatch.setattr(Plugin1Meta, "hidden", False, raising=False)


# --- engine ----------------------------------------------------------------


def test_svelte_engine_is_active():
    engine = active_engine()
    assert engine is not None
    assert engine.name == "svelte"


def test_engine_externals_cover_svelte_subpaths():
    # Svelte 5 components import from svelte/internal/client, which a bare
    # "svelte" external would not cover.
    assert "svelte/" in active_engine().externals


# --- registry resolution ---------------------------------------------------


@frontend_urls
def test_resolve_sorts_by_weight(request_):
    entries = resolve(request_)["test.dashboard"]
    components = [e["component"] for e in entries]
    assert components.index("FirstCard") < components.index("SecondCard")


@frontend_urls
def test_resolve_reports_plugin_and_url(request_):
    entry = next(
        e for e in resolve(request_)["test.dashboard"] if e["component"] == "FirstCard"
    )
    assert entry["plugin"] == "plugin1"
    assert entry["url"] == "/gdaps/frontend/bundle/plugin1/index.js"
    assert entry["label"] == "First"


@frontend_urls
def test_is_available_false_excludes_component(request_):
    components = [e["component"] for e in resolve(request_)["test.dashboard"]]
    assert "HiddenFromUser" not in components


@frontend_urls
def test_is_available_true_includes_component(request_):
    request_.may_see_it = True
    components = [e["component"] for e in resolve(request_)["test.dashboard"]]
    assert "HiddenFromUser" in components


@frontend_urls
def test_broken_is_available_does_not_break_the_registry(request_):
    # A component whose availability check raises is dropped, and the rest of
    # the registry still resolves.
    components = [e["component"] for e in resolve(request_)["test.dashboard"]]
    assert "Exploding" not in components
    assert "FirstCard" in components


@frontend_urls
def test_disabled_plugin_is_excluded(request_, monkeypatch):
    monkeypatch.setattr(Plugin1Meta, "enabled", False, raising=False)
    assert resolve(request_) == {}


@frontend_urls
@pytest.mark.django_db
def test_hidden_plugin_is_excluded(request_):
    GdapsPlugin.objects.create(
        name=PLUGIN1, verbose_name="Plugin 1", enabled=True, hidden=True
    )
    state.reset()
    assert resolve(request_) == {}


# --- version contract ------------------------------------------------------


@frontend_urls
def test_version_mismatch_is_excluded(request_):
    components = [e["component"] for e in resolve(request_)["test.dashboard"]]
    assert "FromTheFuture" not in components


def test_is_compatible():
    assert is_compatible("1.0")
    assert is_compatible("1.4.2")
    assert not is_compatible("2.0")
    assert not is_compatible("0.9")
    # No declaration at all is not the same as "compatible": a plugin that never
    # stated a version cannot be assumed to match the current one.
    assert not is_compatible("")
    assert not is_compatible("not-a-version")


def test_incompatible_plugins_lists_the_declared_version():
    assert incompatible_plugins().get(PLUGIN1) == "99.0"


# --- version hash ----------------------------------------------------------


def test_version_is_stable_for_equal_content():
    a = {"s": [{"plugin": "p", "component": "C", "weight": 1}]}
    b = {"s": [{"component": "C", "plugin": "p", "weight": 1}]}
    # Key order must not matter — two workers must agree on the hash.
    assert version_of(a) == version_of(b)


def test_version_changes_with_content():
    a = {"s": [{"plugin": "p", "component": "C"}]}
    b = {"s": [{"plugin": "p", "component": "D"}]}
    assert version_of(a) != version_of(b)


@frontend_urls
def test_version_differs_per_permission(request_, rf):
    privileged = rf.get("/")
    privileged.may_see_it = True
    assert build(request_)["version"] != build(privileged)["version"]


# --- registry view ---------------------------------------------------------


@frontend_urls
def test_registry_view_is_not_shared_between_users():
    response = Client().get("/gdaps/frontend/registry.json")
    assert response.status_code == 200
    # no-store would forbid storing the response and thereby make the ETag
    # useless; no-cache stores it but forces revalidation on every poll.
    assert response["Cache-Control"] == "private, no-cache"
    assert response["Vary"] == "Cookie"
    assert response["ETag"]


@frontend_urls
def test_registry_view_answers_304_for_a_known_version():
    client = Client()
    first = client.get("/gdaps/frontend/registry.json")
    second = client.get(
        "/gdaps/frontend/registry.json", headers={"if-none-match": first["ETag"]}
    )
    assert second.status_code == 304


@frontend_urls
def test_registry_view_payload():
    payload = json.loads(Client().get("/gdaps/frontend/registry.json").content)
    assert set(payload) == {"version", "importmap", "slots"}
    assert "imports" in payload["importmap"]


# --- URL gate --------------------------------------------------------------


@frontend_urls
def test_plugin_url_works_while_enabled():
    assert Client().get("/plugin1/ping/").status_code == 200


@frontend_urls
def test_plugin_url_404s_while_disabled(monkeypatch):
    monkeypatch.setattr(Plugin1Meta, "enabled", False, raising=False)
    response = Client().get("/plugin1/ping/")
    assert response.status_code == 404


@frontend_urls
def test_root_urlpatterns_are_gated_too(monkeypatch):
    assert Client().get("/plugin1-root/").status_code == 200
    monkeypatch.setattr(Plugin1Meta, "enabled", False, raising=False)
    assert Client().get("/plugin1-root/").status_code == 404


@frontend_urls
def test_disabled_plugin_is_indistinguishable_from_a_missing_route(monkeypatch):
    monkeypatch.setattr(Plugin1Meta, "enabled", False, raising=False)
    client = Client()
    disabled = client.get("/plugin1/ping/")
    missing = client.get("/there-is-no-such-route/")
    assert disabled.status_code == missing.status_code == 404
    # Nothing in the response may reveal that a plugin exists but is off.
    assert b"plugin" not in disabled.content.lower()


# --- bundle view -----------------------------------------------------------


@frontend_urls
def test_bundle_is_served_while_enabled():
    response = Client().get("/gdaps/frontend/bundle/plugin1/index.js")
    assert response.status_code == 200
    assert response["Content-Type"] == "text/javascript"
    assert b"TestCard" in b"".join(response.streaming_content)


@frontend_urls
def test_bundle_404s_while_disabled(monkeypatch):
    monkeypatch.setattr(Plugin1Meta, "enabled", False, raising=False)
    assert Client().get("/gdaps/frontend/bundle/plugin1/index.js").status_code == 404


@frontend_urls
def test_bundle_404s_for_an_unknown_plugin():
    assert Client().get("/gdaps/frontend/bundle/nosuch/index.js").status_code == 404


@frontend_urls
def test_bundle_rejects_path_traversal():
    # The bundle view must not become a way to read the rest of the tree.
    response = Client().get("/gdaps/frontend/bundle/plugin1/../../../apps.py")
    assert response.status_code == 404


@frontend_urls
def test_bundle_answers_304_for_an_unchanged_file():
    client = Client()
    first = client.get("/gdaps/frontend/bundle/plugin1/index.js")
    second = client.get(
        "/gdaps/frontend/bundle/plugin1/index.js",
        headers={"if-none-match": first["ETag"]},
    )
    assert second.status_code == 304


@frontend_urls
@override_settings(
    GDAPS={"FRONTEND_SENDFILE": "nginx", "FRONTEND_SENDFILE_ROOT": "/p/"}
)
def test_bundle_offloads_to_nginx():
    response = Client().get("/gdaps/frontend/bundle/plugin1/index.js")
    assert response.status_code == 200
    assert response["X-Accel-Redirect"] == "/p/plugin1/index.js"
    assert response.content == b""


@frontend_urls
@override_settings(GDAPS={"FRONTEND_SENDFILE": "apache"})
def test_bundle_offloads_to_apache():
    response = Client().get("/gdaps/frontend/bundle/plugin1/index.js")
    assert response["X-Sendfile"].endswith("plugin1/frontend/dist/index.js")


# --- state invalidation ----------------------------------------------------


@pytest.mark.django_db
def test_state_reads_the_database_row_over_plugin_meta(monkeypatch):
    monkeypatch.setattr(Plugin1Meta, "enabled", True, raising=False)
    GdapsPlugin.objects.create(name=PLUGIN1, verbose_name="Plugin 1", enabled=False)
    state.reset()
    # The persisted row wins: PluginMeta is only the fallback for plugins that
    # were never synced.
    assert state.plugin_enabled(PLUGIN1) is False


@pytest.mark.django_db
def test_state_falls_back_to_plugin_meta_without_a_row(monkeypatch):
    monkeypatch.setattr(Plugin1Meta, "enabled", False, raising=False)
    state.reset()
    assert state.plugin_enabled(PLUGIN1) is False


@pytest.mark.django_db
def test_save_invalidates_the_snapshot_in_this_process():
    row = GdapsPlugin.objects.create(
        name=PLUGIN1, verbose_name="Plugin 1", enabled=True
    )
    assert state.plugin_enabled(PLUGIN1) is True

    row.enabled = False
    row.save()
    # post_save invalidated the snapshot, so no TTL has to elapse here.
    assert state.plugin_enabled(PLUGIN1) is False


@pytest.mark.django_db
def test_a_second_worker_converges_within_the_ttl(monkeypatch):
    """A write another process made is picked up once the TTL has elapsed.

    The signal only fires in the worker that performed the write, so this is
    the mechanism the *other* workers rely on. Simulated by writing with
    ``update()`` — which bypasses signals exactly like a write from a different
    process does — and then letting the snapshot age out.
    """
    GdapsPlugin.objects.create(name=PLUGIN1, verbose_name="Plugin 1", enabled=True)
    state.reset()
    assert state.plugin_enabled(PLUGIN1) is True

    # The "other worker" writes. No signal reaches this process.
    GdapsPlugin.objects.filter(name=PLUGIN1).update(enabled=False)
    assert state.plugin_enabled(PLUGIN1) is True, "should still serve the snapshot"

    # Age the snapshot out instead of sleeping through the TTL.
    monkeypatch.setattr(state, "_fetched_at", state.time.monotonic() - 3600)
    assert state.plugin_enabled(PLUGIN1) is False


@pytest.mark.django_db
def test_obligatory_plugin_stays_enabled_whatever_the_row_says():
    GdapsPlugin.objects.create(name="gdaps", verbose_name="GDAPS", enabled=False)
    state.reset()
    assert state.plugin_enabled("gdaps") is True


def test_unknown_app_counts_as_enabled():
    # Not a GDAPS plugin at all -> never filtered out.
    assert state.plugin_enabled("django.contrib.staticfiles") is True


# --- template tag ----------------------------------------------------------


@frontend_urls
def test_frontend_head_renders_the_import_map_and_the_shell(rf):
    from django.template import Context, Template

    template = Template("{% load gdaps %}{% frontend_head %}")
    rendered = template.render(Context({"request": rf.get("/")}))
    assert 'type="importmap"' in rendered
    assert 'id="gdaps-frontend-config"' in rendered
    assert "shell.js" in rendered
    assert "/gdaps/frontend/registry.json" in rendered


def test_frontend_head_renders_nothing_without_urls(rf):
    from django.template import Context, Template

    # Default ROOT_URLCONF does not include gdaps.frontend.urls, so there is no
    # registry to point the shell at — better to render nothing than a shell
    # that 404s on every poll.
    template = Template("{% load gdaps %}{% frontend_head %}")
    rendered = template.render(Context({"request": rf.get("/")}))
    assert rendered.strip() == ""
