"""Check the independently recorded facts on an already restored environment."""

import json
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from datalayer.restore_preflight import verify_restoration


class Command(BaseCommand):
    help = "Verifica una restauración sin reanudar trabajos ni enviar avisos."

    def add_arguments(self, parser):
        parser.add_argument("record", type=Path)
        parser.add_argument("--media-root", type=Path, required=True)

    def handle(self, *args, **options):
        try:
            with options["record"].open(encoding="utf-8") as source:
                record = json.load(source)
            verify_restoration(record, options["media_root"], settings.CALENDAR_ENCRYPTION_KEY)
        except (OSError, KeyError, TypeError, ValidationError, json.JSONDecodeError) as exc:
            raise CommandError("No se pudo leer o validar la bitácora y su material.") from exc
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("Coinciden las revisiones, los archivos y los intentos externos de la bitácora.")
