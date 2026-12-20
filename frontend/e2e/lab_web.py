"""Run the browser stress lab with room for bursts of client connections."""

import django
from django.core.management.commands.runserver import Command


class LabServer(Command.server_cls):
    # Chromium opens bursts of connections from 100 simultaneous sessions.
    request_queue_size = 256


if __name__ == "__main__":
    django.setup()
    Command.server_cls = LabServer
    Command().run_from_argv(["manage.py", "runserver", "0.0.0.0:8000", "--noreload"])
