"""Synthetic states immediately before the actions measured by F4."""

import json
import os
import uuid
from collections import Counter
from datetime import timedelta
from io import BytesIO

from django.conf import settings
from django.contrib.sessions.backends.db import SessionStore
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import Client
from django.utils import timezone
from PIL import Image
from procrastinate.contrib.django.models import ProcrastinateEvent, ProcrastinateJob

from datalayer.models import (
    Advisor,
    Appointment,
    AppointmentOperation,
    AppointmentProposal,
    BookingPolicy,
    CalendarConnection,
    Capture,
    CaptureAgreement,
    CaptureAsset,
    CaptureDelivery,
    CaptureEvent,
    Conversation,
    Message,
    Property,
    Prospect,
    User,
)
from datalayer.public_inventory import public_inventory
from datalayer.publication_authorization import authorize
from worker.google_calendar import encrypt

database = settings.DATABASES["default"]
assert database["NAME"] == "maia_e2e" and database["HOST"] == "db"
assert settings.GOOGLE_CALENDAR_API_ROOT == "http://model:8080/calendar/v3/"

journey = os.environ["MAIA_F4_JOURNEY"]
assert journey in {"capture", "visit"}
automatic = os.environ.get("MAIA_F4_AUTOMATIC") == "1"
stress = os.environ.get("MAIA_F4_STRESS") == "1"
password = "only-for-maia-e2e"
now = timezone.now()


def peak_jobs(jobs):
    outstanding = set()
    peak = 0
    ledger = ProcrastinateEvent.objects.filter(job__in=jobs).order_by("at", "pk")
    for job_id, transition in ledger.values_list("job_id", "type"):
        if transition in {"deferred", "deferred_for_retry"}:
            outstanding.add(job_id)
            peak = max(peak, len(outstanding))
        elif transition in {"succeeded", "failed", "aborted", "cancelled"}:
            outstanding.discard(job_id)
    return peak


if "MAIA_F4_VERIFY" in os.environ:
    if journey == "capture":
        result = {
            "agreements": CaptureAgreement.objects.count(),
            "accepted": Capture.objects.filter(status="accepted").count(),
        }
        if automatic:
            published = Capture.objects.filter(status="published", publication_authorization__state="published")
            ids = Counter({str(pk): 1 for pk in published.values_list("pk", flat=True)})
            events = CaptureEvent.objects.filter(action__in=["automatic_publication", "publication_published"])
            by_action = {
                action: Counter(str(pk) for pk in events.filter(action=action).values_list("capture_id", flat=True))
                for action in ("automatic_publication", "publication_published")
            }
            jobs = ProcrastinateJob.objects.filter(task_name="publish_authorized_capture")
            deliveries = CaptureDelivery.objects.filter(subject__in=[
                "Captación: Propiedad publicada", "Tu propiedad ya está publicada",
            ])
            publication_times = events.filter(action="automatic_publication").values_list("capture_id", "created_at")
            result.update(
                published=len(ids), visible=public_inventory().filter(pk__in=published.values("property_id")).count(),
                events_match=all(counts == ids for counts in by_action.values()),
                jobs_match=Counter(jobs.values_list("args__capture_id", flat=True)) == ids,
                jobs_succeeded=jobs.filter(status="succeeded").count(),
                peak_publication_jobs=peak_jobs(jobs),
                work_remaining=ProcrastinateJob.objects.filter(
                    task_name__in=["publish_authorized_capture", "deliver_capture_message"],
                    status__in=["todo", "doing"],
                ).count(),
                notices_match=all(
                    Counter(str(pk) for pk in deliveries.filter(channel=channel, status=status)
                            .values_list("capture_id", flat=True)) == ids
                    for channel, status in (("email", "stored"), ("telegram", "blocked"), ("whatsapp", "simulated"))
                ),
                notices=deliveries.count(),
                published_ms={str(pk): int(created.timestamp() * 1000) for pk, created in publication_times},
            )
    else:
        jobs = ProcrastinateJob.objects.filter(task_name="process_appointment")
        operation_ids = Counter(str(pk) for pk in AppointmentOperation.objects.values_list("pk", flat=True))
        result = {
            "operations": len(operation_ids),
            "completed": AppointmentOperation.objects.filter(status="completed").count(),
            "confirmed": list(Appointment.objects.filter(status="confirmed").values_list("google_id", flat=True)),
            "jobs_match": Counter(jobs.values_list("args__operation_id", flat=True)) == operation_ids,
            "jobs_succeeded": jobs.filter(status="succeeded").count(),
            "peak_appointment_jobs": peak_jobs(jobs),
            "work_remaining": jobs.filter(status__in=["todo", "doing"]).count(),
        }
elif "MAIA_F4_BATCH" in os.environ:
    keys = json.loads(os.environ["MAIA_F4_BATCH"])
    updated = AppointmentProposal.objects.filter(conversation_id__in=keys).update(created_at=now)
    assert updated == len(keys)
    result = {"ready": updated}
else:
    assert Property.objects.count() == 1000 and Message.objects.count() == 10000
    rounds = int(os.environ.get("MAIA_F4_CASES", os.environ["MAIA_F4_ROUNDS"])) + 2
    session_keys = json.loads(os.environ.get("MAIA_F4_SESSIONS", "[]"))
    properties = list(Property.objects.order_by("pk"))
    conversations = list(Conversation.objects.order_by("created_at", "id"))
    windows = [{"day": day, "start": "08:00", "end": "18:00"} for day in range(7)]
    base = timezone.localtime(now + timedelta(days=2)).replace(hour=8, minute=0, second=0, microsecond=0)
    if journey == "visit":
        BookingPolicy.objects.update_or_create(pk=1, defaults={"horizon_days": 30})
    if journey == "capture":
        image = BytesIO()
        Image.new("RGB", (80, 48), (31, 83, 126)).save(image, format="PNG")
        png = image.getvalue()
        photo = default_storage.save("capture/f4.png", ContentFile(png))
    result = []
    for pair in range(50 if stress else 5):
        advisor_user = User.objects.create_user(
            f"f4-advisor-{pair}@maia-e2e.invalid", password, is_staff=True, crm_role="advisor"
        )
        advisor = Advisor.objects.create(name=f"Asesor F4 {pair}", user=advisor_user)
        if journey == "visit":
            CalendarConnection.objects.create(
                advisor=advisor, subject=f"f4-{pair}", email=advisor_user.email,
                credentials=encrypt({
                    "access_token": "calendar-e2e-token", "expires_at": now.timestamp() + 14400,
                }),
            )
            store = SessionStore(session_key=session_keys[pair]).load()
        else:
            owner_phone = f"+52330001000{pair}"
            owner = User.objects.create_user(
                f"f4-owner-{pair}@maia-e2e.invalid", password, phone=owner_phone,
                verified_phone=owner_phone, phone_verified_at=now, email_verified_at=now,
                phone_verification_simulated=True,
            )
        cases = []
        for round_number in range(rounds):
            index = pair * rounds + round_number
            title = f"Casa F4 {pair}-{round_number:03}"
            prop = properties[index] if index < len(properties) else Property(operation="sale", kind="house")
            prop.title, prop.advisor, prop.published = title, advisor, journey == "visit"
            prop.price, prop.municipality = 500000, "Zapopan"
            prop.visit_windows = windows
            prop.save()
            if journey == "capture":
                cap = Capture.objects.create(
                    owner=owner, advisor=advisor, property=prop, status="approved",
                    revision=1, verified_at=now, reviewed_by=advisor_user, submitted_at=now,
                    data={
                        "kind": "house", "title": title, "operation": "sale", "price": "500000",
                        "municipality": "Zapopan", "state": "Jalisco", "name": "Propietario F4",
                        "currency": "MXN", "neighborhood": "Centro",
                    },
                )
                if automatic:
                    authorize(cap, advisor_user, True)
                    cap.save(update_fields=["publication_authorization"])
                CaptureAsset.objects.bulk_create([
                    CaptureAsset(capture=cap, request_id=uuid.uuid4(), kind="photo", file=photo,
                                 content_type="image/png", position=position, size=len(png))
                    for position in range(5)
                ])
                cases.append({"id": str(cap.pk), "title": title})
            else:
                phone = f"+52331{index:07}"
                prospect = Prospect.objects.create(name=f"Prospecto F4 {index:04}", phone=phone, advisor=advisor)
                row = conversations[index] if index < len(conversations) else Conversation()
                row.prospect, row.advisor, row.browser_id = prospect, advisor, store["browser_id"]
                row.declared_phone, row.verified_phone = phone, phone
                row.phone_verified_at, row.phone_verification_simulated = now, True
                row.save()
                start = base + timedelta(days=round_number // 10, hours=round_number % 10)
                proposal = AppointmentProposal.objects.create(
                    conversation=row, advisor=advisor, property=prop, start=start, end=start + timedelta(hours=1),
                )
                reply = row.messages.order_by("pk").last() or Message(conversation=row)
                reply.role = "assistant"
                reply.text = "Este horario está disponible."
                reply.presentation = [
                    {"kind": "text", "text": reply.text},
                    {"kind": "visit", "proposal_id": str(proposal.pk)},
                ]
                reply.save()
                cases.append({"id": str(row.pk), "title": title, "day": start.date().isoformat()})
        if stress:
            sessions = {}
            users = {"advisor": advisor_user}
            if journey == "capture":
                users["owner"] = owner
            for role, user in users.items():
                client = Client()
                client.force_login(user)
                sessions[role] = client.cookies[settings.SESSION_COOKIE_NAME].value
            result.append({"cases": cases, "sessions": sessions})
        else:
            result.append(cases)

print("F4 " + json.dumps(result), flush=True)
