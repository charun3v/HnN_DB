from datetime import date
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages

from patients.models import Patient
from core.models import PhaseTag
from core.audit import log_action
from clinical.models import Histology, Grade, Encounter
from investigations.models import (
    ImagingType, ImagingSite, PathSpecimen, PathBiopsySite, FNACSite,
    PathType, MolecularType, MolecularMarker,
    BloodInvestigation, PathologyInvestigation, ImagingInvestigation,
    MolecularInvestigation, MolecularResult, EchocardiogramInvestigation,
)


def _pf(v):
    try:
        return float(v) if v not in (None, '') else None
    except (ValueError, TypeError):
        return None


def _ptri(v):
    if v in ('True', 'true', '1'):
        return True
    if v in ('False', 'false', '0'):
        return False
    return None


@login_required
def investigations_hub_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    phase_filter = request.GET.get('phase', '').strip()

    blood_qs = patient.blood_tests.filter(soft_deleted=False).select_related('phase_tag')
    img_qs = patient.imaging_studies.filter(soft_deleted=False).select_related('imaging_type', 'phase_tag').prefetch_related('imaging_sites')
    path_qs = patient.pathology_reports.filter(soft_deleted=False).select_related('specimen', 'biopsy_site', 'fnac_site', 'phase_tag')
    mol_qs = patient.molecular_tests.filter(soft_deleted=False).select_related('molecular_type', 'phase_tag').prefetch_related('results__marker')
    echo_qs = patient.echo_studies.filter(soft_deleted=False).select_related('phase_tag')

    if phase_filter:
        blood_qs = blood_qs.filter(phase_tag__phase_code=phase_filter)
        img_qs = img_qs.filter(phase_tag__phase_code=phase_filter)
        path_qs = path_qs.filter(phase_tag__phase_code=phase_filter)
        mol_qs = mol_qs.filter(phase_tag__phase_code=phase_filter)
        echo_qs = echo_qs.filter(phase_tag__phase_code=phase_filter)

    return render(request, 'investigations/investigations_hub.html', {
        'patient': patient,
        'phase_tags': PhaseTag.objects.filter(is_active=True),
        'phase_filter': phase_filter,
        'blood_tests': blood_qs,
        'imaging_studies': img_qs,
        'pathology_reports': path_qs,
        'molecular_tests': mol_qs,
        'echo_studies': echo_qs,
    })


@login_required
def blood_form_view(request, mr_no, blood_id=None):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    obj = get_object_or_404(BloodInvestigation, blood_id=blood_id, patient=patient, soft_deleted=False) if blood_id else None
    default_phase = PhaseTag.objects.filter(phase_code=request.GET.get('phase', '')).first()
    if request.method == 'POST':
        rec = obj or BloodInvestigation(patient=patient, entered_by=request.user.username)
        rec.phase_tag_id = request.POST.get('phase_tag') or None
        rec.encounter_id = request.POST.get('encounter') or None
        rec.test_date = request.POST.get('test_date') or date.today()
        rec.lab_reference_no = request.POST.get('lab_reference_no', '').strip() or None
        for f in ['hb', 'tc', 'anc', 'alc', 'platelet', 'serum_urea', 'serum_creatinine',
                  'total_protein', 'serum_albumin', 'sgot', 'sgpt', 'alp',
                  'serum_sodium', 'serum_potassium', 'serum_calcium', 'tsh']:
            setattr(rec, f, _pf(request.POST.get(f)))
        rec.details = request.POST.get('details', '').strip() or None
        rec.impression = request.POST.get('impression', '').strip() or None
        rec.save()
        log_action(request.user, 'UPDATE' if obj else 'INSERT', 'tblBlood', rec.blood_id, f'Saved blood lab for {patient.mr_no}')
        messages.success(request, 'Blood investigation saved.')
        return redirect('investigations_hub', mr_no=mr_no)
    return render(request, 'investigations/blood_form.html', {
        'patient': patient, 'obj': obj, 'default_phase': default_phase,
        'phase_tags': PhaseTag.objects.filter(is_active=True),
        'encounters': patient.encounters.filter(soft_deleted=False),
    })


@login_required
def imaging_form_view(request, mr_no, imaging_id=None):
    """Simple Head & Neck imaging form (no elaborate MRI Pelvis fields)."""
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    obj = get_object_or_404(ImagingInvestigation, imaging_id=imaging_id, patient=patient, soft_deleted=False) if imaging_id else None
    default_phase = PhaseTag.objects.filter(phase_code=request.GET.get('phase', '')).first()
    if request.method == 'POST':
        rec = obj or ImagingInvestigation(patient=patient, entered_by=request.user.username)
        rec.phase_tag_id = request.POST.get('phase_tag') or None
        rec.encounter_id = request.POST.get('encounter') or None
        rec.imaging_date = request.POST.get('imaging_date') or date.today()
        rec.imaging_type_id = request.POST.get('imaging_type') or None
        rec.other_modality = request.POST.get('other_modality', '').strip() or None
        rec.lab_reference_no = request.POST.get('lab_reference_no', '').strip() or None
        rec.largest_lesion_mm = request.POST.get('largest_lesion_mm', '').strip() or None
        rec.nodal_summary = request.POST.get('nodal_summary', '').strip() or None
        rec.details = request.POST.get('details', '').strip() or None
        rec.impression = request.POST.get('impression', '').strip() or None
        rec.last_modified_by = request.user.username
        rec.save()
        site_ids = request.POST.getlist('imaging_sites')
        rec.imaging_sites.set(site_ids)
        log_action(request.user, 'UPDATE' if obj else 'INSERT', 'tblImaging', rec.imaging_id, f'Saved imaging for {patient.mr_no}')
        messages.success(request, 'Imaging investigation saved.')
        return redirect('investigations_hub', mr_no=mr_no)
    selected_sites = list(obj.imaging_sites.values_list('imaging_site_id', flat=True)) if obj else []
    return render(request, 'investigations/imaging_form.html', {
        'patient': patient, 'obj': obj, 'default_phase': default_phase,
        'phase_tags': PhaseTag.objects.filter(is_active=True),
        'encounters': patient.encounters.filter(soft_deleted=False),
        'imaging_types': ImagingType.objects.filter(is_active=True),
        'imaging_sites': ImagingSite.objects.filter(is_active=True),
        'selected_sites': selected_sites,
    })


@login_required
def pathology_form_view(request, mr_no, path_id=None):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    obj = get_object_or_404(PathologyInvestigation, path_id=path_id, patient=patient, soft_deleted=False) if path_id else None
    default_phase = PhaseTag.objects.filter(phase_code=request.GET.get('phase', '')).first()
    if request.method == 'POST':
        rec = obj or PathologyInvestigation(patient=patient, entered_by=request.user.username)
        rec.phase_tag_id = request.POST.get('phase_tag') or None
        rec.encounter_id = request.POST.get('encounter') or None
        rec.path_date = request.POST.get('path_date') or date.today()
        rec.lab_reference_no = request.POST.get('lab_reference_no', '').strip() or None
        rec.specimen_id = request.POST.get('specimen') or None
        rec.path_type_id = request.POST.get('path_type') or None
        rec.biopsy_site_id = request.POST.get('biopsy_site') or None
        rec.fnac_site_id = request.POST.get('fnac_site') or None
        rec.histology_id = request.POST.get('histology') or None
        rec.grade_id = request.POST.get('grade') or None
        rec.doi_mm = _pf(request.POST.get('doi_mm'))
        rec.pni = _ptri(request.POST.get('pni'))
        rec.lvi = _ptri(request.POST.get('lvi'))
        rec.ene = _ptri(request.POST.get('ene'))
        rec.details = request.POST.get('details', '').strip() or None
        rec.impression = request.POST.get('impression', '').strip() or None
        rec.last_modified_by = request.user.username
        rec.save()
        log_action(request.user, 'UPDATE' if obj else 'INSERT', 'tblPath', rec.path_id, f'Saved pathology for {patient.mr_no}')
        messages.success(request, 'Pathology investigation saved.')
        return redirect('investigations_hub', mr_no=mr_no)
    return render(request, 'investigations/pathology_form.html', {
        'patient': patient, 'obj': obj, 'default_phase': default_phase,
        'phase_tags': PhaseTag.objects.filter(is_active=True),
        'encounters': patient.encounters.filter(soft_deleted=False),
        'specimens': PathSpecimen.objects.filter(is_active=True),
        'path_types': PathType.objects.filter(is_active=True),
        'biopsy_sites': PathBiopsySite.objects.filter(is_active=True),
        'fnac_sites': FNACSite.objects.filter(is_active=True),
        'histologies': Histology.objects.filter(is_active=True),
        'grades': Grade.objects.filter(is_active=True),
    })


@login_required
def molecular_form_view(request, mr_no, molecular_id=None):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    obj = get_object_or_404(MolecularInvestigation, molecular_id=molecular_id, patient=patient, soft_deleted=False) if molecular_id else None
    default_phase = PhaseTag.objects.filter(phase_code=request.GET.get('phase', '')).first()
    if request.method == 'POST':
        rec = obj or MolecularInvestigation(patient=patient, entered_by=request.user.username)
        rec.phase_tag_id = request.POST.get('phase_tag') or None
        rec.encounter_id = request.POST.get('encounter') or None
        rec.test_date = request.POST.get('test_date') or date.today()
        rec.lab_reference_no = request.POST.get('lab_reference_no', '').strip() or None
        rec.molecular_type_id = request.POST.get('molecular_type') or None
        rec.specimen_id = request.POST.get('specimen') or None
        rec.specimen_source = request.POST.get('specimen_source', '').strip() or None
        rec.testing_lab = request.POST.get('testing_lab', '').strip() or None
        rec.details = request.POST.get('details', '').strip() or None
        rec.impression = request.POST.get('impression', '').strip() or None
        rec.save()
        # Marker results
        rec.results.all().delete()
        m_ids = request.POST.getlist('marker_id')
        m_vals = request.POST.getlist('result_value')
        m_nums = request.POST.getlist('result_numeric')
        m_notes = request.POST.getlist('result_notes')
        for idx, mid in enumerate(m_ids):
            if mid and ((idx < len(m_vals) and m_vals[idx].strip()) or (idx < len(m_nums) and m_nums[idx].strip())):
                MolecularResult.objects.create(
                    molecular=rec,
                    marker_id=mid,
                    result_value=m_vals[idx].strip() if idx < len(m_vals) else '',
                    result_numeric=_pf(m_nums[idx]) if idx < len(m_nums) else None,
                    notes=m_notes[idx].strip() if idx < len(m_notes) else '',
                )
        log_action(request.user, 'UPDATE' if obj else 'INSERT', 'tblMolecular', rec.molecular_id, f'Saved molecular test for {patient.mr_no}')
        messages.success(request, 'Molecular / Biomarker report saved.')
        return redirect('investigations_hub', mr_no=mr_no)
    results = list(obj.results.select_related('marker')) if obj else []
    return render(request, 'investigations/molecular_form.html', {
        'patient': patient, 'obj': obj, 'default_phase': default_phase, 'results': results,
        'phase_tags': PhaseTag.objects.filter(is_active=True),
        'encounters': patient.encounters.filter(soft_deleted=False),
        'molecular_types': MolecularType.objects.filter(is_active=True),
        'specimens': PathSpecimen.objects.filter(is_active=True),
        'markers': MolecularMarker.objects.filter(is_active=True),
    })


@login_required
def echo_form_view(request, mr_no, echo_id=None):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    obj = get_object_or_404(EchocardiogramInvestigation, echo_id=echo_id, patient=patient, soft_deleted=False) if echo_id else None
    default_phase = PhaseTag.objects.filter(phase_code=request.GET.get('phase', '')).first()
    if request.method == 'POST':
        rec = obj or EchocardiogramInvestigation(patient=patient, entered_by=request.user.username)
        rec.phase_tag_id = request.POST.get('phase_tag') or None
        rec.encounter_id = request.POST.get('encounter') or None
        rec.echo_date = request.POST.get('echo_date') or date.today()
        rec.lab_reference_no = request.POST.get('lab_reference_no', '').strip() or None
        rec.ejection_fraction = _pf(request.POST.get('ejection_fraction'))
        rec.findings = request.POST.get('findings', '').strip() or None
        rec.last_modified_by = request.user.username
        rec.save()
        log_action(request.user, 'UPDATE' if obj else 'INSERT', 'tblEchocardiogram', rec.echo_id, f'Saved 2D Echo for {patient.mr_no}')
        messages.success(request, 'Echocardiogram saved.')
        return redirect('investigations_hub', mr_no=mr_no)
    return render(request, 'investigations/echo_form.html', {
        'patient': patient, 'obj': obj, 'default_phase': default_phase,
        'phase_tags': PhaseTag.objects.filter(is_active=True),
        'encounters': patient.encounters.filter(soft_deleted=False),
    })
