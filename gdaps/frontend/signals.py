"""Tells the host when the frontend registry may have changed.

The shell re-reads ``registry.json`` on a slow fallback interval only — see
``GDAPS["FRONTEND_POLL_INTERVAL"]``. A host that has a push channel to its
open tabs (Server-Sent Events, WebSockets) connects to :data:`registry_changed`
and forwards it; the tabs then call ``window.gdaps.refresh()`` at once instead
of waiting for the next poll::

    from django.dispatch import receiver
    from gdaps.frontend.signals import registry_changed

    @receiver(registry_changed)
    def push(sender, user, **kwargs):
        channel = "everyone" if user is None else f"user-{user.pk}"
        my_bus.publish(channel, {"topic": "registry"})

Two things change a registry between one request and the next, and the signal
covers both: a plugin was enabled, disabled, hidden or shown, and a user's
permissions changed — their groups, their own permissions, or the permissions
of a group. ``user`` names whose registry is affected; ``None`` means every
user's.

The signal is sent once the change is committed, so a receiver that pushes at
once does not race the transaction that made the change.
"""

from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete, post_save
from django.dispatch import Signal

#: Sent when the frontend registry may have changed.
#:
#: Keyword arguments: ``user`` — the user whose registry is affected, or
#: ``None`` if every user's is.
registry_changed = Signal()


def send_registry_changed(sender, user=None) -> None:
    """Send :data:`registry_changed` once the current transaction commits."""
    transaction.on_commit(lambda: registry_changed.send(sender=sender, user=user))


def _plugin_changed(sender, **kwargs) -> None:
    send_registry_changed(sender)


def _auth_changed(sender, instance, action, **kwargs) -> None:
    if not action.startswith("post_"):
        return
    from django.contrib.auth import get_user_model

    # Forward side of ``user.groups`` / ``user.user_permissions``: the instance
    # is the one user affected. Every other side — a group's members or
    # permissions — reaches an unknown number of users.
    user = instance if isinstance(instance, get_user_model()) else None
    send_registry_changed(sender, user=user)


def connect() -> None:
    """Connect the sources of :data:`registry_changed`.

    Called from the engine app's ``ready()``, so nothing is wired in a project
    without a frontend. The auth hooks are only connected when
    ``django.contrib.auth`` is installed — the registry does not depend on it,
    only the usual ``is_available()`` implementations do.
    """
    from django.apps import apps as django_apps

    from gdaps.models import GdapsPlugin

    uid = "gdaps.frontend.registry_changed"
    post_save.connect(_plugin_changed, sender=GdapsPlugin, dispatch_uid=uid)
    post_delete.connect(_plugin_changed, sender=GdapsPlugin, dispatch_uid=uid)

    if not django_apps.is_installed("django.contrib.auth"):
        return
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Group

    User = get_user_model()
    for through in (
        User.groups.through,
        User.user_permissions.through,
        Group.permissions.through,
    ):
        m2m_changed.connect(_auth_changed, sender=through, dispatch_uid=uid)
