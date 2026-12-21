from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from datalayer.conversation_history import import_history
from datalayer.models import ConversationFact, ConversationImportCursor
from worker.conversation_analytics import BATCH, classify, project_replies, purge


class Command(BaseCommand):
    help = "Aplica la caducidad de conversaciones en una restauración aislada."

    def handle(self, *args, **options):
        if not settings.CONVERSATION_RETENTION_ENABLED or not settings.CONVERSATION_ARCHIVE_BUCKET:
            raise CommandError("Configura el bucket y habilita la caducidad antes de continuar.")
        while True:
            before = list(ConversationImportCursor.objects.order_by("pk").values_list(
                "pk", "last_at", "last_id"
            ))
            import_history(BATCH)
            after = list(ConversationImportCursor.objects.order_by("pk").values_list(
                "pk", "last_at", "last_id"
            ))
            if before == after:
                break
        while ConversationFact.objects.filter(classified_at=None).exists():
            classify()
        while ConversationFact.objects.filter(expires_at__lte=timezone.now()).exists():
            project_replies()
            purge()
        purge()
        self.stdout.write(self.style.SUCCESS("Caducidad aplicada."))
