"""Store and retrieve private conversation objects."""

import json

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.db import transaction
from django.utils import timezone


def _object_key(fact):
    return f"conversations/{fact.conversation_id}/{fact.message_id}.json"


def _object_store():
    return boto3.client(
        "s3", region_name=settings.CONVERSATION_ARCHIVE_REGION,
        endpoint_url=settings.CONVERSATION_ARCHIVE_ENDPOINT or None,
        config=Config(
            signature_version="s3v4", connect_timeout=3, read_timeout=10,
            request_checksum_calculation="when_required" if settings.CONVERSATION_ARCHIVE_ENDPOINT else "when_supported",
            s3={"addressing_style": "path"} if settings.CONVERSATION_ARCHIVE_ENDPOINT else {},
        ),
    )


class ConversationArchive:
    def __init__(self):
        self.store = _object_store()
        self.bucket = settings.CONVERSATION_ARCHIVE_BUCKET

    def write(self, fact, message):
        self.store.put_object(
            Bucket=self.bucket, Key=_object_key(fact), ContentType="application/json",
            Body=json.dumps({
                "text": message.text, "author": fact.detail["author"],
                "created_at": fact.occurred_at.isoformat(),
            }, ensure_ascii=False).encode(),
        )

    def read(self, fact):
        response = self.store.get_object(Bucket=self.bucket, Key=_object_key(fact))
        with response["Body"] as body:
            return json.load(body)

    def delete(self, fact):
        key = _object_key(fact)
        self.store.delete_object(Bucket=self.bucket, Key=key)
        if settings.CONVERSATION_ARCHIVE_VERSIONED:
            versions = self.store.get_paginator("list_object_versions")
            for page in versions.paginate(Bucket=self.bucket, Prefix=key):
                for item in page.get("Versions", []) + page.get("DeleteMarkers", []):
                    if item["Key"] == key:
                        self.store.delete_object(Bucket=self.bucket, Key=key, VersionId=item["VersionId"])


def archive_pending(batch=500):
    from datalayer.conversation_retention import live_facts
    from datalayer.models import ConversationFact, Message

    if not settings.CONVERSATION_ARCHIVE_BUCKET:
        return
    candidates = live_facts().filter(kind="mensaje", archived_at=None)
    keys = list(candidates.order_by("recorded_at", "pk").values_list("pk", flat=True)[:batch])
    if not keys:
        return
    archive = ConversationArchive()
    for key in keys:
        with transaction.atomic():
            fact = live_facts(ConversationFact.objects.select_for_update()).filter(
                pk=key, archived_at=None
            ).first()
            if not fact:
                continue
            message = Message.objects.filter(pk=fact.message_id).first()
            if message:
                archive.write(fact, message)
                fact.archived_at = timezone.now()
                fact.save(update_fields=["archived_at"])


def read_archived(fact):
    from datalayer.conversation_retention import message_is_current

    if not message_is_current(fact.occurred_at):
        return None
    try:
        payload = ConversationArchive().read(fact)
    except (BotoCoreError, ClientError):
        if message_is_current(fact.occurred_at):
            raise
        return None
    return payload if message_is_current(fact.occurred_at) else None
