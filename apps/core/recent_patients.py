import re
from django.utils import timezone
from core.models import UserRecentPatient

MR_PATH_PATTERNS = [
    re.compile(r'^/patients/([^/]+)/'),
    re.compile(r'^/clinical/patient/([^/]+)/'),
    re.compile(r'^/investigations/patient/([^/]+)/'),
    re.compile(r'^/mdt/patient/([^/]+)/'),
    re.compile(r'^/radiotherapy/patient/([^/]+)/'),
    re.compile(r'^/systemic/patient/([^/]+)/'),
    re.compile(r'^/followup/patient/([^/]+)/'),
    re.compile(r'^/documents/patient/([^/]+)/'),
]

RESERVED = {'search', 'register', 'new', 'api', 'delete', 'edit'}


def touch_recent_patient(user, patient):
    if not user or not user.is_authenticated or not patient:
        return
    try:
        UserRecentPatient.objects.update_or_create(
            user=user,
            patient=patient,
            defaults={'last_opened_at': timezone.now()},
        )
        # Keep at most 30 records per user
        keep_ids = list(
            UserRecentPatient.objects.filter(user=user)
            .order_by('-last_opened_at')
            .values_list('id', flat=True)[:30]
        )
        if keep_ids:
            UserRecentPatient.objects.filter(user=user).exclude(id__in=keep_ids).delete()
    except Exception:
        pass


class RecentPatientMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.user.is_authenticated and request.method == 'GET' and response.status_code == 200:
            path = request.path
            for pat in MR_PATH_PATTERNS:
                m = pat.match(path)
                if m:
                    mr_no = m.group(1)
                    if mr_no.lower() not in RESERVED:
                        try:
                            from patients.models import Patient
                            pt = Patient.objects.filter(mr_no=mr_no, soft_deleted=False).first()
                            if pt:
                                touch_recent_patient(request.user, pt)
                        except Exception:
                            pass
                    break
        return response
