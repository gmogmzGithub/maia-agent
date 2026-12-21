"""Private storage shared by the archive worker and the administrator API."""

import json

import boto3
from botocore.config import Config
from django.conf import settings


def object_key(fact):
    return f"conversations/{fact.conversation_id}/{fact.message_id}.json"


def object_store():
    return boto3.client(
        "s3", region_name=settings.CONVERSATION_ARCHIVE_REGION,
        endpoint_url=settings.CONVERSATION_ARCHIVE_ENDPOINT or None,
        config=Config(
            signature_version="s3v4", connect_timeout=3, read_timeout=10,
            request_checksum_calculation="when_required" if settings.CONVERSATION_ARCHIVE_ENDPOINT else "when_supported",
            s3={"addressing_style": "path"} if settings.CONVERSATION_ARCHIVE_ENDPOINT else {},
        ),
    )


def archived_message(fact):
    response = object_store().get_object(
        Bucket=settings.CONVERSATION_ARCHIVE_BUCKET, Key=object_key(fact)
    )
    with response["Body"] as body:
        return json.load(body)


def remove_object(store, fact):
    bucket, key = settings.CONVERSATION_ARCHIVE_BUCKET, object_key(fact)
    store.delete_object(Bucket=bucket, Key=key)
    if settings.CONVERSATION_ARCHIVE_VERSIONED:
        versions = store.get_paginator("list_object_versions")
        for page in versions.paginate(Bucket=bucket, Prefix=key):
            for item in page.get("Versions", []) + page.get("DeleteMarkers", []):
                if item["Key"] == key:
                    store.delete_object(Bucket=bucket, Key=key, VersionId=item["VersionId"])
