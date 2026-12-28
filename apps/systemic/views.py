from datetime import date
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages

from patients.models import Patient
from core.models import ComplianceReason, TREATMENT_STATUS_CHOICES
from core.audit import log_action
from systemic.models import (
    ChemoAgent, ChemoRegimen, ChemoRoute, DoseUnit, ResponseStatus,
    NASTCourse, NASTCycle, NASTDrug,
    ConcurrentChemoCourse, ConcurrentChemoCycle, ConcurrentChemoDrug,
    AdjuvantSASTCourse, AdjuvantSASTCycle, AdjuvantSASTDrug,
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


SYSTEMIC_MAP = {
    'nast': (NASTCourse, NASTCycle, NASTDrug, 'nast_course_id', 'NAST (Neoadjuvant Systemic Therapy)'),
    'concurrent': (ConcurrentChemoCourse, ConcurrentChemoCycle, ConcurrentChemoDrug, 'conc_course_id', 'Concurrent Systemic Therapy'),
    'adjuvant': (AdjuvantSASTCourse, AdjuvantSASTCycle, AdjuvantSASTDrug, 'adj_course_id', 'Adjuvant SAST'),
}


@login_required
def systemic_hub_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    return render(request, 'systemic/systemic_hub.html', {
        'patient': patient,
        'nast_courses': patient.nast_courses.filter(soft_deleted=False).select_related('regimen', 'response_status').prefetch_related('cycles__drugs__agent'),
        'conc_courses': patient.concurrent_chemo_courses.filter(soft_deleted=False).select_related('regimen', 'ebrt_course').prefetch_related('cycles__drugs__agent'),
        'adj_courses': patient.adjuvant_sast_courses.filter(soft_deleted=False).select_related('regimen', 'response_status').prefetch_related('cycles__drugs__agent'),
    })


@login_required
def systemic_course_form_view(request, mr_no, therapy_type, course_id=None):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    if therapy_type not in SYSTEMIC_MAP:
        return redirect('systemic_hub', mr_no=mr_no)
    CourseCls, CycleCls, DrugCls, pk_field, title = SYSTEMIC_MAP[therapy_type]
    course = get_object_or_404(CourseCls, **{pk_field: course_id, 'patient': patient, 'soft_deleted': False}) if course_id else None

    if request.method == 'POST':
        action = request.POST.get('action', 'save_course')
        if action == 'save_course':
            obj = course or CourseCls(patient=patient, entered_by=request.user.username)
            if hasattr(obj, 'course_number') and not course:
                obj.course_number = CourseCls.objects.filter(patient=patient).count() + 1
            if therapy_type == 'concurrent':
                obj.ebrt_course_id = request.POST.get('ebrt_course') or None
            obj.regimen_id = request.POST.get('regimen') or None
            obj.regimen_other = request.POST.get('regimen_other', '').strip() or None
            obj.start_date = request.POST.get('start_date') or None
            obj.end_date = request.POST.get('end_date') or None
            obj.cycles_planned = _pi(request.POST.get('cycles_planned'))
            obj.cycles_delivered = _pi(request.POST.get('cycles_delivered'))
            obj.status = request.POST.get('status', 'PLANNED')
            if hasattr(obj, 'response_status'):
                obj.response_status_id = request.POST.get('response_status') or None
            if hasattr(obj, 'response_notes'):
                obj.response_notes = request.POST.get('response_notes', '').strip() or None
            obj.compliance_reason_id = request.POST.get('compliance_reason') or None
            obj.compliance_notes = request.POST.get('compliance_notes', '').strip() or None
            obj.notes = request.POST.get('notes', '').strip() or None
            obj.last_modified_by = request.user.username
            obj.save()
            log_action(request.user, 'UPDATE' if course else 'INSERT', CourseCls._meta.db_table, getattr(obj, pk_field), f'Saved {title} for {patient.mr_no}')
            messages.success(request, f'{title} course saved.')
            return redirect('systemic_course_edit', mr_no=patient.mr_no, therapy_type=therapy_type, course_id=getattr(obj, pk_field))

        elif action == 'add_cycle' and course:
            cnum = _pi(request.POST.get('cycle_number')) or (course.cycles.count() + 1)
            cyc = CycleCls.objects.create(
                course=course,
                cycle_number=cnum,
                cycle_date=request.POST.get('cycle_date') or date.today(),
                toxicity_notes=request.POST.get('toxicity_notes', '').strip() or None,
                dose_reduced=request.POST.get('dose_reduced') == 'on',
                delayed=request.POST.get('delayed') == 'on',
                delay_reason=request.POST.get('delay_reason', '').strip() or None,
                notes=request.POST.get('cycle_notes', '').strip() or None,
            )
            a_ids = request.POST.getlist('agent_id')
            a_doses = request.POST.getlist('drug_dose')
            a_units = request.POST.getlist('dose_unit_id')
            a_routes = request.POST.getlist('route_id')
            for idx, aid in enumerate(a_ids):
                if aid:
                    DrugCls.objects.create(
                        cycle=cyc,
                        agent_id=aid,
                        dose=_pf(a_doses[idx]) if idx < len(a_doses) else None,
                        dose_unit_id=(a_units[idx] or None) if idx < len(a_units) else None,
                        route_id=(a_routes[idx] or None) if idx < len(a_routes) else None,
                    )
            course.cycles_delivered = course.cycles.count()
            course.save(update_fields=['cycles_delivered'])
            messages.success(request, f'Added Cycle {cnum}.')
            return redirect('systemic_course_edit', mr_no=patient.mr_no, therapy_type=therapy_type, course_id=getattr(course, pk_field))

    return render(request, 'systemic/course_form.html', {
        'patient': patient,
        'therapy_type': therapy_type,
        'title': title,
        'course': course,
        'course_id': getattr(course, pk_field) if course else None,
        'cycles': course.cycles.prefetch_related('drugs__agent', 'drugs__dose_unit', 'drugs__route') if course else [],
        'regimens': ChemoRegimen.objects.filter(is_active=True),
        'agents': ChemoAgent.objects.filter(is_active=True),
        'routes': ChemoRoute.objects.filter(is_active=True),
        'dose_units': DoseUnit.objects.filter(is_active=True),
        'responses': ResponseStatus.objects.filter(is_active=True),
        'status_choices': TREATMENT_STATUS_CHOICES,
        'compliance_reasons': ComplianceReason.objects.filter(is_active=True),
        'ebrt_courses': patient.ebrt_courses.filter(soft_deleted=False),
        'has_response': therapy_type in ('nast', 'adjuvant'),
        'is_nast': therapy_type == 'nast',
        'next_cycle_num': (course.cycles.count() + 1) if course else 1,
    })
