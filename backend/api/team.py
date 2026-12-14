from django.contrib.auth import login
from django.http import JsonResponse

from api.capture import body, endpoint, require_staff, throttle
from datalayer import team
from datalayer.access import administrator
from datalayer.models import Advisor


@endpoint
def invitation(request):
    blocked = throttle(request, 'team-invitation', 30)
    if blocked:
        return blocked
    if request.method == 'GET':
        row = team.invitation(request.GET.get('token', ''))
        return JsonResponse({'name': row.name, 'email': row.invitation_email})
    if request.method == 'POST':
        value = body(request)
        user = team.accept(value.get('token', ''), str(value.get('password', '')))
        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        return JsonResponse({'ok': True})
    return JsonResponse({}, status=405)


@endpoint
def members(request):
    denied = require_staff(request)
    if denied:
        return denied
    if not administrator(request.user):
        return JsonResponse({'detail': 'Solo el administrador gestiona accesos.'}, status=403)
    if request.method == 'GET':
        return JsonResponse({'members': [{'advisor_id': a.pk, 'email': a.user.email if a.user_id else a.invitation_email,
                             'linked': bool(a.user_id), 'invited_at': a.invited_at.isoformat() if a.invited_at else None}
                            for a in Advisor.objects.select_related('user')]})
    if request.method == 'POST':
        value = body(request)
        return JsonResponse(team.invite(request.user, value.get('advisor_id'), value.get('email')))
    return JsonResponse({}, status=405)
