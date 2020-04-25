import re

from django.core.exceptions import ImproperlyConfigured

default_app_config = "gdaps.apps.GdapsConfig"
with open("CHANGELOG.md") as changelog:
    for line in changelog.readlines():
        match = re.search("^## \[(.*)\] - .*$", line)
        if match:
            __version__ = match.group(1)
