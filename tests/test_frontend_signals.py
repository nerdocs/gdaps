"""Tests for ``gdaps.frontend.signals.registry_changed`` and its sources."""

import pytest
from django.contrib.auth.models import Group, Permission, User

from gdaps.frontend.signals import registry_changed
from gdaps.models import GdapsPlugin
from gdaps.tools import set_plugin_enabled

PLUGIN1 = "tests.plugins.plugin1"


@pytest.fixture
def received():
    """The ``user`` of every ``registry_changed`` sent during the test."""
    users = []

    def receiver(sender, user, **kwargs):
        users.append(user)

    registry_changed.connect(receiver)
    yield users
    registry_changed.disconnect(receiver)


@pytest.mark.django_db(transaction=True)
def test_a_plugin_row_change_reaches_everyone(received):
    row = GdapsPlugin.objects.create(name=PLUGIN1, verbose_name="Plugin 1")
    row.enabled = False
    row.save()
    row.delete()
    assert received == [None, None, None]


@pytest.mark.django_db(transaction=True)
def test_set_plugin_enabled_announces_although_it_bypasses_post_save(received):
    GdapsPlugin.objects.create(name=PLUGIN1, verbose_name="Plugin 1")
    received.clear()
    set_plugin_enabled(PLUGIN1, False)
    assert received == [None]


@pytest.mark.django_db
def test_the_signal_waits_for_the_commit(received, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        GdapsPlugin.objects.create(name=PLUGIN1, verbose_name="Plugin 1")
        assert received == [], "not before the transaction committed"
    assert len(callbacks) == 1
    assert received == [None]


@pytest.mark.django_db(transaction=True)
def test_a_users_own_groups_and_permissions_name_the_user(received):
    user = User.objects.create(username="alice")
    group = Group.objects.create(name="staff")
    permission = Permission.objects.first()

    user.groups.add(group)
    user.user_permissions.add(permission)
    user.groups.clear()
    assert received == [user, user, user]


@pytest.mark.django_db(transaction=True)
def test_a_groups_side_reaches_everyone(received):
    user = User.objects.create(username="alice")
    group = Group.objects.create(name="staff")
    permission = Permission.objects.first()

    group.permissions.add(permission)
    group.user_set.add(user)
    assert received == [None, None]


@pytest.mark.django_db(transaction=True)
def test_pre_actions_are_silent(received):
    """``m2m_changed`` fires before and after; only the change itself counts."""
    user = User.objects.create(username="alice")
    user.groups.add(Group.objects.create(name="staff"))
    assert len(received) == 1
