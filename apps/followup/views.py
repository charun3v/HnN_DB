from datetime import date
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages

from patients.models import Patient
from systemic.models import ResponseStatus
from core.audit import log_action
from documents.models import ClinicalPhoto
from documents.views import save_uploaded_photos
from followup.models import (
    DiseaseStatus, FollowUpContactType, ProxyStatus, RecurrenceSite, CauseOfDeath, FollowUpStatus,
)


@login_required
def followup_list_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    records = patient.follow_up_records.filter(soft_deleted=False).select_related('disease_status', 'contact_type', 'response_status').prefetch_related('recurrence_sites')
    return render(request, 'followup/followup_list.html', {'patient': patient, 'records': records})


@login_required
def followup_form_view(request, mr_no, followup_id=None):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    rec = get_object_or_404(FollowUpStatus, follow_up_status_id=followup_id, patient=patient, soft_deleted=False) if followup_id else None
    if request.method == 'POST':
        obj = rec or FollowUpStatus(patient=patient, entered_by=request.user.username)
        obj.encounter_id = request.POST.get('encounter') or None
        obj.follow_up_date = request.POST.get('follow_up_date') or date.today()
        obj.next_follow_up_date = request.POST.get('next_follow_up_date') or None
        obj.contact_type_id = request.POST.get('contact_type') or None
        obj.proxy_status_id = request.POST.get('proxy_status') or None
        obj.vital_status = request.POST.get('vital_status', 'Alive')
        obj.date_of_death = request.POST.get('date_of_death') or None
        obj.cause_of_death_id = request.POST.get('cause_of_death') or None
        obj.disease_status_id = request.POST.get('disease_status') or None
        obj.response_status_id = request.POST.get('response_status') or None
        obj.recurrence_detected = request.POST.get('recurrence_detected') == 'on'
        obj.date_of_recurrence = request.POST.get('date_of_recurrence') or None
        obj.recurrence_confirmed_by = request.POST.get('recurrence_confirmed_by', '').strip() or None
        obj.recurrence_local = request.POST.get('recurrence_local') == 'on'
        obj.recurrence_nodal = request.POST.get('recurrence_nodal') == 'on'
        obj.recurrence_distant = request.POST.get('recurrence_distant') == 'on'
        obj.second_primary = request.POST.get('second_primary') == 'on'
        obj.recurrence_treatment_plan = request.POST.get('recurrence_treatment_plan', '').strip() or None
        obj.swallowing_status = request.POST.get('swallowing_status', '').strip() or None
        obj.speech_voice_status = request.POST.get('speech_voice_status', '').strip() or None
        obj.late_toxicity_notes = request.POST.get('late_toxicity_notes', '').strip() or None
        obj.notes = request.POST.get('notes', '').strip() or None
        obj.last_modified_by = request.user.username
        obj.save()
        obj.recurrence_sites.set(request.POST.getlist('recurrence_sites'))
        save_uploaded_photos(request, patient, 'followup', obj.follow_up_status_id, default_category='clinical')
        log_action(request.user, 'UPDATE' if rec else 'INSERT', 'tblFollowUpStatus', obj.follow_up_status_id, f'Saved follow-up for {patient.mr_no}')
        messages.success(request, 'Follow-up visit saved.')
        return redirect('followup_edit', mr_no=patient.mr_no, followup_id=obj.follow_up_status_id)

    photos = ClinicalPhoto.objects.filter(module='followup', object_id=rec.follow_up_status_id, soft_deleted=False) if rec else []
    return render(request, 'followup/followup_form.html', {
        'patient': patient,
        'rec': rec,
        'contact_types': FollowUpContactType.objects.filter(is_active=True),
        'proxy_statuses': ProxyStatus.objects.filter(is_active=True),
        'disease_statuses': DiseaseStatus.objects.filter(is_active=True),
        'response_statuses': ResponseStatus.objects.filter(is_active=True),
        'recurrence_sites': RecurrenceSite.objects.filter(is_active=True),
        'causes_of_death': CauseOfDeath.objects.filter(is_active=True),
        'selected_sites': list(rec.recurrence_sites.values_list('recurrence_site_id', flat=True)) if rec else [],
        'encounters': patient.encounters.filter(soft_deleted=False),
        'photos': photos,
    })
