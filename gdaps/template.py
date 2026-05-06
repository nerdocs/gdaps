"""Helpers for plugins to mutate Django's template ``context_processors``.

Plugins can implement a top-level
``alter_context_processors(context_processors, backend)`` callable in their
main module, which is invoked by
:meth:`gdaps.pluginmanager.PluginManager.alter_context_processors`. Inside
that callable, plugins typically use one of the helpers defined here to
insert their own context processors at a deterministic position relative
to a known anchor (e.g. Django's
``django.template.context_processors.request``).

The ``backend`` argument lets a plugin decide whether to contribute to a
specific template backend (``"django"``, ``"jinja2"``, …) or to skip the
call entirely. Hosts pass the backend identifier they are currently
configuring; the default is ``"django"``.

Both helpers fail loudly via :class:`~django.core.exceptions.ImproperlyConfigured`
if the anchor is not present, so a missing anchor surfaces immediately at
startup rather than producing silently mis-ordered context processors.
"""

from __future__ import annotations

from django.core.exceptions import ImproperlyConfigured

__all__ = ["insert_after", "insert_before"]


def insert_after(
    context_processors: list[str], anchor: str, *to_insert: str
) -> None:
    """Insert one or more context processors immediately after ``anchor``.

    The list is mutated in place. If ``anchor`` is not present in
    ``context_processors``, an
    :class:`~django.core.exceptions.ImproperlyConfigured` is raised — fail
    loudly so plugins do not silently land in the wrong order.

    Args:
        context_processors: The ``context_processors`` list to mutate.
        anchor: Dotted path of an existing context processor. Must already
            be present in ``context_processors``.
        *to_insert: One or more dotted paths of context processors to
            insert directly after ``anchor``, preserving their relative
            order.

    Raises:
        ImproperlyConfigured: If ``anchor`` is not found in
            ``context_processors``.
    """
    if not to_insert:
        return
    try:
        index = context_processors.index(anchor)
    except ValueError as exc:
        raise ImproperlyConfigured(
            f"insert_after: anchor context processor '{anchor}' not found "
            f"in context_processors."
        ) from exc
    context_processors[index + 1 : index + 1] = list(to_insert)


def insert_before(
    context_processors: list[str], anchor: str, *to_insert: str
) -> None:
    """Insert one or more context processors immediately before ``anchor``.

    The list is mutated in place. If ``anchor`` is not present in
    ``context_processors``, an
    :class:`~django.core.exceptions.ImproperlyConfigured` is raised — fail
    loudly so plugins do not silently land in the wrong order.

    Args:
        context_processors: The ``context_processors`` list to mutate.
        anchor: Dotted path of an existing context processor. Must already
            be present in ``context_processors``.
        *to_insert: One or more dotted paths of context processors to
            insert directly before ``anchor``, preserving their relative
            order.

    Raises:
        ImproperlyConfigured: If ``anchor`` is not found in
            ``context_processors``.
    """
    if not to_insert:
        return
    try:
        index = context_processors.index(anchor)
    except ValueError as exc:
        raise ImproperlyConfigured(
            f"insert_before: anchor context processor '{anchor}' not found "
            f"in context_processors."
        ) from exc
    context_processors[index:index] = list(to_insert)
