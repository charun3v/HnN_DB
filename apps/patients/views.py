from datetime import date
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q

from patients.models import Patient
from core.models import State, District, Consultant
from core.permissions import can_delete_patient
from core.audit import log_action
from core.recent_patients import touch_recent_patient


@login_required
def patient_search_view(request):
    q = request.GET.get('q', '').strip()
    qs = Patient.objects.filter(soft_deleted=False).select_related('state', 'district', 'primary_consultant')
    if q:
        qs = qs.filter(Q(mr_no__icontains=q) | Q(pt_name__icontains=q) | Q(phone__icontains=q))
    return render(request, 'patients/patient_search.html', {'patients': qs[:200], 'query': q})


@login_required
def patient_register_view(request, mr_no=None):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False) if mr_no else None
    is_edit = patient is not None
    if request.method == 'POST':
        target_mr = patient.mr_no if is_edit else request.POST.get('mr_no', '').strip()
        pt_name = request.POST.get('pt_name', '').strip()
        phone = request.POST.get('phone', '').strip()
        if not target_mr or not pt_name or not phone:
            messages.error(request, 'MR No., Patient Name, and Primary Phone are required.')
        elif not is_edit and Patient.objects.filter(mr_no=target_mr).exists():
            messages.error(request, f'A patient with MR No. "{target_mr}" already exists.')
        else:
            obj = patient or Patient(mr_no=target_mr, entered_by=request.user.username)
            obj.pt_name = pt_name
            obj.sex = request.POST.get('sex', 'Male')
            dob = request.POST.get('date_of_birth') or None
            obj.date_of_birth = dob
            obj.dob_is_estimated = request.POST.get('dob_is_estimated') == 'on'
            obj.date_of_registration = request.POST.get('date_of_registration') or date.today()
            obj.phone = phone
            obj.phone_alternate = request.POST.get('phone_alternate', '').strip() or None
            obj.address = request.POST.get('address', '').strip() or None
            obj.state_id = request.POST.get('state') or None
            obj.district_id = request.POST.get('district') or None
            obj.pincode = request.POST.get('pincode', '').strip() or None
            obj.digipin = request.POST.get('digipin', '').strip() or None
            obj.country = request.POST.get('country', 'India').strip() or 'India'
            obj.primary_consultant_id = request.POST.get('primary_consultant') or None
            obj.notes = request.POST.get('notes', '').strip() or None
            obj.last_modified_by = request.user.username
            obj.save()
            obj.consultants.set(request.POST.getlist('consultants'))
            touch_recent_patient(request.user, obj)
            log_action(request.user, 'UPDATE' if is_edit else 'INSERT', 'tblPtDetails', obj.mr_no, f'Saved patient {obj.pt_name}')
            messages.success(request, f'Patient {obj.pt_name} [{obj.mr_no}] saved.')
            if request.POST.get('next_action') == 'clinical':
                return redirect('encounter_create', mr_no=obj.mr_no)
            return redirect('patient_dashboard', mr_no=obj.mr_no)

    states = State.objects.all()
    districts = District.objects.filter(state=patient.state) if (patient and patient.state) else District.objects.all()[:50]
    consultants = Consultant.objects.filter(is_active=True).select_related('department').order_by('department__name', 'consultant_name')
    selected_consultant_ids = list(patient.consultants.values_list('consultant_id', flat=True)) if patient else []
    return render(request, 'patients/patient_form.html', {
        'patient': patient,
        'is_edit': is_edit,
        'states': states,
        'districts': districts,
        'consultants': consultants,
        'selected_consultant_ids': selected_consultant_ids,
    })


@login_required
def patient_summary_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    touch_recent_patient(request.user, patient)
    return render(request, 'patients/patient_summary.html', {
        'patient': patient,
        'histories': patient.histories.filter(soft_deleted=False),
        'encounters': patient.encounters.filter(soft_deleted=False).prefetch_related('lesions', 'svg_findings__region'),
        'diagnoses': patient.diagnoses.filter(soft_deleted=False),
        'surgeries': patient.surgeries.filter(soft_deleted=False),
        'blood_tests': patient.blood_tests.filter(soft_deleted=False),
        'procedures': patient.procedures.filter(soft_deleted=False).select_related('procedure_type').prefetch_related('pathology_reports__histology'),
        'imaging_studies': patient.imaging_studies.filter(soft_deleted=False).prefetch_related('imaging_sites'),
        'pathology_reports': patient.pathology_reports.filter(soft_deleted=False).select_related('procedure_type', 'linked_procedure__procedure_type', 'linked_surgery'),
        'standalone_pathology': patient.pathology_reports.filter(soft_deleted=False, linked_procedure__isnull=True, linked_surgery__isnull=True),
        'other_treatments': patient.other_treatments.filter(soft_deleted=False).select_related('modality'),
        'molecular_tests': patient.molecular_tests.filter(soft_deleted=False).prefetch_related('results__marker'),
        'echo_studies': patient.echo_studies.filter(soft_deleted=False),
        'nast_courses': patient.nast_courses.filter(soft_deleted=False).prefetch_related('cycles__drugs'),
        'ebrt_courses': patient.ebrt_courses.filter(soft_deleted=False).prefetch_related('sites', 'interruptions'),
        'brachy_courses': patient.brachy_courses.filter(soft_deleted=False),
        'weekly_rt_reviews': patient.weekly_rt_reviews.filter(soft_deleted=False),
        'conc_courses': patient.concurrent_chemo_courses.filter(soft_deleted=False).prefetch_related('cycles__drugs'),
        'adj_courses': patient.adjuvant_sast_courses.filter(soft_deleted=False).prefetch_related('cycles__drugs'),
        'followups': patient.follow_up_records.filter(soft_deleted=False).prefetch_related('recurrence_sites'),
        'mdt_cases': patient.mdt_cases.filter(soft_deleted=False).select_related('purpose', 'phase_tag'),
        'documents': patient.documents.all(),
        'photos': patient.module_photos.filter(soft_deleted=False),
    })


@login_required
def patient_delete_view(request, mr_no):
    if not can_delete_patient(request.user):
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    if request.method == 'POST':
        patient.soft_deleted = True
        patient.last_modified_by = request.user.username
        patient.save(update_fields=['soft_deleted', 'last_modified_by'])
        log_action(request.user, 'DELETE', 'tblPtDetails', patient.mr_no, f'Soft-deleted patient {patient.pt_name}')
        messages.success(request, f'Patient {patient.mr_no} deleted.')
        return redirect('dashboard')
    return render(request, 'patients/patient_confirm_delete.html', {'patient': patient})
