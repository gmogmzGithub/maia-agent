from django.core.management.base import BaseCommand, CommandError

from datalayer.conversation_retention import apply_restored_retention


class Command(BaseCommand):
    help = "Aplica la caducidad de conversaciones en una restauración aislada."

    def handle(self, *args, **options):
        try:
            apply_restored_retention()
        except (ValueError, RuntimeError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS("Caducidad aplicada."))
