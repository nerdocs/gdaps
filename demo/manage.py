#!/usr/bin/env python
"""Entry point of the GDAPS frontend demo project."""

import os
import sys
from pathlib import Path


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "demoproject.settings")
    sys.path.insert(0, str(Path(__file__).resolve().parent))

    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
