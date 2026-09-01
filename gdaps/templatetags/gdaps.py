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
def frontend_head(context) -> dict:
    """Emit the import map, the library stylesheets, the shell config and shell.

    Put it in the ``<head>`` of your base template, before any other module
    script::

        {% load gdaps %}
        <head>
          {% frontend_head %}
        </head>

    Renders nothing at all when no frontend engine is active, so it is safe to
    leave in a template shared with projects that do not use one.
    """
    from gdaps.conf import gdaps_settings
    from gdaps.frontend import active_engine, importmap, stylesheets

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
    return {
        "enabled": True,
        "importmap": mark_safe(json.dumps(importmap()).translate(_SCRIPT_ESCAPES)),
        "stylesheets": stylesheets(),
        "config": {
            "registryUrl": registry_url,
            "pollInterval": gdaps_settings.FRONTEND_POLL_INTERVAL,
        },
        "shell_url": engine.shell_url(),
        # django-csp puts a nonce on the request; without it the attribute is
        # simply omitted.
        "nonce": getattr(request, "csp_nonce", "") if request else "",
    }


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
