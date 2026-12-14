"""Convenience launcher for the Django POS application."""

import os
import sys
from pathlib import Path


if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "possite.settings")
    sys.path.insert(0, str(Path(__file__).resolve().parent))

    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)
