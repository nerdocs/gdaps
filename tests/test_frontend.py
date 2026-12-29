"""Tests for the frontend layer: registry resolution, gating and invalidation."""

import json
import logging
from pathlib import Path

import pytest
from django.contrib.staticfiles.storage import StaticFilesStorage
from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import CommandError
from django.test import Client, override_settings
from django.utils.translation import gettext_lazy

from gdaps import state
from gdaps.api.interfaces import (
    IFrontendComponent,
    IFrontendRoute,
    ISlot,
    ISlotFamily,
)
from gdaps.frontend import (
    active_engine,
    asset_url,
    bundle_stamp,
    importmap,
    preloads,
    shared_libraries,
    stylesheets,
)
from gdaps.frontend.registry import (
    _reported_duplicates,
    _reported_library_mismatches,
    _reported_routes,
    build,
    incompatible_plugins,
    is_compatible,
    library_satisfies,
    resolve,
    resolve_families,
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


class TranslatedCard(_Component):
    component = "TranslatedCard"
    weight = 30
    label = gettext_lazy("Translated")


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


class TabFamily(ISlotFamily):
    name = "test.tab"
    description = "A family the frontend tests enumerate."


class SecondTabSlot(ISlot):
    name = "test.tab.second"
    family = "test.tab"


class FirstTabSlot(ISlot):
    name = "test.tab.first"
    family = "test.tab"


class OddlyNamedTabSlot(ISlot):
    # A member outside the naming convention: listed, with its full name as slug.
    name = "test.oddtab"
    family = "test.tab"


class EmptyTabSlot(ISlot):
    # A member without a visible component: declared, but not listed.
    name = "test.tab.empty"
    family = "test.tab"


class SecondTab(_Component):
    slot = "test.tab.second"
    component = "SecondTab"
    weight = 20
    label = "Second tab"


class FirstTab(_Component):
    slot = "test.tab.first"
    component = "FirstTab"
    weight = 10
    label = "First tab"


class FirstTabExtra(_Component):
    # A second plugin adding to a tab contributes content, not the caption.
    slot = "test.tab.first"
    component = "FirstTabExtra"
    weight = 30
    label = "Not the caption"


class OddTab(_Component):
    slot = "test.oddtab"
    component = "OddTab"
    weight = 15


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
    area = "inventory"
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


class PublicRoute(_Route):
    name = "test.public"
    path = "/public"
    public = True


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
    TranslatedCard,
    HiddenFromUser,
    FromTheFuture,
    Exploding,
    ListRoute,
    DuplicateListRoute,
    NewRoute,
    DetailRoute,
    RestRoute,
    TrailingSlashRoute,
    PublicRoute,
    NoLeadingSlashRoute,
    MisplacedCatchallRoute,
    BadParamNameRoute,
    UnknownSlotRoute,
    EmptySlotRoute,
    ConditionalRoute,
    RouteFromTheFuture,
    ExplodingRoute,
    SecondTab,
    FirstTab,
    FirstTabExtra,
    OddTab,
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
    assert entry["url"].startswith("/gdaps/frontend/bundle/plugin1/index.js?v=")
    assert entry["label"] == "First"


@frontend_urls
def test_bundle_url_names_the_build_it_wants(request_, tmp_path, monkeypatch):
    """The stamp changes with the file, so the URL of a new build is a new URL.

    That is the whole reason the bundle view may answer immutably — see
    :func:`gdaps.frontend.bundle_stamp`.
    """
    import gdaps.frontend.registry as registry_module

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.js").write_text("export const A = 1;")
    monkeypatch.setattr(registry_module, "bundle_dir", lambda app: dist)

    def url_of():
        return next(
            e
            for e in resolve(request_)["test.dashboard"]
            if e["component"] == "FirstCard"
        )["url"]

    before = url_of()
    (dist / "index.js").write_text("export const A = 2; // rebuilt, other size")
    assert url_of() != before


@frontend_urls
def test_bundle_url_stays_bare_for_an_unbuilt_plugin(request_, tmp_path, monkeypatch):
    """Nothing to stamp, and no reason to invent one: the view 404s anyway."""
    import gdaps.frontend.registry as registry_module

    monkeypatch.setattr(registry_module, "bundle_dir", lambda app: tmp_path / "nothing")
    entry = next(
        e for e in resolve(request_)["test.dashboard"] if e["component"] == "FirstCard"
    )
    assert entry["url"] == "/gdaps/frontend/bundle/plugin1/index.js"


@frontend_urls
def test_a_lazy_label_is_resolved_to_a_string(request_):
    """Plugins translate captions with ``gettext_lazy``; the registry is built
    per request, so the label is resolved there — into a plain string, which
    is what the JSON and the version hash need."""
    entry = next(
        e
        for e in resolve(request_)["test.dashboard"]
        if e["component"] == "TranslatedCard"
    )
    assert entry["label"] == "Translated"
    assert type(entry["label"]) is str
    version_of(resolve(request_))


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


# --- slot families ---------------------------------------------------------


@frontend_urls
def test_families_list_members_in_weight_order(request_):
    members = resolve_families(resolve(request_))["test.tab"]
    assert [m["slot"] for m in members] == [
        "test.tab.first",
        "test.oddtab",
        "test.tab.second",
    ]


@frontend_urls
def test_a_member_carries_its_first_components_caption(request_):
    first = resolve_families(resolve(request_))["test.tab"][0]
    assert first == {
        "slot": "test.tab.first",
        "slug": "first",
        "label": "First tab",
        "weight": 10,
    }


@frontend_urls
def test_a_member_outside_the_convention_keeps_its_full_name_as_slug(request_):
    odd = next(
        m
        for m in resolve_families(resolve(request_))["test.tab"]
        if m["slot"] == "test.oddtab"
    )
    assert odd["slug"] == "test.oddtab"


@frontend_urls
def test_a_member_without_a_visible_component_is_not_listed(request_):
    slots = [m["slot"] for m in resolve_families(resolve(request_))["test.tab"]]
    assert "test.tab.empty" not in slots


@frontend_urls
def test_a_declared_family_without_members_is_an_empty_list(request_):
    class Lonely(ISlotFamily):
        name = "test.lonely"

    try:
        assert resolve_families(resolve(request_))["test.lonely"] == []
    finally:
        ISlotFamily._implementations.discard(Lonely)


@frontend_urls
def test_the_document_carries_families_and_hashes_them(request_):
    document = build(request_)
    assert "test.tab" in document["families"]
    assert document["version"] == version_of(
        {
            "slots": document["slots"],
            "routes": document["routes"],
            "families": document["families"],
            "assets": document["assets"],
        }
    )


def test_check_reports_an_undeclared_family():
    from gdaps.apps import check_slot_families

    class Stray(ISlot):
        name = "test.stray"
        family = "test.nobody"

    try:
        messages = {m.id: m for m in check_slot_families(None)}
        assert "gdaps.E102" in messages
        assert "test.nobody" in messages["gdaps.E102"].msg
    finally:
        ISlot._implementations.discard(Stray)


def test_check_warns_on_a_prefix_without_the_declaration():
    from gdaps.apps import check_slot_families

    class Drifted(ISlot):
        name = "test.tab.drifted"

    try:
        messages = {m.id: m for m in check_slot_families(None)}
        assert "gdaps.W103" in messages
        assert "test.tab.drifted" in messages["gdaps.W103"].msg
    finally:
        ISlot._implementations.discard(Drifted)


def test_check_reports_a_family_declared_twice():
    from gdaps.apps import check_slot_families

    class Again(ISlotFamily):
        name = "test.tab"

    try:
        ids = [m.id for m in check_slot_families(None)]
        assert "gdaps.E104" in ids
    finally:
        ISlotFamily._implementations.discard(Again)


def test_check_is_quiet_for_the_declared_members():
    from gdaps.apps import check_slot_families

    assert check_slot_families(None) == []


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
        "area": "inventory",
        "public": False,
    }


def test_route_area_defaults_to_empty():
    assert IFrontendRoute.area == ""


@frontend_urls
def test_a_route_without_area_carries_an_empty_area(request_):
    assert _route(resolve_routes(request_), "test.detail")["area"] == ""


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
def test_a_public_route_is_offered_to_an_anonymous_request(rf):
    from django.contrib.auth.models import AnonymousUser

    request = rf.get("/")
    request.user = AnonymousUser()
    routes = resolve_routes(request)
    assert _route(routes, "test.public")["public"] is True
    assert _route(routes, "test.list")["public"] is False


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
    assert set(payload) == {
        "version",
        "assets",
        "importmap",
        "slots",
        "routes",
        "families",
    }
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
def test_a_stamped_bundle_url_is_cached_for_good():
    """What takes the revalidation round trip per bundle out of every reload.

    The stamp names one build, so this answer cannot become the wrong one — the
    next build is a different URL.
    """
    client = Client()
    stamp = client.get("/gdaps/frontend/bundle/plugin1/index.js")["ETag"].strip('"')
    response = client.get(f"/gdaps/frontend/bundle/plugin1/index.js?v={stamp}")
    assert response.status_code == 200
    assert response["Cache-Control"] == "private, max-age=31536000, immutable"


@frontend_urls
def test_an_unstamped_or_stale_bundle_url_keeps_revalidating():
    """A URL that does not say which build it means gets no such promise."""
    client = Client()
    bare = client.get("/gdaps/frontend/bundle/plugin1/index.js")
    stale = client.get("/gdaps/frontend/bundle/plugin1/index.js?v=0-0")
    for response in (bare, stale):
        assert response["Cache-Control"] == "private, max-age=0, must-revalidate"


@frontend_urls
def test_a_stamped_bundle_url_is_never_cached_across_users():
    """The gate decides who may fetch a bundle; that answer is one browser's."""
    stamp = Client().get("/gdaps/frontend/bundle/plugin1/index.js")["ETag"].strip('"')
    response = Client().get(f"/gdaps/frontend/bundle/plugin1/index.js?v={stamp}")
    assert "private" in response["Cache-Control"]
    assert "public" not in response["Cache-Control"]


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


@frontend_urls
def test_frontend_head_preloads_the_runtime_and_the_libraries(rf):
    """The two entry points every page needs, fetched before any script runs.

    Without them the browser learns of the runtime only after parsing the shell
    and of a library only after parsing the bundle importing it — three levels
    deep, one round trip each.
    """
    from django.template import Context, Template

    rendered = Template("{% load gdaps %}{% frontend_head %}").render(
        Context({"request": rf.get("/")})
    )
    assert preloads(), "nothing to preload means the assertions below prove nothing"
    for url in preloads():
        assert f'<link rel="modulepreload" href="{url}">' in rendered
    # The library's entry point. The engine contributes its runtime the same way;
    # in this test tree it has no built import map, so only the library is here.
    assert "/static/gdaps/frontend/lib/test-ui/index.js" in preloads()


@pytest.fixture
def hashed_library(monkeypatch):
    """The test library with an ``integrity`` hash recorded for its entry."""
    from tests.plugins.libprovider.frontend import TestUI

    digest = "sha384-" + "A" * 64
    manifest = {
        "imports": {"@test/ui": "index.js", "@test/ui/": "./"},
        "styles": ["index.css"],
        "integrity": {"index.js": digest},
        "version": "1.2.0",
    }
    monkeypatch.setattr(TestUI, "manifest", classmethod(lambda cls: manifest))
    return digest


def test_the_map_carries_the_recorded_integrity(hashed_library):
    """The browser checks every module the map resolves, not only preloads."""
    url = "/static/gdaps/frontend/lib/test-ui/index.js"
    assert importmap()["integrity"] == {url: hashed_library}


def test_no_integrity_section_without_hashes():
    assert "integrity" not in importmap()


@frontend_urls
def test_the_preload_carries_the_recorded_integrity(rf, hashed_library):
    from django.template import Context, Template

    rendered = Template("{% load gdaps %}{% frontend_head %}").render(
        Context({"request": rf.get("/")})
    )
    assert (
        '<link rel="modulepreload" '
        'href="/static/gdaps/frontend/lib/test-ui/index.js" '
        f'integrity="{hashed_library}">'
    ) in rendered


def test_preloads_name_package_entries_only(monkeypatch):
    """A subpath is preloaded by nobody: one page needs it, the rest pay for it.

    Preloading the whole import map is what turns a preload into a regression.
    """
    monkeypatch.setattr(
        active_engine(),
        "importmap",
        classmethod(
            lambda cls: {
                "imports": {
                    "svelte": "/static/svelte.js",
                    "svelte/transition": "/static/svelte/transition.js",
                    "svelte/internal/client": "/static/svelte/internal/client.js",
                }
            }
        ),
    )
    urls = preloads()
    assert "/static/svelte.js" in urls
    assert "/static/svelte/transition.js" not in urls
    assert "/static/svelte/internal/client.js" not in urls
    # The library's entry is in, its prefix mapping is not — a directory is no
    # module, and preloading one fetches nothing.
    assert "/static/gdaps/frontend/lib/test-ui/index.js" in urls
    assert "/static/gdaps/frontend/lib/test-ui/" not in urls


@frontend_urls
def test_no_plugin_bundle_is_preloaded(rf):
    """Which bundles a document needs depends on its slots, which the head does
    not know — and 25 preloads put the one needed first behind two dozen that
    are not."""
    from django.template import Context, Template

    rendered = Template("{% load gdaps %}{% frontend_head %}").render(
        Context({"request": rf.get("/")})
    )
    assert "modulepreload" in rendered
    assert "/gdaps/frontend/bundle/" not in rendered


@frontend_urls
def test_frontend_head_does_not_embed_the_registry_by_default(rf):
    """Tens of kilobytes on every page is not something a host opts out of."""
    from django.template import Context, Template

    rendered = Template("{% load gdaps %}{% frontend_head %}").render(
        Context({"request": rf.get("/")})
    )
    assert "initialRegistry" not in rendered


@frontend_urls
def test_frontend_head_embeds_the_registry_when_asked(rf):
    """The round trip before which no slot can be mounted, gone.

    The embedded document must be the one the shell would have fetched —
    same version, so its first poll finds nothing new and mounts nothing twice.
    """
    from django.template import Context, Template

    request = rf.get("/")
    rendered = Template(
        "{% load gdaps %}{% frontend_head embed_registry=True %}"
    ).render(Context({"request": request}))

    config = json.loads(
        rendered.split('id="gdaps-frontend-config" type="application/json">')[1]
        .split("</script>")[0]
        .replace("\\u003C", "<")
        .replace("\\u003E", ">")
        .replace("\\u0026", "&")
    )
    embedded = config["initialRegistry"]
    assert embedded["version"] == build(request)["version"]
    assert embedded["slots"]["test.dashboard"]
    # The shell still knows where to re-read from; embedding is the first read,
    # not a replacement for the polling.
    assert config["registryUrl"] == "/gdaps/frontend/registry.json"


@frontend_urls
def test_embedding_without_a_request_warns_and_falls_back(caplog):
    """Per-user resolution needs a request; a silent plain fetch would hide that
    the host's opt-in did nothing."""
    from django.template import Context, Template

    with caplog.at_level(logging.WARNING, logger="gdaps.templatetags.gdaps"):
        rendered = Template(
            "{% load gdaps %}{% frontend_head embed_registry=True %}"
        ).render(Context({}))

    assert "initialRegistry" not in rendered
    assert "request" in caplog.text


def test_frontend_head_renders_nothing_without_urls(rf):
    from django.template import Context, Template

    # Default ROOT_URLCONF does not include gdaps.frontend.urls, so there is no
    # registry to point the shell at — better to render nothing than a shell
    # that 404s on every poll.
    template = Template("{% load gdaps %}{% frontend_head %}")
    rendered = template.render(Context({"request": rf.get("/")}))
    assert rendered.strip() == ""


# --- shared libraries ------------------------------------------------------


LIBRARY_APP = "tests.plugins.libprovider.frontend"

#: An app that is obligatory, so it may provide a library — used as the second
#: provider in the collision tests.
OTHER_LIBRARY_APP = "gdaps.frontend"


class HashingStorage(StaticFilesStorage):
    """Stands in for ``ManifestStaticFilesStorage``: it renames what it serves.

    Enough to prove that library URLs go through ``static()`` and are therefore
    rewritten by a hashing storage, without needing a real ``collectstatic``.
    """

    def url(self, name):
        head, dot, extension = name.rpartition(".")
        return super().url(f"{head}.abc123.{extension}" if dot else name)


hashing_storage = override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "tests.test_frontend.HashingStorage"},
    }
)


@pytest.fixture
def extra_library():
    """Let a test declare libraries without leaking them into the other tests."""
    from gdaps.frontend.libraries import IFrontendLibrary

    known = set(IFrontendLibrary._implementations)
    yield IFrontendLibrary
    IFrontendLibrary._implementations.clear()
    IFrontendLibrary._implementations.update(known)


def test_the_map_merges_engine_and_library_specifiers(monkeypatch):
    monkeypatch.setattr(
        active_engine(),
        "importmap",
        classmethod(lambda cls: {"imports": {"svelte": "/static/svelte.js"}}),
    )
    imports = importmap()["imports"]
    assert imports["svelte"] == "/static/svelte.js"
    assert imports["@test/ui"] == "/static/gdaps/frontend/lib/test-ui/index.js"
    assert imports["@test/ui/"] == "/static/gdaps/frontend/lib/test-ui/"


def test_two_libraries_claiming_one_specifier_is_an_error(extra_library):
    class Colliding(extra_library):
        __module__ = OTHER_LIBRARY_APP
        name = "colliding"
        specifiers = ["@test/ui"]
        version = "1.0.0"

    with pytest.raises(ImproperlyConfigured) as error:
        importmap()

    assert "@test/ui" in str(error.value)
    assert "tests.plugins.libprovider" in str(error.value)
    assert "gdaps" in str(error.value)


def test_a_library_may_not_shadow_the_engine(extra_library):
    class Shadowing(extra_library):
        __module__ = LIBRARY_APP
        name = "shadowing"
        specifiers = ["svelte"]
        version = "1.0.0"

    with pytest.raises(ImproperlyConfigured) as error:
        importmap()

    assert "'svelte'" in str(error.value)
    assert "engine" in str(error.value)


def test_a_library_of_a_disableable_plugin_is_rejected(extra_library):
    from gdaps.apps import check_frontend_libraries

    class FromAPlugin(extra_library):
        # plugin1 has a PluginMeta and is not obligatory, so it can be switched
        # off — and a vanishing import map entry breaks *other* plugins.
        __module__ = f"{PLUGIN1}.frontend"
        name = "from-a-plugin"
        specifiers = ["@plugin1/ui"]
        version = "1.0.0"

    ids = [message.id for message in check_frontend_libraries(None)]
    assert "gdaps.E101" in ids
    assert "@plugin1/ui" not in importmap()["imports"]


def test_the_map_is_invariant_under_disabling_a_plugin(monkeypatch):
    before = json.dumps(importmap(), sort_keys=True)
    monkeypatch.setattr(Plugin1Meta, "enabled", False)
    assert json.dumps(importmap(), sort_keys=True) == before


@hashing_storage
def test_library_urls_go_through_static():
    imports = importmap()["imports"]
    assert imports["@test/ui"] == "/static/gdaps/frontend/lib/test-ui/index.abc123.js"
    # A prefix mapping points at a directory, which a hashing storage cannot
    # rename — but it must still be an absolute URL, not a relative path.
    assert imports["@test/ui/"] == "/static/gdaps/frontend/lib/test-ui/"
    assert all(url.startswith("/static/") for url in imports.values())


@frontend_urls
def test_frontend_head_renders_the_merged_map_and_the_stylesheets(rf):
    from django.template import Context, Template

    request = rf.get("/")
    request.csp_nonce = "n0nce"
    rendered = Template("{% load gdaps %}{% frontend_head %}").render(
        Context({"request": request})
    )
    assert 'nonce="n0nce"' in rendered
    assert "@test/ui" in rendered
    assert (
        rendered.count(
            '<link rel="stylesheet" '
            'href="/static/gdaps/frontend/lib/test-ui/index.css">'
        )
        == 1
    )


@frontend_urls
def test_frontend_head_takes_the_nonce_from_djangos_own_csp(rf):
    """Django's built-in CSP keeps the nonce where django-csp's name misses it.

    django-csp publishes ``request.csp_nonce``; Django 6 keeps it private and
    publishes :func:`django.middleware.csp.get_nonce` instead. Reading only the
    first name found nothing there, so the import map went out without a nonce
    — which an enforcing ``script-src 'self'`` drops, taking every bare
    specifier with it and the whole frontend along, reported as nothing but
    *"svelte was a bare specifier"*.
    """
    from django.template import Context, Template

    csp = pytest.importorskip("django.utils.csp", reason="Django < 6.0")

    request = rf.get("/")
    request._csp_nonce = csp.LazyNonce()
    rendered = Template("{% load gdaps %}{% frontend_head %}").render(
        Context({"request": request})
    )

    assert f'nonce="{request._csp_nonce}"' in rendered
    # And asking for it is what puts 'nonce-…' into the header: an ungenerated
    # nonce is falsy, and Django strips the sentinel from the policy.
    assert bool(request._csp_nonce)


def test_an_unbuilt_library_contributes_nothing(tmp_path, caplog):
    with override_settings(GDAPS={"FRONTEND_BUILD_DIR": str(tmp_path)}):
        with caplog.at_level(logging.WARNING, logger="gdaps.frontend.libraries"):
            imports = importmap()["imports"]
    assert "@test/ui" not in imports
    assert "was never built" in caplog.text


def test_library_versions_use_caret_semantics():
    assert library_satisfies("1.2", "1.3.0")
    assert library_satisfies("1.2", "1.2.0")
    assert not library_satisfies("1.2", "2.0.0")
    assert not library_satisfies("1.2", "1.1.9")
    assert not library_satisfies("1.2", "not-a-version")


@frontend_urls
def test_an_incompatible_library_version_drops_the_components(
    request_, monkeypatch, caplog
):
    _reported_library_mismatches.clear()
    monkeypatch.setattr(
        Plugin1Meta, "frontend_libraries", {"@test/ui": "2.0"}, raising=False
    )
    with caplog.at_level(logging.WARNING, logger="gdaps.frontend.registry"):
        assert resolve(request_) == {}
        assert resolve(request_) == {}
    assert caplog.text.count("this host ships 1.2.0") == 1


# --- shared libraries: the build -------------------------------------------


def _bundle(tmp_path, source: str):
    """Write ``source`` as a plugin bundle and point ``bundle_dir`` at it."""
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.js").write_text(source, encoding="utf-8")
    return dist


@pytest.fixture
def build_command(monkeypatch, tmp_path):
    """A ``buildfrontend`` command whose bundle directory is a temporary one."""
    from gdaps.management.commands import buildfrontend

    dist = tmp_path / "dist"
    monkeypatch.setattr(buildfrontend, "bundle_dir", lambda app: dist)
    return buildfrontend.Command()


def _plugin1_app():
    from django.apps import apps as django_apps

    return django_apps.get_app_config("plugin1")


def test_an_inlined_library_fails_the_build(build_command, tmp_path):
    _bundle(tmp_path, 'const x = "__TEST_UI_BUILD__";\n')
    with pytest.raises(CommandError) as error:
        build_command._check_bundle(active_engine(), shared_libraries(), _plugin1_app())
    assert "@test/ui" in str(error.value)
    assert "__TEST_UI_BUILD__" in str(error.value)
    assert "externals.js" in str(error.value)


def test_using_a_library_without_declaring_it_fails_the_build(
    build_command, tmp_path, monkeypatch
):
    monkeypatch.setattr(Plugin1Meta, "frontend_libraries", {}, raising=False)
    _bundle(tmp_path, 'import { count } from "@test/ui";\n')
    with pytest.raises(CommandError) as error:
        build_command._check_bundle(active_engine(), shared_libraries(), _plugin1_app())
    assert "frontend_libraries" in str(error.value)


def test_declaring_a_library_no_bundle_imports_fails_the_build(
    build_command, tmp_path, monkeypatch
):
    monkeypatch.setattr(
        Plugin1Meta, "frontend_libraries", {"@test/ui": "1.2"}, raising=False
    )
    _bundle(tmp_path, 'import { mount } from "svelte";\n')
    with pytest.raises(CommandError) as error:
        build_command._check_bundle(active_engine(), shared_libraries(), _plugin1_app())
    assert "no bundle imports it" in str(error.value)


def test_generated_externals_carry_one_regex_per_library(build_command, tmp_path):
    build_command._write_externals(active_engine(), shared_libraries(), tmp_path)
    written = (tmp_path / ".gdaps" / "externals.js").read_text(encoding="utf-8")
    assert "/^svelte($|\\/)/" in written
    assert "/^@test\\/ui($|\\/)/" in written
    assert '{"@test/ui": "1.2.0"}' in written


# --- shared libraries built on other libraries -----------------------------


@pytest.fixture
def base_library(extra_library):
    """A second library ``@test/ui`` builds on, shipped at 1.4.0."""

    class BaseUI(extra_library):
        __module__ = LIBRARY_APP
        name = "base-ui"
        specifiers = ["@test/base", "@test/base/"]
        version = "1.4.0"
        marker = "__TEST_BASE_BUILD__"

    return BaseUI


@pytest.fixture
def test_ui_floor(monkeypatch):
    """Let ``@test/ui`` declare a floor on ``@test/base``."""
    from tests.plugins.libprovider.frontend import TestUI

    def declare(floors):
        monkeypatch.setattr(TestUI, "frontend_libraries", floors)
        return TestUI

    return declare


def _library_build(tmp_path, source: str) -> None:
    """Write ``source`` as the built ``test-ui`` library below ``tmp_path``."""
    out = tmp_path / "lib" / "test-ui"
    out.mkdir(parents=True)
    (out / "index.js").write_text(source, encoding="utf-8")


def _check_test_ui(tmp_path, library):
    from gdaps.management.commands import buildfrontend

    command = buildfrontend.Command()
    with override_settings(GDAPS={"FRONTEND_BUILD_DIR": str(tmp_path)}):
        command._check_library(shared_libraries(), library)
    return command


def test_a_library_meeting_its_declared_floor_builds(
    base_library, test_ui_floor, tmp_path
):
    library = test_ui_floor({"@test/base": "1.3"})
    _library_build(tmp_path, 'import { x } from "@test/base";\n')
    _check_test_ui(tmp_path, library)


def test_a_library_floor_the_host_does_not_meet_fails_the_build(
    base_library, test_ui_floor, tmp_path
):
    library = test_ui_floor({"@test/base": "1.5"})
    _library_build(tmp_path, 'import { x } from "@test/base";\n')
    with pytest.raises(CommandError) as error:
        _check_test_ui(tmp_path, library)
    assert "TestUI.frontend_libraries" in str(error.value)
    assert "1.4.0" in str(error.value)


def test_a_library_floor_its_build_does_not_import_fails_the_build(
    base_library, test_ui_floor, tmp_path
):
    library = test_ui_floor({"@test/base": "1.4"})
    _library_build(tmp_path, 'import { mount } from "svelte";\n')
    with pytest.raises(CommandError) as error:
        _check_test_ui(tmp_path, library)
    assert "no bundle imports it" in str(error.value)
    assert "this library's build" in str(error.value)


def test_a_library_inlining_another_fails_the_build(
    base_library, test_ui_floor, tmp_path
):
    library = test_ui_floor({})
    _library_build(tmp_path, 'const x = "__TEST_BASE_BUILD__";\n')
    with pytest.raises(CommandError) as error:
        _check_test_ui(tmp_path, library)
    assert "'test-ui' library" in str(error.value)
    assert "@test/base" in str(error.value)


def test_a_library_using_another_undeclared_only_warns(
    base_library, test_ui_floor, tmp_path, capsys
):
    library = test_ui_floor({})
    _library_build(tmp_path, 'import { x } from "@test/base";\n')
    command = _check_test_ui(tmp_path, library)
    assert command  # no CommandError
    assert "TestUI.frontend_libraries does not name it" in capsys.readouterr().err


def test_an_unmet_library_floor_is_a_check_error(base_library, test_ui_floor):
    from gdaps.apps import check_frontend_libraries

    test_ui_floor({"@test/base": "1.4"})
    assert "gdaps.E105" not in [m.id for m in check_frontend_libraries(None)]

    test_ui_floor({"@test/base": "1.5", "@test/missing": "1.0"})
    errors = [m for m in check_frontend_libraries(None) if m.id == "gdaps.E105"]
    assert len(errors) == 2
    assert "ships 1.4.0" in errors[0].msg
    assert "does not provide it" in errors[1].msg


@frontend_urls
def test_a_plugin_on_a_library_with_an_unmet_floor_is_not_mounted(
    request_, monkeypatch, caplog, base_library, test_ui_floor
):
    _reported_library_mismatches.clear()
    monkeypatch.setattr(
        Plugin1Meta, "frontend_libraries", {"@test/ui": "1.2"}, raising=False
    )

    test_ui_floor({"@test/base": "1.4"})
    assert resolve(request_)["test.dashboard"]

    test_ui_floor({"@test/base": "1.5"})
    with caplog.at_level(logging.WARNING, logger="gdaps.frontend.registry"):
        assert resolve(request_) == {}
        assert resolve(request_) == {}
    assert caplog.text.count("uses the frontend library 'test-ui'") == 1
    assert "ships 1.4.0" in caplog.text


def _fake_runtime_install(base_dir):
    """Create the compiler packages ``buildfrontend`` links from the runtime."""
    engine = active_engine()
    for name in engine.compiler_packages:
        (base_dir / ".gdaps-frontend" / engine.name / "node_modules" / name).mkdir(
            parents=True
        )


def test_libraries_are_built_before_the_plugin_bundles(monkeypatch, tmp_path):
    from django.core.management import call_command

    from gdaps.management.commands import buildfrontend
    from tests.plugins.libprovider.frontend import TestUI

    source = tmp_path / "library"
    source.mkdir()
    (source / "package.json").write_text('{"version": "1.2.0"}', encoding="utf-8")
    plugin_frontend = tmp_path / "plugin"
    plugin_frontend.mkdir()
    (plugin_frontend / "package.json").write_text("{}", encoding="utf-8")
    _fake_runtime_install(tmp_path)

    calls = []

    class Recorder:
        @classmethod
        def install(cls, cwd):
            calls.append(("install", Path(cwd)))

        @classmethod
        def run(cls, script, cwd, env=None):
            calls.append((script, Path(cwd)))

    monkeypatch.setattr(TestUI, "source_dir", classmethod(lambda cls: source))
    monkeypatch.setattr(buildfrontend, "detect", lambda directory: Recorder)
    monkeypatch.setattr(
        buildfrontend.Command,
        "_plugins",
        lambda self, only: [(_plugin1_app(), plugin_frontend)],
    )
    monkeypatch.setattr(buildfrontend.Command, "_check_bundle", lambda *a: None)

    with override_settings(
        BASE_DIR=tmp_path, GDAPS={"FRONTEND_BUILD_DIR": str(tmp_path / "out")}
    ):
        call_command("buildfrontend", skip_runtime=True)

    directories = [cwd for _, cwd in calls]
    library_work = tmp_path / ".gdaps-frontend" / "lib" / "test-ui"
    assert directories.index(library_work) < directories.index(plugin_frontend)
    assert (plugin_frontend / ".gdaps" / "externals.js").is_file()


def test_a_library_prepares_its_working_copy_before_the_build(monkeypatch, tmp_path):
    from gdaps.management.commands import buildfrontend
    from tests.plugins.libprovider.frontend import TestUI

    source = tmp_path / "library"
    source.mkdir()
    (source / "package.json").write_text('{"version": "1.2.0"}', encoding="utf-8")
    _fake_runtime_install(tmp_path)
    seen = []

    class Recorder:
        @classmethod
        def install(cls, cwd):
            pass

        @classmethod
        def run(cls, script, cwd, env=None):
            seen.append((Path(cwd) / "generated.json").read_text(encoding="utf-8"))

    def prepare(cls, work_dir):
        (work_dir / "generated.json").write_text("host data", encoding="utf-8")

    monkeypatch.setattr(TestUI, "source_dir", classmethod(lambda cls: source))
    monkeypatch.setattr(TestUI, "prepare", classmethod(prepare))
    monkeypatch.setattr(buildfrontend, "detect", lambda directory: Recorder)
    monkeypatch.setattr(buildfrontend.Command, "_check_library", lambda *a: None)

    with override_settings(
        BASE_DIR=tmp_path, GDAPS={"FRONTEND_BUILD_DIR": str(tmp_path / "out")}
    ):
        buildfrontend.Command()._build_libraries([TestUI])

    assert seen == ["host data"]
    assert not (source / "generated.json").exists()


def test_the_runtime_pins_its_compiler_packages_exactly():
    engine = active_engine()
    package = json.loads(
        (engine.runtime_source_dir() / "package.json").read_text(encoding="utf-8")
    )
    for name in engine.compiler_packages:
        assert package["dependencies"][name][0].isdigit(), name


@pytest.fixture
def compiler_setup(monkeypatch, tmp_path):
    """A runtime install with the compiler packages, and a no-op package manager.

    Returns ``(command, frontend)``; ``frontend`` holds a ``package.json``
    without any compiler package.
    """
    from gdaps.management.commands import buildfrontend

    runtime = tmp_path / "runtime"
    for name in active_engine().compiler_packages:
        (runtime / "node_modules" / name).mkdir(parents=True)
    monkeypatch.setattr(buildfrontend, "_runtime_work_dir", lambda engine: runtime)

    class NoInstall:
        @classmethod
        def install(cls, cwd):
            pass

    monkeypatch.setattr(buildfrontend, "detect", lambda directory: NoInstall)
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "package.json").write_text(
        '{"devDependencies": {"vite": "^6.0.0"}}', encoding="utf-8"
    )
    return buildfrontend.Command(), frontend, runtime


def test_the_runtimes_compiler_is_linked_into_a_plugin(compiler_setup):
    command, frontend, runtime = compiler_setup
    command._install(active_engine(), "plugin1", frontend, frontend)
    for name in active_engine().compiler_packages:
        link = frontend / "node_modules" / name
        assert link.is_symlink()
        assert link.resolve() == (runtime / "node_modules" / name).resolve()


def test_a_transitively_installed_svelte_is_replaced(compiler_setup):
    command, frontend, runtime = compiler_setup
    stray = frontend / "node_modules" / "svelte"
    stray.mkdir(parents=True)
    (stray / "package.json").write_text('{"version": "5.0.0"}', encoding="utf-8")
    command._install(active_engine(), "plugin1", frontend, frontend)
    assert stray.is_symlink()
    assert not (stray / "package.json").exists()


@pytest.mark.parametrize("field", ["dependencies", "devDependencies", "peerDependencies"])
def test_a_plugin_declaring_svelte_fails_the_build(compiler_setup, field):
    command, frontend, runtime = compiler_setup
    (frontend / "package.json").write_text(
        json.dumps({field: {"svelte": "^5.0.0"}}), encoding="utf-8"
    )
    with pytest.raises(CommandError) as error:
        command._install(active_engine(), "plugin1", frontend, frontend)
    assert f"declares 'svelte' in the {field}" in str(error.value)
    assert "remove it" in str(error.value)


def test_a_missing_runtime_install_fails_the_build(compiler_setup):
    import shutil

    command, frontend, runtime = compiler_setup
    shutil.rmtree(runtime)
    with pytest.raises(CommandError) as error:
        command._install(active_engine(), "plugin1", frontend, frontend)
    assert "--skip-runtime" in str(error.value)


def test_standalone_link_installs_into_the_cache_once(monkeypatch, tmp_path):
    from gdaps.frontend import toolchain
    from gdaps.frontend.svelte.__main__ import main

    installs = []

    class FakeManager:
        @classmethod
        def available(cls):
            return True

        @classmethod
        def install(cls, cwd):
            installs.append(cwd)
            for name in active_engine().compiler_packages:
                (cwd / "node_modules" / name).mkdir(parents=True)

    monkeypatch.setattr(toolchain, "MANAGERS", [FakeManager])
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "package.json").write_text("{}", encoding="utf-8")

    assert main([str(frontend)]) == 0
    assert main([str(frontend)]) == 0
    assert len(installs) == 1
    assert installs[0].parent == tmp_path / "cache" / "gdaps"
    assert (frontend / "node_modules" / "svelte").is_symlink()


def test_standalone_link_refuses_a_declared_svelte(tmp_path, capsys):
    from gdaps.frontend.svelte.__main__ import main

    (tmp_path / "package.json").write_text(
        '{"devDependencies": {"svelte": "^5.0.0"}}', encoding="utf-8"
    )
    assert main([str(tmp_path)]) == 1
    assert "declares 'svelte'" in capsys.readouterr().err


# --- build stamps on shared assets ---------------------------------------------

LIBRARY_ENTRY = "gdaps/frontend/lib/test-ui/index.js"
LIBRARY_STYLES = "gdaps/frontend/lib/test-ui/index.css"


@pytest.fixture
def collected(settings, tmp_path):
    """The test library's entry, as ``collectstatic`` leaves it."""
    settings.STATIC_ROOT = str(tmp_path / "collected")
    file = tmp_path / "collected" / LIBRARY_ENTRY
    file.parent.mkdir(parents=True)
    file.write_text("old")
    (file.parent / "index.css").write_text("p {}")
    return file


def test_the_stamp_follows_the_content_not_the_mtime(tmp_path):
    """Replicas that each ran ``collectstatic`` must agree on the URL."""
    import os

    file = tmp_path / "index.js"
    file.write_text("export const a = 1;")
    stamp = bundle_stamp(file)
    os.utime(file, ns=(1, 1))
    assert bundle_stamp(file) == stamp

    file.write_text("export const a = 2;")  # same size, other bytes
    assert bundle_stamp(file) != stamp


def test_a_rebuilt_library_gets_another_url(collected):
    before = importmap()["imports"]["@test/ui"]
    assert before == f"/static/{LIBRARY_ENTRY}?v={bundle_stamp(collected)}"

    collected.write_text("rebuilt")

    assert importmap()["imports"]["@test/ui"] != before


def test_library_stylesheets_are_stamped(collected):
    css = collected.parent / "index.css"
    assert stylesheets() == [f"/static/{LIBRARY_STYLES}?v={bundle_stamp(css)}"]


def test_map_preload_and_integrity_agree_on_the_stamp(collected, hashed_library):
    url = importmap()["imports"]["@test/ui"]
    assert "?v=" in url
    # A differing URL would load the module twice, or drop its hash.
    assert url in preloads()
    assert importmap()["integrity"] == {url: hashed_library}


@frontend_urls
def test_the_rendered_head_preloads_the_stamped_url(collected, rf):
    from django.template import Context, Template

    rendered = Template("{% load gdaps %}{% frontend_head %}").render(
        Context({"request": rf.get("/")})
    )
    url = importmap()["imports"]["@test/ui"]
    assert f'<link rel="modulepreload" href="{url}"' in rendered


def test_debug_stamps_the_source_not_a_leftover_collected_file(
    collected, settings, tmp_path
):
    settings.DEBUG = True
    source = tmp_path / "source" / LIBRARY_ENTRY
    source.parent.mkdir(parents=True)
    source.write_text("current build")
    settings.STATICFILES_DIRS = [str(tmp_path / "source")]

    assert (
        asset_url(LIBRARY_ENTRY) == f"/static/{LIBRARY_ENTRY}?v={bundle_stamp(source)}"
    )
    assert bundle_stamp(source) != bundle_stamp(collected)


def test_a_percent_encoded_name_is_still_stamped(collected):
    name = "gdaps/frontend/lib/test-ui/x y.js"
    (collected.parent / "x y.js").write_text("x")
    assert asset_url(name).startswith("/static/gdaps/frontend/lib/test-ui/x%20y.js?v=")


def test_a_hashed_filename_gets_no_stamp(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "tests.test_frontend.HashingStorage"},
    }
    url = asset_url(LIBRARY_ENTRY)
    assert url.endswith("/index.abc123.js")
    assert "?v=" not in url


class SigningStorage(StaticFilesStorage):
    """Stands in for a storage that signs its URLs, as S3 does."""

    def url(self, name):
        return f"{super().url(name)}?signature=abc"


def test_a_url_with_a_query_gets_no_stamp(collected, settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "tests.test_frontend.SigningStorage"},
    }
    assert asset_url(LIBRARY_ENTRY) == f"/static/{LIBRARY_ENTRY}?signature=abc"


def test_a_storage_without_local_files_gets_no_stamp(monkeypatch):
    def path(self, name):
        raise NotImplementedError

    monkeypatch.setattr(StaticFilesStorage, "path", path)
    assert asset_url(LIBRARY_ENTRY) == f"/static/{LIBRARY_ENTRY}"


def test_an_unset_static_root_gets_no_stamp(settings):
    settings.STATIC_ROOT = None
    assert asset_url(LIBRARY_ENTRY) == f"/static/{LIBRARY_ENTRY}"


def test_a_path_leaving_the_static_root_gets_no_stamp(collected):
    """A broken manifest yields a dead URL, not a 500 on every page."""
    assert "?v=" not in asset_url("../outside.js")


def test_the_shell_is_stamped(settings):
    settings.DEBUG = True
    assert "/shell.js?v=" in active_engine().shell_url()


# --- update announcement --------------------------------------------------------


@frontend_urls
def test_the_head_and_the_registry_agree_on_the_assets(collected, rf):
    from django.template import Context, Template

    from gdaps.frontend.registry import build

    rendered = Template("{% load gdaps %}{% frontend_head %}").render(
        Context({"request": rf.get("/")})
    )
    assert f'"assets": "{build(rf.get("/"))["assets"]}"' in rendered


@frontend_urls
def test_a_rebuilt_library_changes_the_registry_version(collected, request_):
    """Otherwise the registry answers 304 and the shell never learns of it."""
    from gdaps.frontend.registry import build

    before = build(request_)
    collected.write_text("rebuilt")
    after = build(request_)

    assert after["slots"] == before["slots"]
    assert after["assets"] != before["assets"]
    assert after["version"] != before["version"]
