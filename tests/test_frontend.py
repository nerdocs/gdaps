"""Tests for the frontend layer: registry resolution, gating and invalidation."""

import json
import logging

import pytest
from django.test import Client, override_settings

from gdaps import state
from gdaps.api.interfaces import IFrontendComponent, IFrontendRoute, ISlot
from gdaps.frontend import active_engine
from gdaps.frontend.registry import (
    _reported_duplicates,
    _reported_routes,
    build,
    incompatible_plugins,
    is_compatible,
    resolve,
    resolve_routes,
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


class EmptyScreenSlot(ISlot):
    name = "test.empty"
    description = "A declared slot that no visible component fills."


class _Route(IFrontendRoute):
    """Base for the test routes, so they all appear to ship with plugin1."""

    __abstract__ = True

    slot = "test.dashboard"
    frontend_api_version = "1.0"


class ListRoute(_Route):
    name = "test.list"
    path = "/things"
    label = "Things"
    icon = "list"
    nav = True
    weight = 10


class DuplicateListRoute(_Route):
    name = "test.list-again"
    path = "/things"
    weight = 99


class NewRoute(_Route):
    name = "test.new"
    path = "/things/new"


class DetailRoute(_Route):
    name = "test.detail"
    path = "/things/:thingId"


class RestRoute(_Route):
    name = "test.rest"
    path = "/things/*rest"


class TrailingSlashRoute(_Route):
    name = "test.trailing"
    path = "/trailing/"


class NoLeadingSlashRoute(_Route):
    name = "test.no-leading-slash"
    path = "things"


class MisplacedCatchallRoute(_Route):
    name = "test.misplaced-catchall"
    path = "/things/*rest/more"


class BadParamNameRoute(_Route):
    name = "test.bad-param"
    path = "/things/:1bad"


class UnknownSlotRoute(_Route):
    name = "test.unknown-slot"
    path = "/unknown-slot"
    slot = "test.nosuchslot"


class EmptySlotRoute(_Route):
    name = "test.empty-slot"
    path = "/empty"
    slot = "test.empty"


class ConditionalRoute(_Route):
    name = "test.conditional"
    path = "/conditional"

    @classmethod
    def is_available(cls, request):
        return getattr(request, "may_route", False)


class RouteFromTheFuture(_Route):
    name = "test.future"
    path = "/future"
    frontend_api_version = "99.0"


class ExplodingRoute(_Route):
    name = "test.exploding"
    path = "/exploding"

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
    ListRoute,
    DuplicateListRoute,
    NewRoute,
    DetailRoute,
    RestRoute,
    TrailingSlashRoute,
    NoLeadingSlashRoute,
    MisplacedCatchallRoute,
    BadParamNameRoute,
    UnknownSlotRoute,
    EmptySlotRoute,
    ConditionalRoute,
    RouteFromTheFuture,
    ExplodingRoute,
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


# --- client routes ---------------------------------------------------------


def _route(routes, name):
    return next((r for r in routes if r["name"] == name), None)


def _index(routes, name):
    return [r["name"] for r in routes].index(name)


@frontend_urls
def test_route_entry_carries_exactly_the_declared_data(request_):
    # No bundle URL and no component name: a route names a slot, and the slot's
    # components are resolved the usual way.
    assert _route(resolve_routes(request_), "test.list") == {
        "name": "test.list",
        "path": "/things",
        "slot": "test.dashboard",
        "plugin": "plugin1",
        "label": "Things",
        "icon": "list",
        "weight": 10,
        "nav": True,
    }


@frontend_urls
def test_static_beats_dynamic_beats_catchall(request_):
    routes = resolve_routes(request_)
    assert (
        _index(routes, "test.new")
        < _index(routes, "test.detail")
        < _index(routes, "test.rest")
    )


@frontend_urls
def test_trailing_slash_is_normalized_away(request_):
    assert _route(resolve_routes(request_), "test.trailing")["path"] == "/trailing"


@frontend_urls
def test_a_malformed_path_drops_only_that_route(request_):
    names = [r["name"] for r in resolve_routes(request_)]
    assert "test.no-leading-slash" not in names
    assert "test.misplaced-catchall" not in names
    assert "test.bad-param" not in names
    assert "test.list" in names


@frontend_urls
def test_a_route_pointing_at_an_undeclared_slot_is_dropped(request_):
    names = [r["name"] for r in resolve_routes(request_)]
    assert "test.unknown-slot" not in names


@frontend_urls
def test_a_route_whose_slot_has_no_visible_component_is_dropped(request_):
    # The slot is declared, but nothing the user may see fills it — routing
    # there would show a blank screen.
    names = [r["name"] for r in resolve_routes(request_)]
    assert "test.empty-slot" not in names


@frontend_urls
def test_is_available_gates_a_route(request_, rf):
    assert _route(resolve_routes(request_), "test.conditional") is None
    allowed = rf.get("/")
    allowed.may_route = True
    assert _route(resolve_routes(allowed), "test.conditional") is not None


@frontend_urls
def test_a_broken_is_available_does_not_break_the_routes(request_):
    names = [r["name"] for r in resolve_routes(request_)]
    assert "test.exploding" not in names
    assert "test.list" in names


@frontend_urls
def test_a_route_with_an_unsupported_api_version_is_excluded(request_):
    names = [r["name"] for r in resolve_routes(request_)]
    assert "test.future" not in names


@frontend_urls
def test_disabled_plugin_has_no_routes(request_, monkeypatch):
    monkeypatch.setattr(Plugin1Meta, "enabled", False, raising=False)
    assert resolve_routes(request_) == []


@frontend_urls
@pytest.mark.django_db
def test_hidden_plugin_has_no_routes(request_):
    GdapsPlugin.objects.create(
        name=PLUGIN1, verbose_name="Plugin 1", enabled=True, hidden=True
    )
    state.reset()
    assert resolve_routes(request_) == []


@frontend_urls
def test_two_routes_on_the_same_path_are_both_kept(request_):
    routes = resolve_routes(request_)
    same_path = [r["name"] for r in routes if r["path"] == "/things"]
    # Both survive, ordered by weight — GDAPS does not raise, because a
    # collision may exist for one user only.
    assert same_path == ["test.list", "test.list-again"]


@frontend_urls
def test_a_duplicated_path_is_reported_once(request_, caplog):
    _reported_duplicates.clear()
    with caplog.at_level(logging.WARNING, logger="gdaps.frontend.registry"):
        resolve_routes(request_)
        resolve_routes(request_)
    assert caplog.text.count("is declared more than once") == 1


@frontend_urls
def test_a_broken_route_is_reported_once(request_, caplog):
    _reported_routes.clear()
    with caplog.at_level(logging.WARNING, logger="gdaps.frontend.registry"):
        resolve_routes(request_)
        resolve_routes(request_)
    assert caplog.text.count("test.nosuchslot") == 1


@frontend_urls
def test_build_emits_the_routes(request_):
    document = build(request_)
    assert isinstance(document["routes"], list)
    assert _route(document["routes"], "test.list") is not None


@frontend_urls
def test_version_changes_when_only_the_routes_change(request_, rf):
    routed = rf.get("/")
    routed.may_route = True
    # Same components, one route more — the shell must still notice.
    assert resolve(request_) == resolve(routed)
    assert build(request_)["version"] != build(routed)["version"]


@frontend_urls
def test_routes_are_stable_across_registration_order(request_, monkeypatch):
    first = build(request_)
    # The registrations live in a set, so their iteration order is already
    # nothing to rely on. Reverse it to make sure the total sort is what
    # decides — two workers must emit the same list and the same hash.
    monkeypatch.setattr(
        IFrontendRoute,
        "_implementations",
        list(IFrontendRoute._implementations)[::-1],
    )
    second = build(request_)
    assert first["routes"] == second["routes"]
    assert first["version"] == second["version"]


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
    assert set(payload) == {"version", "importmap", "slots", "routes"}
    assert isinstance(payload["routes"], list)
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
