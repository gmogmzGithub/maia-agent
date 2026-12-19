"""HTTP portion of F4, run with manage.py shell in a fresh isolated Compose project."""

import asyncio
import json
import math
import os
import uuid
from collections import Counter
from time import monotonic

import httpx
from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.sessions.backends.db import SessionStore
from procrastinate.contrib.django.models import ProcrastinateJob

from datalayer.models import Conversation, Message, Property

JOURNEYS = ("catalog", "conversation")


def fixture():
    database = settings.DATABASES["default"]
    assert database["NAME"] == "maia_e2e" and database["HOST"] == "db"
    assert not Property.objects.exists() and not Conversation.objects.exists()
    Property.objects.bulk_create([
        Property(title=f"Casa F4 {index:04}", operation="sale", kind="house", municipality="Zapopan",
                 price=500000 + index, published=True)
        for index in range(1000)
    ])
    conversations = Conversation.objects.bulk_create([
        Conversation(browser_id=uuid.uuid4()) for _ in range(1000)
    ])
    Message.objects.bulk_create([
        Message(conversation=row, role="user", text=f"Consulta sintética {index}")
        for row in conversations for index in range(10)
    ])
    return [row.pk for row in conversations]


def metrics(values):
    if not values:
        return {}
    ordered = sorted(values)
    return {
        "ok": len(ordered),
        "p99_ms": round(ordered[math.ceil(len(ordered) * 0.99) - 1], 2),
        "worst_ms": round(ordered[-1], 2),
    }


@sync_to_async
def attach_history(cookie, conversation_id):
    session = SessionStore(session_key=cookie).load()
    Conversation.objects.filter(pk=conversation_id).update(browser_id=session["browser_id"])


async def profile(conversations, concurrency):
    errors = Counter()
    timings = {name: [] for name in JOURNEYS}
    entered = asyncio.Barrier(concurrency)

    async def session(conversation_id):
        async with httpx.AsyncClient(base_url="http://backend:8000", timeout=20, trust_env=False) as client:
            try:
                (await client.get("/api/session")).raise_for_status()
                await attach_history(client.cookies.get(settings.SESSION_COOKIE_NAME), conversation_id)
                path = f"/api/conversations/{conversation_id}"
            except (httpx.HTTPError, KeyError) as error:
                errors[f"prepare:{type(error).__name__}"] += 1
                await entered.wait()
                return
            await entered.wait()
            for iteration in range(1000 // concurrency + 3):
                for name, endpoint, key in (
                    ("catalog", "/api/properties?municipality=Zapopan", "results"),
                    ("conversation", path, "messages"),
                ):
                    before = monotonic()
                    try:
                        response = await client.get(endpoint)
                        if response.status_code != 200:
                            errors[f"{name}:HTTP {response.status_code}"] += 1
                        elif key not in response.json() or (name == "conversation" and len(response.json()[key]) != 10):
                            errors[f"{name}:invalid response"] += 1
                        elif iteration >= 3:
                            timings[name].append((monotonic() - before) * 1000)
                    except (httpx.HTTPError, ValueError) as error:
                        errors[f"{name}:{type(error).__name__}"] += 1

    await asyncio.gather(*(session(conversation_id) for conversation_id in conversations[:concurrency]))
    return {
        "concurrency": concurrency, "expected_per_route": 1000,
        "http": {name: metrics(values) for name, values in timings.items()},
        "errors": dict(errors),
    }


@sync_to_async
def observe_writes(conversation_ids):
    jobs = ProcrastinateJob.objects.filter(task_name="attend_conversation")
    rows = Conversation.objects.filter(pk__in=conversation_ids)
    return {
        "queued_or_running": jobs.filter(status__in=["todo", "doing"]).count(),
        "new_requests": rows.filter(revision=1).count(),
        "duplicate_requests": rows.filter(revision__gt=1).count(),
        "answered": rows.filter(answered_revision=1).count(),
        "assistant_messages": Message.objects.filter(
            conversation_id__in=conversation_ids, role="assistant",
        ).count(),
        "assistant_errors": Message.objects.filter(
            conversation_id__in=conversation_ids, role="assistant", is_error=True,
        ).count(),
    }


async def write_profile(conversation_ids):
    errors = Counter()
    timings = []
    entered = asyncio.Barrier(len(conversation_ids))

    async def session(conversation_id):
        async with httpx.AsyncClient(base_url="http://backend:8000", timeout=20, trust_env=False) as client:
            try:
                session = (await client.get("/api/session")).raise_for_status()
                await attach_history(client.cookies.get(settings.SESSION_COOKIE_NAME), conversation_id)
                headers = {"X-CSRFToken": session.json()["csrf_token"]}
            except (httpx.HTTPError, KeyError) as error:
                errors[f"prepare:{type(error).__name__}"] += 1
                await entered.wait()
                return
            await entered.wait()
            payload = {
                "client_message_id": str(uuid.uuid4()),
                "text": "Consulta posterior a la reanudación. Busco una casa en Zapopan.",
            }
            for phase in ("initial", "replay"):
                before = monotonic()
                try:
                    response = await client.post(
                        f"/api/conversations/{conversation_id}/messages", headers=headers, json=payload,
                    )
                    if response.status_code == 200:
                        timings.append((monotonic() - before) * 1000)
                    else:
                        errors[f"{phase}:HTTP {response.status_code}"] += 1
                except httpx.HTTPError as error:
                    errors[f"{phase}:{type(error).__name__}"] += 1

    before = monotonic()
    pending = asyncio.gather(*(session(conversation_id) for conversation_id in conversation_ids))
    peak = 0
    while True:
        observation = await observe_writes(conversation_ids)
        peak = max(peak, observation["queued_or_running"])
        if pending.done() and not observation["queued_or_running"]:
            break
        if monotonic() - before > 90:
            errors["queue:timeout"] += 1
            break
        await asyncio.sleep(0.25)
    await pending
    print(json.dumps({
        "writes_concurrency": len(conversation_ids), "http": metrics(timings),
        "errors": dict(errors), "peak_queue": peak, "final_state": observation,
        "elapsed_s": round(monotonic() - before, 2),
    }), flush=True)
    assert observation["duplicate_requests"] == 0
    assert observation["assistant_messages"] <= observation["new_requests"] <= len(conversation_ids)


conversations = fixture()
mode = os.environ.get("MAIA_PROFILE_WRITES")
if mode not in {"only", "seed"}:
    for concurrency in (10, 100):
        print(json.dumps(asyncio.run(profile(conversations, concurrency))), flush=True)
    assert Message.objects.count() == 10000
    assert not Property.objects.exclude(published=True).exists()
    assert not ProcrastinateJob.objects.filter(task_name="attend_conversation").exists()
    print("Lecturas sin mensajes nuevos ni trabajos de conversación", flush=True)
if mode in {"1", "only"}:
    asyncio.run(write_profile(conversations[:10]))
    asyncio.run(write_profile(conversations[10:110]))
