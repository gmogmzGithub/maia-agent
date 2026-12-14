import uuid

import pytest
from django.contrib import admin
from django.test import RequestFactory

from datalayer import closings
from datalayer.admin import ExecutionAdmin, PropertyAdmin
from datalayer.models import Execution, Property
from tests.test_closings import confirm, facts, offer  # noqa: F401
from tests.test_closings import team as team

pytestmark = pytest.mark.django_db(transaction=True)


def test_admin_cannot_bypass_closing_history_by_editing_or_deleting_offer(team):
    request = RequestFactory().get("/admin/")
    request.user = team[0]
    configuration = PropertyAdmin(Property, admin.site)
    prop = offer()
    assert configuration.has_change_permission(request, prop)
    assert configuration.has_delete_permission(request, prop)
    row = closings.create_draft(
        team[0], request_id=uuid.uuid4(), origin="current", offer_id=prop.pk, data=facts(team)
    )
    confirm(team, row)
    assert not configuration.has_change_permission(request, prop)
    assert not configuration.has_delete_permission(request, prop)
    assert configuration.has_change_permission(request, None)
    assert configuration.has_delete_permission(request, None)
    executions = ExecutionAdmin(Execution, admin.site)
    assert not executions.has_add_permission(request) and not executions.has_change_permission(
        request
    )
