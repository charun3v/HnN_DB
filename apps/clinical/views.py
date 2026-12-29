import json
from datetime import date
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.utils import timezone

from patients.models import Patient
from core.models import PhaseTag
from core.audit import log_action
from core.permissions import is_admin_or_subadmin
from documents.models import ClinicalPhoto
from documents.views import save_uploaded_photos
from clinical.models import (
    PrimarySite, Histology, Grade, StagingSystem, BasisOfDiagnosis,
    ECOGScore, EncounterType, SVGRegion,
    Encounter, ClinicalLesion, ClinicalSVGFinding, ClinicalHistory, Diagnosis, SurgeryRecord,
    RESPONSE_CHOICES,
)
from clinical.svg_service import SVG_SPECS, get_regions_metadata, carry_forward_encounter_data


def _parse_tri(val):
    if val == 'True' or val == 'true' or val == '1':
        return True
    if val == 'False' or val == 'false' or val == '0':
        return False
    return None


def _parse_float(val):
    try:
        return float(val) if val not in (None, '') else None
    except (ValueError, TypeError):
        return None


def _parse_int(val):
    try:
        return int(val) if val not in (None, '') else None
    except (ValueError, TypeError):
        return None


# --- Clinical History ---

@login_required
def history_detail_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    history = patient.histories.filter(soft_deleted=False).first()
    if request.method == 'POST':
        obj = history or ClinicalHistory(patient=patient, entered_by=request.user.username)
        obj.snapshot_date = request.POST.get('snapshot_date') or date.today()
        obj.hpi = request.POST.get('hpi', '').strip() or None
        obj.past_med_surg = request.POST.get('past_med_surg', '').strip() or None
        for bf in [
            'hypertension', 'diabetic', 'hypothyroidism', 'ihd_cardiac', 'ckd', 'seizures', 'comorbidity_others',
            'smoking', 'alcohol', 'tobacco_chewing', 'gutkha_areca', 'habits_others',
            'sym_ulcer_growth', 'sym_pain_otalgia', 'sym_dysphagia', 'sym_hoarseness',
            'sym_neck_swelling', 'sym_trismus', 'sym_bleeding', 'sym_breathing_difficulty', 'sym_nasal_obstruction',
            'prior_radiation', 'previous_surgery', 'prior_chemo',
        ]:
            setattr(obj, bf, _parse_tri(request.POST.get(bf)))
        obj.comorbidity_notes = request.POST.get('comorbidity_notes', '').strip() or None
        obj.smoking_pack_years = request.POST.get('smoking_pack_years', '').strip() or None
        obj.habits_notes = request.POST.get('habits_notes', '').strip() or None
        obj.symptom_duration = request.POST.get('symptom_duration', '').strip() or None
        obj.prior_radiation_details = request.POST.get('prior_radiation_details', '').strip() or None
        obj.previous_surgery_details = request.POST.get('previous_surgery_details', '').strip() or None
        obj.prior_chemo_details = request.POST.get('prior_chemo_details', '').strip() or None
        obj.last_modified_by = request.user.username
        obj.save()
        log_action(request.user, 'UPDATE' if history else 'INSERT', 'tblHistory', obj.history_id, f'Saved history for {patient.mr_no}')
        messages.success(request, 'Clinical history saved.')
        return redirect('history_detail', mr_no=mr_no)
    return render(request, 'clinical/history_form.html', {'patient': patient, 'history': history})


# --- Clinical Encounters (with Number of Lesions, Sizes in mm, Free-text Notes, 3 Clickable SVGs, Photos, Carry-Forward) ---

@login_required
def encounter_list_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    encounters = patient.encounters.filter(soft_deleted=False).select_related('encounter_type', 'phase_tag', 'ecog').prefetch_related('lesions', 'svg_findings')
    return render(request, 'clinical/encounter_list.html', {'patient': patient, 'encounters': encounters})


@login_required
def encounter_create_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    enc_type_param = request.GET.get('type', '').strip()
    phase_param = request.GET.get('phase', '').strip()

    enc_type = None
    phase_tag = None
    if enc_type_param:
        enc_type = EncounterType.objects.filter(encounter_type_name__iexact=enc_type_param).first()
    if phase_param:
        phase_tag = PhaseTag.objects.filter(phase_code__iexact=phase_param).first()
    if not enc_type:
        enc_type = EncounterType.objects.filter(encounter_type_name='Baseline').first()
    if not phase_tag and enc_type:
        if 'post-nast' in enc_type.encounter_type_name.lower():
            phase_tag = PhaseTag.objects.filter(phase_code='POST_NAST').first()
        elif 'pre-rt' in enc_type.encounter_type_name.lower():
            phase_tag = PhaseTag.objects.filter(phase_code='PRE_RT').first()
        elif 'post-op' in enc_type.encounter_type_name.lower():
            phase_tag = PhaseTag.objects.filter(phase_code='POST_OP').first()
        elif 'follow' in enc_type.encounter_type_name.lower():
            phase_tag = PhaseTag.objects.filter(phase_code='FOLLOWUP').first()
        else:
            phase_tag = PhaseTag.objects.filter(phase_code='BASELINE').first()

    # Create encounter immediately if POST, or show blank form that creates on save
    prev_enc = patient.encounters.filter(soft_deleted=False).order_by('encounter_date', 'clinical_id').first()
    baseline_enc = patient.encounters.filter(soft_deleted=False, encounter_type__encounter_type_name__iexact='Baseline').order_by('encounter_date', 'clinical_id').first() or prev_enc

    if request.GET.get('carry_from'):
        source = Encounter.objects.filter(pk=request.GET.get('carry_from'), patient=patient, soft_deleted=False).first()
    else:
        source = baseline_enc if (enc_type and enc_type.encounter_type_name.lower() != 'baseline') else None

    enc = Encounter.objects.create(
        patient=patient,
        encounter_type=enc_type,
        phase_tag=phase_tag,
        encounter_date=date.today(),
        number_of_lesions=1,
        entered_by=request.user.username,
    )
    if source and request.GET.get('carry', '1') == '1':
        lc, sc = carry_forward_encounter_data(enc, source, username=request.user.username)
        if lc or sc:
            messages.info(request, f'Carried forward {lc} lesion(s) and {sc} SVG region(s) from {source.encounter_type} ({source.encounter_date}).')
    else:
        ClinicalLesion.objects.create(encounter=enc, lesion_number=1, site='')

    log_action(request.user, 'INSERT', 'tblEncounter', enc.clinical_id, f'Created {enc_type} encounter for {patient.mr_no}')
    return redirect('encounter_edit', clinical_id=enc.clinical_id)


@login_required
def encounter_edit_view(request, clinical_id):
    enc = get_object_or_404(Encounter, clinical_id=clinical_id, soft_deleted=False)
    patient = enc.patient

    if request.method == 'POST':
        enc.encounter_date = request.POST.get('encounter_date') or enc.encounter_date
        enc.encounter_type_id = request.POST.get('encounter_type') or None
        enc.phase_tag_id = request.POST.get('phase_tag') or None
        enc.height = _parse_float(request.POST.get('height'))
        enc.weight = _parse_float(request.POST.get('weight'))
        enc.ecog_id = request.POST.get('ecog') or None
        enc.number_of_lesions = max(1, _parse_int(request.POST.get('number_of_lesions')) or 1)
        enc.presenting_complaints = request.POST.get('presenting_complaints', '').strip() or None
        enc.examination_findings = request.POST.get('examination_findings', '').strip() or None
        enc.prev_tx_history = request.POST.get('prev_tx_history', '').strip() or None
        enc.mouth_opening_mm = _parse_float(request.POST.get('mouth_opening_mm'))
        enc.trismus = _parse_tri(request.POST.get('trismus'))
        enc.oral_cavity_findings = request.POST.get('oral_cavity_findings', '').strip() or None
        enc.idl_findings = request.POST.get('idl_findings', '').strip() or None
        enc.neck_nodes_present = _parse_tri(request.POST.get('neck_nodes_present'))
        enc.neck_node_levels = request.POST.get('neck_node_levels', '').strip() or None
        enc.neck_node_largest_mm = _parse_float(request.POST.get('neck_node_largest_mm'))
        enc.neck_node_examination = request.POST.get('neck_node_examination', '').strip() or None
        enc.cranial_nerve_palsy = _parse_tri(request.POST.get('cranial_nerve_palsy'))
        enc.cranial_nerve_details = request.POST.get('cranial_nerve_details', '').strip() or None
        enc.airway_voice_status = request.POST.get('airway_voice_status', '').strip() or None
        enc.overall_response = request.POST.get('overall_response', '').strip()
        enc.response_notes = request.POST.get('response_notes', '').strip() or None
        enc.last_modified_by = request.user.username
        enc.save()

        # Save dynamic Lesion rows
        sites = request.POST.getlist('lesion_site')
        lats = request.POST.getlist('lesion_laterality')
        aps = request.POST.getlist('lesion_ap_mm')
        lls = request.POST.getlist('lesion_ll_mm')
        ths = request.POST.getlist('lesion_thickness_mm')
        notes_list = request.POST.getlist('lesion_notes')

        enc.lesions.update(soft_deleted=True)
        saved_lesions = 0
        for idx, site_val in enumerate(sites):
            ap_v = _parse_float(aps[idx]) if idx < len(aps) else None
            ll_v = _parse_float(lls[idx]) if idx < len(lls) else None
            th_v = _parse_float(ths[idx]) if idx < len(ths) else None
            lat_v = lats[idx].strip() if idx < len(lats) else ''
            note_v = notes_list[idx].strip() if idx < len(notes_list) else ''
            if site_val.strip() or ap_v is not None or ll_v is not None or th_v is not None or saved_lesions == 0:
                saved_lesions += 1
                ClinicalLesion.objects.create(
                    encounter=enc,
                    lesion_number=saved_lesions,
                    site=site_val.strip(),
                    laterality=lat_v,
                    size_ap_mm=ap_v,
                    size_ll_mm=ll_v,
                    size_thickness_mm=th_v,
                    lesion_notes=note_v or None,
                    soft_deleted=False,
                )
        enc.number_of_lesions = max(1, saved_lesions)
        enc.save(update_fields=['number_of_lesions'])

        # Save uploaded Clinical Findings photos
        save_uploaded_photos(request, patient, 'clinical', enc.clinical_id, default_category='clinical')

        log_action(request.user, 'UPDATE', 'tblEncounter', enc.clinical_id, f'Updated encounter & {saved_lesions} lesion(s) for {patient.mr_no}')
        messages.success(request, f'Clinical encounter saved ({saved_lesions} lesion(s)).')
        return redirect('encounter_edit', clinical_id=enc.clinical_id)

    lesions = list(enc.active_lesions)
    if not lesions:
        lesions = [ClinicalLesion(encounter=enc, lesion_number=1, site='')]

    marked_findings = list(enc.active_svg_findings)
    marked_codes = [f.region.region_code for f in marked_findings if f.region]
    photos = ClinicalPhoto.objects.filter(module='clinical', object_id=enc.clinical_id, soft_deleted=False)
    other_encounters = patient.encounters.filter(soft_deleted=False).exclude(pk=enc.pk)

    return render(request, 'clinical/encounter_form.html', {
        'patient': patient,
        'encounter': enc,
        'lesions': lesions,
        'encounter_types': EncounterType.objects.filter(is_active=True),
        'phase_tags': PhaseTag.objects.filter(is_active=True),
        'ecog_scores': ECOGScore.objects.filter(is_active=True),
        'primary_sites': PrimarySite.objects.filter(is_active=True),
        'response_choices': RESPONSE_CHOICES,
        'svg_specs': SVG_SPECS,
        'regions_meta_json': json.dumps(get_regions_metadata()),
        'marked_codes_json': json.dumps(marked_codes),
        'marked_findings': marked_findings,
        'photos': photos,
        'other_encounters': other_encounters,
        'is_post_nast': bool(enc.phase_tag and enc.phase_tag.phase_code == 'POST_NAST'),
    })


@login_required
def encounter_svg_toggle_api(request, clinical_id):
    """AJAX toggle for clicking any of the 96 regions across the 3 SVG diagrams."""
    enc = get_object_or_404(Encounter, clinical_id=clinical_id, soft_deleted=False)
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except Exception:
        payload = request.POST
    region_code = (payload.get('region_code') or '').strip()
    region = SVGRegion.objects.filter(region_code=region_code).first()
    if not region:
        return JsonResponse({'error': f'Unknown region_code: {region_code}'}, status=404)

    finding = ClinicalSVGFinding.objects.filter(encounter=enc, region=region).first()
    if finding and not finding.soft_deleted:
        finding.soft_deleted = True
        finding.last_modified_by = request.user.username
        finding.save(update_fields=['soft_deleted', 'last_modified_by'])
        marked = False
    elif finding and finding.soft_deleted:
        finding.soft_deleted = False
        finding.last_modified_by = request.user.username
        finding.save(update_fields=['soft_deleted', 'last_modified_by'])
        marked = True
    else:
        ClinicalSVGFinding.objects.create(
            encounter=enc,
            region=region,
            involvement_type=payload.get('involvement_type') or 'Involved',
            entered_by=request.user.username,
        )
        marked = True

    all_marked = list(
        enc.svg_findings.filter(soft_deleted=False).select_related('region')
        .values('region__region_code', 'region__display_label', 'region__side', 'region__diagram_key')
    )
    return JsonResponse({'ok': True, 'region_code': region_code, 'marked': marked, 'marked_regions': all_marked})


@login_required
def encounter_carry_forward_view(request, clinical_id):
    enc = get_object_or_404(Encounter, clinical_id=clinical_id, soft_deleted=False)
    source_id = request.POST.get('source_clinical_id') or request.GET.get('source_clinical_id')
    source = get_object_or_404(Encounter, clinical_id=source_id, patient=enc.patient, soft_deleted=False)
    lc, sc = carry_forward_encounter_data(enc, source, username=request.user.username)
    messages.success(request, f'Carried forward {lc} lesion(s) and {sc} SVG region(s) from {source.encounter_date}.')
    return redirect('encounter_edit', clinical_id=enc.clinical_id)


# --- Diagnosis & Staging ---

@login_required
def diagnosis_view(request, mr_no, diagnosis_id=None):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    diag = get_object_or_404(Diagnosis, diagnosis_id=diagnosis_id, patient=patient, soft_deleted=False) if diagnosis_id else None
    if request.method == 'POST':
        obj = diag or Diagnosis(patient=patient, entered_by=request.user.username)
        obj.date_of_diagnosis = request.POST.get('date_of_diagnosis') or date.today()
        obj.primary_site_id = request.POST.get('primary_site') or None
        obj.subsite_detail = request.POST.get('subsite_detail', '').strip() or None
        obj.diagnosis_description = request.POST.get('diagnosis_description', '').strip() or None
        obj.histology_id = request.POST.get('histology') or None
        obj.histology_other = request.POST.get('histology_other', '').strip() or None
        obj.grade_id = request.POST.get('grade') or None
        obj.basis_id = request.POST.get('basis') or None
        obj.staging_system_id = request.POST.get('staging_system') or None
        obj.stage_text = request.POST.get('stage_text', '').strip() or None
        obj.t_status = request.POST.get('t_status', '').strip() or None
        obj.n_status = request.POST.get('n_status', '').strip() or None
        obj.m_status = request.POST.get('m_status', '').strip() or None
        obj.laterality = request.POST.get('laterality', '').strip() or None
        obj.p16_status = request.POST.get('p16_status', '').strip()
        obj.hpv_status = request.POST.get('hpv_status', '').strip()
        obj.ene_clinical = request.POST.get('ene_clinical', '').strip()
        obj.pathology_text = request.POST.get('pathology_text', '').strip() or None
        obj.comments = request.POST.get('comments', '').strip() or None
        obj.is_current = request.POST.get('is_current') == 'on'
        obj.last_modified_by = request.user.username
        obj.save()
        if obj.is_current:
            patient.diagnoses.exclude(pk=obj.pk).update(is_current=False)
        log_action(request.user, 'UPDATE' if diag else 'INSERT', 'tblDiagnosis', obj.diagnosis_id, f'Saved diagnosis for {patient.mr_no}')
        messages.success(request, 'Diagnosis saved.')
        return redirect('diagnosis_list', mr_no=mr_no)

    return render(request, 'clinical/diagnosis_form.html', {
        'patient': patient,
        'diagnosis': diag,
        'diagnoses': patient.diagnoses.filter(soft_deleted=False),
        'primary_sites': PrimarySite.objects.filter(is_active=True),
        'histologies': Histology.objects.filter(is_active=True),
        'grades': Grade.objects.filter(is_active=True),
        'staging_systems': StagingSystem.objects.filter(is_active=True),
        'basis_list': BasisOfDiagnosis.objects.filter(is_active=True),
    })


# --- Surgery (Multiple Surgeries Allowed + Photos!) ---

@login_required
def surgery_list_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    surgeries = patient.surgeries.filter(soft_deleted=False)
    return render(request, 'clinical/surgery_list.html', {'patient': patient, 'surgeries': surgeries})


@login_required
def surgery_form_view(request, mr_no, surgery_id=None):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    sg = get_object_or_404(SurgeryRecord, surgery_id=surgery_id, patient=patient, soft_deleted=False) if surgery_id else None
    if request.method == 'POST':
        obj = sg or SurgeryRecord(patient=patient, entered_by=request.user.username)
        obj.phase_tag_id = request.POST.get('phase_tag') or None
        obj.surgery_date = request.POST.get('surgery_date') or None
        obj.procedure_name = request.POST.get('procedure_name', '').strip()
        obj.surgical_intent = request.POST.get('surgical_intent') or None
        obj.reconstruction = request.POST.get('reconstruction', '').strip() or None
        obj.neck_dissection_performed = _parse_tri(request.POST.get('neck_dissection_performed'))
        obj.neck_dissection_type = request.POST.get('neck_dissection_type', '').strip() or None
        obj.neck_levels_dissected = request.POST.get('neck_levels_dissected', '').strip() or None
        obj.doi_mm = _parse_float(request.POST.get('doi_mm'))
        obj.margin_status = request.POST.get('margin_status') or None
        obj.closest_margin_mm = _parse_float(request.POST.get('closest_margin_mm'))
        obj.pni = _parse_tri(request.POST.get('pni'))
        obj.lvi = _parse_tri(request.POST.get('lvi'))
        obj.ene = _parse_tri(request.POST.get('ene'))
        obj.bone_invasion = _parse_tri(request.POST.get('bone_invasion'))
        obj.wpoi = request.POST.get('wpoi', '').strip() or None
        obj.nodes_examined = _parse_int(request.POST.get('nodes_examined'))
        obj.nodes_positive = _parse_int(request.POST.get('nodes_positive'))
        obj.nodal_status = request.POST.get('nodal_status') or None
        obj.path_t = request.POST.get('path_t', '').strip() or None
        obj.path_n = request.POST.get('path_n', '').strip() or None
        obj.pathology_notes = request.POST.get('pathology_notes', '').strip() or None
        obj.operative_notes = request.POST.get('operative_notes', '').strip() or None
        obj.special_notes = request.POST.get('special_notes', '').strip() or None
        obj.post_op_complications = _parse_tri(request.POST.get('post_op_complications'))
        obj.complications = request.POST.get('complications', '').strip() or None if obj.post_op_complications else None
        obj.last_modified_by = request.user.username
        obj.save()
        save_uploaded_photos(request, patient, 'surgery', obj.surgery_id, default_category='intraop')
        log_action(request.user, 'UPDATE' if sg else 'INSERT', 'tblSurgeryRecord', obj.surgery_id, f'Saved surgery {obj.procedure_name}')
        messages.success(request, f'Surgery "{obj.procedure_name}" saved.')
        return redirect('surgery_edit', mr_no=patient.mr_no, surgery_id=obj.surgery_id)

    photos = ClinicalPhoto.objects.filter(module='surgery', object_id=sg.surgery_id, soft_deleted=False) if sg else []
    from treatment_planning.models import TreatmentFormFieldConfig
    fcfg = {fc.field_name: fc for fc in TreatmentFormFieldConfig.objects.filter(form_key='surgery')}
    return render(request, 'clinical/surgery_form.html', {
        'patient': patient,
        'surgery': sg,
        'phase_tags': PhaseTag.objects.filter(is_active=True),
        'intents': SurgeryRecord.SURGICAL_INTENT_CHOICES,
        'margins': SurgeryRecord.MARGIN_STATUS_CHOICES,
        'nodal_statuses': SurgeryRecord.NODAL_STATUS_CHOICES,
        'photos': photos,
        'tagged_pathology': sg.pathology_reports.filter(soft_deleted=False) if sg else [],
        'field_cfg': fcfg,
    })
