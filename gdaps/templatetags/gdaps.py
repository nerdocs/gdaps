import json
import logging

from django import template
from django.template.context import Context
from django.urls import NoReverseMatch, reverse
from django.utils.safestring import mark_safe

from ..api import Interface

logger = logging.getLogger(__name__)

register = template.Library()


#: Same substitutions Django's ``json_script`` applies: they keep a ``</script>``
#: inside the JSON from ending the element early.
_SCRIPT_ESCAPES = {ord(">"): "\\u003E", ord("<"): "\\u003C", ord("&"): "\\u0026"}


@register.inclusion_tag("gdaps/frontend_head.html", takes_context=True)
def frontend_head(context, embed_registry: bool = False) -> dict:
    """Emit the import map, the preloads, the library stylesheets, config and shell.

    Put it in the ``<head>`` of your base template, before any other module
    script::

        {% load gdaps %}
        <head>
          {% frontend_head %}
        </head>

    Renders nothing at all when no frontend engine is active, so it is safe to
    leave in a template shared with projects that do not use one.

    Args:
        embed_registry: resolve the registry here and hand it to the shell in the
            page, instead of letting it fetch ``registry.json`` first. Saves the
            one round trip before which no slot can be mounted — and costs the
            document the whole resolved registry, which on a host with two dozen
            plugins is tens of kilobytes on *every* page carrying this tag. Worth
            it for a single-document app that boots here; not for a
            server-rendered site whose pages mostly show no components at all.
            Off by default for that reason. See docs/advanced/frontend.md.
    """
    from gdaps.conf import gdaps_settings
    from gdaps.frontend import (
        active_engine,
        assets_version,
        importmap,
        preload_links,
        stylesheets,
    )

    engine = active_engine()
    if engine is None:
        return {"enabled": False}

    try:
        registry_url = reverse("gdaps-frontend:registry")
    except NoReverseMatch:
        logger.warning(
            "A GDAPS frontend engine is active, but gdaps.frontend.urls is not "
            "included in the URLconf — no components can be loaded. Add "
            "path('gdaps/frontend/', include('gdaps.frontend.urls')) to urls.py."
        )
        return {"enabled": False}

    request = context.get("request")
    # Computed once, so the map, the preloads, the integrity hashes and the
    # assets version all name the same stamped URLs.
    map_ = importmap()
    styles = stylesheets()
    shell_url = engine.shell_url()
    return {
        "enabled": True,
        "importmap": mark_safe(json.dumps(map_).translate(_SCRIPT_ESCAPES)),
        "preloads": preload_links(map_),
        "stylesheets": styles,
        "config": {
            "registryUrl": registry_url,
            "pollInterval": gdaps_settings.FRONTEND_POLL_INTERVAL,
            "assets": assets_version(map_, styles, shell_url),
            **_initial_registry(request, embed_registry),
        },
        "shell_url": shell_url,
        "nonce": _csp_nonce(request),
    }


def _initial_registry(request, wanted: bool) -> dict:
    """The ``initialRegistry`` entry of the shell config, or nothing.

    Resolving needs the request — the registry is per user — so a template
    rendered without one cannot embed it. That is a mistake worth a warning
    rather than a silent fetch: a host asked for the round trip to go away and
    would not otherwise learn that it did not.
    """
    from gdaps.frontend.registry import build

    if not wanted:
        return {}
    if request is None:
        logger.warning(
            "frontend_head was asked to embed the registry, but the template "
            "context has no 'request' — the registry is resolved per user and "
            "cannot be built without one. The shell fetches it instead. Add "
            "django.template.context_processors.request, or render with "
            "a RequestContext."
        )
        return {}
    return {"initialRegistry": build(request)}


def _csp_nonce(request) -> str:
    """The per-request CSP nonce, from whichever CSP implementation is in play.

    The two put it in different places, and reading only one of them yields no
    attribute at all — which renders an import map without a nonce. Under a
    ``script-src`` that does not allow inline scripts the browser then drops the
    map and every bare specifier in it, so the whole frontend fails to boot with
    nothing but *"svelte was a bare specifier"* to go on.

    * **django-csp** publishes it as ``request.csp_nonce``.
    * **Django's own CSP** (6.0+) keeps it private as ``request._csp_nonce`` and
      publishes it through :func:`django.middleware.csp.get_nonce`.

    Returns the empty string when neither is active, so the attribute is simply
    omitted.

    Resolved to a ``str`` here, deliberately. The nonce is lazy and stays
    *falsy* until something asks for its value — so leaving that to the template
    would make ``{% if nonce %}`` skip the attribute *and* leave the nonce
    ungenerated, which is also what keeps ``'nonce-…'`` out of the header. Both
    halves of the protection would be missing, and the map would go out bare.
    """
    if request is None:
        return ""
    nonce = getattr(request, "csp_nonce", None)
    if nonce is None:
        try:
            from django.middleware.csp import get_nonce
        except ImportError:  # Django < 6.0 — django-csp or nothing
            return ""
        nonce = get_nonce(request)
    return str(nonce) if nonce is not None else ""


@register.tag(name="render_plugins")
def do_render_plugins(parser, token):
    """A template tag that renders all plugins that implement the given interface.

    Args:
        parser (Parser): The template parser.
        token (Token): The tag token.

    Returns:
        PluginNode: The node that does the rendering.

    Raises:
        TemplateSyntaxError: If the tag is no valid identifier.
    """
    try:
        tag_name, interface_name = token.split_contents()
    except ValueError:
        raise template.TemplateSyntaxError(
            "%r tag requires exactly one argument: The interface to render"
            % token.contents.split()[0]
        )
    # remove quotes, if there
    if interface_name[0] == interface_name[-1] and interface_name[0] in ('"', "'"):
        interface_name = interface_name[1:-1]
    if not interface_name.isidentifier():
        raise template.TemplateSyntaxError(
            f"'{interface_name}' is not a valid Python identifier."
        )
    return PluginNode(Interface[interface_name])


class PluginNode(template.Node):
    """
    A node that renders all plugins that implement a given interface.

    Args:
        interface (Interface): The interface to render.
    """

    def __init__(self, interface: Interface):
        self.interface = interface

    def render(self, context: Context) -> str:
        if self not in context.render_context:
            context.render_context[self] = self.interface

        interface = context.render_context[self]
        content = ""
        for plugin in interface:  # type: ITemplatePlugin
            plugin_context = plugin.get_plugin_context(context)
            template = context.template.engine.get_template(plugin.template_name)
            content += template.render(context=plugin_context)
        return content
