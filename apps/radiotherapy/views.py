from datetime import date
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse

from patients.models import Patient
from core.models import ComplianceReason, TREATMENT_STATUS_CHOICES
from core.permissions import is_admin_user
from core.audit import log_action
from documents.models import ClinicalPhoto
from documents.views import save_uploaded_photos
from radiotherapy.models import (
    EBRTIntent, EBRTTechnique, EBRTSite, TreatmentCentre, RTMachine, InterruptionReason,
    EBRTCourse, EBRTCourseSite, EBRTInterruption, BrachyCourse, WeeklyRTFollowUp,
    FEEDING_TUBE_CHOICES,
)
from radiotherapy.scheduler_bridge import (
    get_scheduler_db_path, set_scheduler_db_path, test_scheduler_connection, fetch_ebrt_schedules_for_mr,
)


def _pf(v):
    try:
        return float(v) if v not in (None, '') else None
    except (ValueError, TypeError):
        return None


def _pi(v):
    try:
        return int(v) if v not in (None, '') else None
    except (ValueError, TypeError):
        return None


@login_required
def radiotherapy_hub_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    ebrt = patient.ebrt_courses.filter(soft_deleted=False).select_related('intent', 'technique').prefetch_related('sites__site', 'interruptions')
    brachy = patient.brachy_courses.filter(soft_deleted=False).select_related('linked_ebrt')
    weekly = patient.weekly_rt_reviews.filter(soft_deleted=False).select_related('ebrt_course', 'brachy_course')
    conc = patient.concurrent_chemo_courses.filter(soft_deleted=False).select_related('regimen', 'ebrt_course')
    return render(request, 'radiotherapy/radiotherapy_hub.html', {
        'patient': patient,
        'ebrt_courses': ebrt,
        'brachy_courses': brachy,
        'weekly_reviews': weekly,
        'conc_courses': conc,
    })


@login_required
def ebrt_form_view(request, mr_no, ebrt_course_id=None):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    course = get_object_or_404(EBRTCourse, ebrt_course_id=ebrt_course_id, patient=patient, soft_deleted=False) if ebrt_course_id else None
    if request.method == 'POST':
        obj = course or EBRTCourse(
            patient=patient,
            course_number=patient.ebrt_courses.count() + 1,
            entered_by=request.user.username,
        )
        obj.intent_id = request.POST.get('intent') or None
        obj.technique_id = request.POST.get('technique') or None
        obj.treatment_centre_id = request.POST.get('treatment_centre') or None
        obj.rt_machine_id = request.POST.get('rt_machine') or None
        obj.sim_date = request.POST.get('sim_date') or None
        obj.start_date = request.POST.get('start_date') or None
        obj.end_date = request.POST.get('end_date') or None
        obj.planned_dose_gy = _pf(request.POST.get('planned_dose_gy'))
        obj.delivered_dose_gy = _pf(request.POST.get('delivered_dose_gy'))
        obj.dose_per_fraction_gy = _pf(request.POST.get('dose_per_fraction_gy'))
        obj.fractions_planned = _pi(request.POST.get('fractions_planned'))
        obj.fractions_delivered = _pi(request.POST.get('fractions_delivered'))
        obj.concurrent_chemo_given = request.POST.get('concurrent_chemo_given') == 'on'
        obj.status = request.POST.get('status', 'PLANNED')
        obj.compliance_reason_id = request.POST.get('compliance_reason') or None
        obj.compliance_notes = request.POST.get('compliance_notes', '').strip() or None
        obj.notes = request.POST.get('notes', '').strip() or None
        obj.last_modified_by = request.user.username
        obj.save()

        # Target sites
        obj.sites.all().delete()
        s_ids = request.POST.getlist('target_site_id')
        s_doses = request.POST.getlist('target_site_dose')
        s_fx = request.POST.getlist('target_site_fx')
        for idx, sid in enumerate(s_ids):
            if sid:
                EBRTCourseSite.objects.create(
                    ebrt_course=obj,
                    site_id=sid,
                    dose_gy=_pf(s_doses[idx]) if idx < len(s_doses) else None,
                    fractions=_pi(s_fx[idx]) if idx < len(s_fx) else None,
                )

        # Interruption (quick add)
        if request.POST.get('int_start_date') or request.POST.get('int_gap_days'):
            EBRTInterruption.objects.create(
                ebrt_course=obj,
                start_date=request.POST.get('int_start_date') or None,
                end_date=request.POST.get('int_end_date') or None,
                gap_days=_pi(request.POST.get('int_gap_days')),
                reason_id=request.POST.get('int_reason') or None,
                notes=request.POST.get('int_notes', '').strip() or None,
            )

        save_uploaded_photos(request, patient, 'ebrt', obj.ebrt_course_id, default_category='clinical')
        log_action(request.user, 'UPDATE' if course else 'INSERT', 'tblEBRTCourse', obj.ebrt_course_id, f'Saved EBRT course for {patient.mr_no}')
        messages.success(request, 'EBRT course saved.')
        return redirect('ebrt_edit', mr_no=patient.mr_no, ebrt_course_id=obj.ebrt_course_id)

    photos = ClinicalPhoto.objects.filter(module='ebrt', object_id=course.ebrt_course_id, soft_deleted=False) if course else []
    sched_rows, sched_err = fetch_ebrt_schedules_for_mr(patient.mr_no, name_query=patient.pt_name)
    return render(request, 'radiotherapy/ebrt_form.html', {
        'patient': patient,
        'course': course,
        'intents': EBRTIntent.objects.filter(is_active=True),
        'techniques': EBRTTechnique.objects.filter(is_active=True),
        'ebrt_sites': EBRTSite.objects.filter(is_active=True),
        'centres': TreatmentCentre.objects.filter(is_active=True),
        'machines': RTMachine.objects.filter(is_active=True),
        'int_reasons': InterruptionReason.objects.filter(is_active=True),
        'status_choices': TREATMENT_STATUS_CHOICES,
        'compliance_reasons': ComplianceReason.objects.filter(is_active=True),
        'photos': photos,
        'sites_saved': list(course.sites.select_related('site')) if course else [],
        'interruptions': list(course.interruptions.select_related('reason')) if course else [],
        'scheduler_schedules': sched_rows,
        'scheduler_error': sched_err,
    })


@login_required
def scheduler_lookup_api(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    rows, err = fetch_ebrt_schedules_for_mr(patient.mr_no, name_query=request.GET.get('q') or patient.pt_name)
    return JsonResponse({'ok': err is None, 'error': err, 'schedules': rows})


@login_required
def scheduler_settings_view(request):
    if not is_admin_user(request.user):
        messages.error(request, 'Only Administrators can configure PT Scheduler integration.')
        return redirect('dashboard')
    if request.method == 'POST':
        new_path = request.POST.get('scheduler_db_path', '').strip()
        set_scheduler_db_path(new_path)
        log_action(request.user, 'UPDATE', 'tblAppSettings', 'scheduler_db_path', f'Set PT Scheduler DB path: {new_path}')
        messages.success(request, 'PT Scheduler DB path saved.')
        return redirect('scheduler_settings')
    db_path = get_scheduler_db_path()
    ok, msg, pt_cnt, rt_cnt = test_scheduler_connection(db_path)
    return render(request, 'radiotherapy/scheduler_settings.html', {
        'scheduler_db_path': db_path,
        'conn_ok': ok,
        'conn_msg': msg,
        'pt_cnt': pt_cnt,
        'rt_cnt': rt_cnt,
    })


@login_required
def brachy_form_view(request, mr_no, brachy_course_id=None):
    """Simple H&N Brachytherapy module: planes (1,2,3..), dose prescribed, fractions, timing vs EBRT, clinical + plan pictures."""
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    course = get_object_or_404(BrachyCourse, brachy_course_id=brachy_course_id, patient=patient, soft_deleted=False) if brachy_course_id else None
    if request.method == 'POST':
        obj = course or BrachyCourse(
            patient=patient,
            course_number=patient.brachy_courses.count() + 1,
            entered_by=request.user.username,
        )
        obj.linked_ebrt_id = request.POST.get('linked_ebrt') or None
        obj.timing_relative_to_ebrt = request.POST.get('timing_relative_to_ebrt', 'AFTER_EBRT')
        obj.site = request.POST.get('site', '').strip() or None
        obj.technique = request.POST.get('technique', '').strip() or None
        obj.number_of_planes = max(1, _pi(request.POST.get('number_of_planes')) or 1)
        obj.dose_prescribed_gy = _pf(request.POST.get('dose_prescribed_gy'))
        obj.dose_per_fraction_gy = _pf(request.POST.get('dose_per_fraction_gy'))
        obj.fractions_planned = _pi(request.POST.get('fractions_planned'))
        obj.fractions_delivered = _pi(request.POST.get('fractions_delivered'))
        obj.start_date = request.POST.get('start_date') or None
        obj.end_date = request.POST.get('end_date') or None
        obj.status = request.POST.get('status', 'PLANNED')
        obj.notes = request.POST.get('notes', '').strip() or None
        obj.last_modified_by = request.user.username
        obj.save()

        # Separate Clinical & Plan pictures upload!
        save_uploaded_photos(request, patient, 'brachy', obj.brachy_course_id, default_category='clinical', field_name='clinical_photos')
        save_uploaded_photos(request, patient, 'brachy', obj.brachy_course_id, default_category='plan', field_name='plan_photos')

        log_action(request.user, 'UPDATE' if course else 'INSERT', 'tblBrachyCourse', obj.brachy_course_id, f'Saved Brachy course ({obj.number_of_planes} planes)')
        messages.success(request, 'Brachytherapy record saved.')
        return redirect('brachy_edit', mr_no=patient.mr_no, brachy_course_id=obj.brachy_course_id)

    clinical_photos = ClinicalPhoto.objects.filter(module='brachy', object_id=course.brachy_course_id, photo_category='clinical', soft_deleted=False) if course else []
    plan_photos = ClinicalPhoto.objects.filter(module='brachy', object_id=course.brachy_course_id, photo_category='plan', soft_deleted=False) if course else []
    other_photos = ClinicalPhoto.objects.filter(module='brachy', object_id=course.brachy_course_id, soft_deleted=False).exclude(photo_category__in=['clinical', 'plan']) if course else []
    return render(request, 'radiotherapy/brachy_form.html', {
        'patient': patient,
        'course': course,
        'ebrt_courses': patient.ebrt_courses.filter(soft_deleted=False),
        'timing_choices': BrachyCourse.TIMING_CHOICES,
        'status_choices': TREATMENT_STATUS_CHOICES,
        'clinical_photos': clinical_photos,
        'plan_photos': plan_photos,
        'other_photos': other_photos,
    })


@login_required
def weekly_rt_form_view(request, mr_no, weekly_id=None):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    obj = get_object_or_404(WeeklyRTFollowUp, weekly_id=weekly_id, patient=patient, soft_deleted=False) if weekly_id else None
    if request.method == 'POST':
        rec = obj or WeeklyRTFollowUp(patient=patient, entered_by=request.user.username)
        rec.ebrt_course_id = request.POST.get('ebrt_course') or None
        rec.brachy_course_id = request.POST.get('brachy_course') or None
        rec.week_number = max(1, _pi(request.POST.get('week_number')) or 1)
        rec.visit_date = request.POST.get('visit_date') or date.today()
        rec.fractions_delivered = _pi(request.POST.get('fractions_delivered'))
        rec.dose_delivered_gy = _pf(request.POST.get('dose_delivered_gy'))
        rec.weight_kg = _pf(request.POST.get('weight_kg'))
        for gf in ['mucositis_grade', 'dermatitis_grade', 'dysphagia_grade', 'pain_grade', 'xerostomia_grade', 'voice_grade']:
            setattr(rec, gf, _pi(request.POST.get(gf)))
        rec.feeding_tube = request.POST.get('feeding_tube', 'None')
        rec.treatment_interruption = request.POST.get('treatment_interruption') == 'on'
        rec.gap_days = _pi(request.POST.get('gap_days'))
        rec.interruption_reason = request.POST.get('interruption_reason', '').strip() or None
        rec.notes = request.POST.get('notes', '').strip() or None
        rec.last_modified_by = request.user.username
        rec.save()

        save_uploaded_photos(request, patient, 'weekly_rt', rec.weekly_id, default_category='toxicity')
        log_action(request.user, 'UPDATE' if obj else 'INSERT', 'tblWeeklyRTFollowUp', rec.weekly_id, f'Saved Weekly RT FU Week {rec.week_number}')
        messages.success(request, f'Weekly RT Follow-Up (Week {rec.week_number}) saved.')
        return redirect('weekly_rt_edit', mr_no=patient.mr_no, weekly_id=rec.weekly_id)

    next_week = (patient.weekly_rt_reviews.filter(soft_deleted=False).order_by('-week_number').first().week_number + 1) if patient.weekly_rt_reviews.filter(soft_deleted=False).exists() else 1
    photos = ClinicalPhoto.objects.filter(module='weekly_rt', object_id=obj.weekly_id, soft_deleted=False) if obj else []
    return render(request, 'radiotherapy/weekly_rt_form.html', {
        'patient': patient,
        'obj': obj,
        'next_week': next_week,
        'ebrt_courses': patient.ebrt_courses.filter(soft_deleted=False),
        'brachy_courses': patient.brachy_courses.filter(soft_deleted=False),
        'feeding_choices': FEEDING_TUBE_CHOICES,
        'grade_choices': [(i, f'Grade {i}') for i in range(5)],
        'photos': photos,
    })
