from datetime import date, timedelta
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from patients.models import Patient
from clinical.models import Diagnosis, Encounter, SurgeryRecord, PrimarySite
from core.models import Consultant, Department, PhaseTag, ComplianceReason, TreatmentStatusLookup
from core.permissions import (
    can_create_treatment_plans, can_approve_treatment_plans,
    can_revise_treatment_plans, can_export_research,
)
from core.audit import log_action
from radiotherapy.models import EBRTCourse, BrachyCourse
from systemic.models import NASTCourse, ConcurrentChemoCourse, AdjuvantSASTCourse
from mdt.models import MDTConsensus
from followup.models import FollowUpStatus

from treatment_planning.models import (
    DiseaseEpisodeType, TreatmentIntent, TreatmentDecisionSource,
    TreatmentComponentType, PlanRevisionReason,
    TreatmentProtocolTemplate, TreatmentProtocolTemplateStep,
    DiseaseEpisode, StagingAssessment, TreatmentPlan, TreatmentPlanVersion,
    TreatmentPhase, TreatmentComponent,
    TreatmentModalityLookup, OtherTreatmentRecord, TreatmentFormFieldConfig,
)
from core.permissions import is_admin_user
from documents.models import ClinicalPhoto
from documents.views import save_uploaded_photos
from treatment_planning.research_exports import export_deidentified_zip_response


def _component_url(comp, mr_no):
    """Deep-links every Treatment Journey card straight to the existing clinical form!"""
    if comp.nast_course_id:
        return f"/systemic/patient/{mr_no}/nast/{comp.nast_course_id}/edit/"
    if comp.surgery_id:
        return f"/clinical/patient/{mr_no}/surgeries/{comp.surgery_id}/edit/"
    if comp.ebrt_course_id:
        return f"/radiotherapy/patient/{mr_no}/ebrt/{comp.ebrt_course_id}/edit/"
    if comp.concurrent_course_id:
        return f"/systemic/patient/{mr_no}/concurrent/{comp.concurrent_course_id}/edit/"
    if comp.brachy_course_id:
        return f"/radiotherapy/patient/{mr_no}/brachy/{comp.brachy_course_id}/edit/"
    if comp.adjuvant_course_id:
        return f"/systemic/patient/{mr_no}/adjuvant/{comp.adjuvant_course_id}/edit/"
    if comp.encounter_id:
        return f"/clinical/encounter/{comp.encounter_id}/"
    if comp.mdt_case_id:
        return f"/mdt/case/{comp.mdt_case_id}/"
    if comp.followup_record_id:
        return f"/followup/patient/{mr_no}/{comp.followup_record_id}/edit/"

    grp = comp.component_type.modality_group
    if grp == 'nast':
        return f"/systemic/patient/{mr_no}/nast/new/"
    if grp == 'surgery':
        return f"/clinical/patient/{mr_no}/surgeries/new/"
    if grp == 'ebrt':
        return f"/radiotherapy/patient/{mr_no}/ebrt/new/"
    if grp == 'concurrent':
        return f"/systemic/patient/{mr_no}/concurrent/new/"
    if grp == 'brachy':
        return f"/radiotherapy/patient/{mr_no}/brachy/new/"
    if grp == 'adjuvant':
        return f"/systemic/patient/{mr_no}/adjuvant/new/"
    if grp == 'mdt':
        return f"/mdt/launch/{mr_no}/"
    if grp == 'checkpoint':
        return f"/journey/checkpoint/{comp.phase_id}/"
    if grp == 'observation':
        return f"/followup/patient/{mr_no}/new/"
    return f"/journey/patient/{mr_no}/"


@login_required
def treatment_journey_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    episodes = list(patient.disease_episodes.filter(soft_deleted=False).select_related('diagnosis__primary_site', 'episode_type'))
    ep_id = request.GET.get('episode')
    active_ep = None
    if ep_id:
        active_ep = next((e for e in episodes if str(e.episode_id) == str(ep_id)), None)
    if not active_ep and episodes:
        active_ep = episodes[0]

    plans = list(
        patient.treatment_plans.filter(soft_deleted=False, **({'disease_episode': active_ep} if active_ep else {}))
        .select_related('intent', 'decision_source', 'responsible_consultant', 'linked_mdt', 'diagnosis__primary_site')
        .order_by('-decision_date', '-plan_id')
    )
    active_plan = plans[0] if plans else None
    active_version = active_plan.active_version if active_plan else None
    original_version = active_plan.original_version if active_plan else None

    phases_data = []
    pending_checkpoints = []
    next_action = None
    if active_version:
        for ph in active_version.phases.filter(soft_deleted=False).prefetch_related('components__component_type', 'components__compliance_reason').order_by('phase_order', 'phase_id'):
            comps = []
            for comp in ph.components.filter(soft_deleted=False).order_by('component_order', 'component_id'):
                if comp.linked_record:
                    comp.sync_dates_from_linked()
                eff = comp.effective_status
                url = _component_url(comp, mr_no)
                comps.append({'obj': comp, 'status': eff, 'url': url})
                if not next_action and eff in ('PLANNED', 'SCHEDULED', 'NOT_STARTED', 'ONGOING'):
                    next_action = {'label': f"{comp.display_name} ({eff.replace('_', ' ').title()})", 'url': url}
            if ph.is_decision_checkpoint and not ph.checkpoint_resolved:
                pending_checkpoints.append(ph)
                if not next_action:
                    next_action = {'label': f"Resolve Checkpoint: {ph.phase_name}", 'url': f"/journey/checkpoint/{ph.phase_id}/"}
            phases_data.append({'phase': ph, 'status': ph.derived_status, 'components': comps})

    # Find unlinked historical records for retrospective association
    linked_surg = set(TreatmentComponent.objects.filter(surgery__isnull=False, soft_deleted=False).values_list('surgery_id', flat=True))
    linked_nast = set(TreatmentComponent.objects.filter(nast_course__isnull=False, soft_deleted=False).values_list('nast_course_id', flat=True))
    linked_ebrt = set(TreatmentComponent.objects.filter(ebrt_course__isnull=False, soft_deleted=False).values_list('ebrt_course_id', flat=True))
    linked_brachy = set(TreatmentComponent.objects.filter(brachy_course__isnull=False, soft_deleted=False).values_list('brachy_course_id', flat=True))

    unlinked = {
        'surgeries': list(patient.surgeries.filter(soft_deleted=False).exclude(surgery_id__in=linked_surg)),
        'nast': list(patient.nast_courses.filter(soft_deleted=False).exclude(nast_course_id__in=linked_nast)),
        'ebrt': list(patient.ebrt_courses.filter(soft_deleted=False).exclude(ebrt_course_id__in=linked_ebrt)),
        'brachy': list(patient.brachy_courses.filter(soft_deleted=False).exclude(brachy_course_id__in=linked_brachy)),
    }
    has_unlinked = any(unlinked.values())

    stagings = list(patient.staging_assessments.filter(soft_deleted=False).select_related('phase_tag', 'diagnosis').order_by('assessment_date'))
    mdts = list(patient.mdt_cases.filter(soft_deleted=False).select_related('purpose', 'priority').order_by('-date_mdt_planned')[:5])

    # Build chronological auto-ordered list (Oldest -> Newest) of ALL actual treatments!
    chrono = []
    for n in patient.nast_courses.filter(soft_deleted=False).select_related('regimen', 'response_status'):
        chrono.append({
            'date': n.start_date or date.max, 'date_label': str(n.start_date or 'Undated'),
            'modality': 'Systemic Therapy (NAST)', 'title': str(n.regimen or n.regimen_other or 'NAST'),
            'details': f"Cycles: {n.cycles_delivered or 0}/{n.cycles_planned or '—'} | {n.response_status or ''}".strip(' |'),
            'status': n.status, 'special_notes': '',
            'url': f"/systemic/patient/{mr_no}/nast/{n.nast_course_id}/edit/",
        })
    for s in patient.surgeries.filter(soft_deleted=False):
        chrono.append({
            'date': s.surgery_date or date.max, 'date_label': str(s.surgery_date or 'Undated'),
            'modality': 'Surgery', 'title': s.procedure_name,
            'details': f"Complications: {'Yes' if s.post_op_complications else ('No' if s.post_op_complications is False else '—')}",
            'status': 'COMPLETED' if s.surgery_date else 'SCHEDULED', 'special_notes': s.special_notes or '',
            'url': f"/clinical/patient/{mr_no}/surgeries/{s.surgery_id}/edit/",
            'pdf_url': f"/clinical/patient/{mr_no}/surgeries/{s.surgery_id}/pdf/",
        })
    for r in patient.ebrt_courses.filter(soft_deleted=False).select_related('technique', 'intent'):
        chrono.append({
            'date': r.start_date or date.max, 'date_label': str(r.start_date or 'Undated'),
            'modality': 'Radiotherapy (EBRT)', 'title': f"{r.technique or 'EBRT'} ({r.delivered_dose_gy or r.planned_dose_gy or '—'} Gy)",
            'details': f"{r.fractions_delivered or r.fractions_planned or '—'} fx | Concurrent: {'Yes' if r.concurrent_chemo_given else 'No'}",
            'status': r.status, 'special_notes': '',
            'url': f"/radiotherapy/patient/{mr_no}/ebrt/{r.ebrt_course_id}/edit/",
        })
    for c in patient.concurrent_chemo_courses.filter(soft_deleted=False).select_related('regimen'):
        chrono.append({
            'date': c.start_date or date.max, 'date_label': str(c.start_date or 'Undated'),
            'modality': 'Concurrent Chemo', 'title': str(c.regimen or c.regimen_other or 'Concurrent SAST'),
            'details': f"Cycles: {c.cycles_delivered or 0}/{c.cycles_planned or '—'}",
            'status': c.status, 'special_notes': '',
            'url': f"/systemic/patient/{mr_no}/concurrent/{c.conc_course_id}/edit/",
        })
    for b in patient.brachy_courses.filter(soft_deleted=False):
        chrono.append({
            'date': b.start_date or date.max, 'date_label': str(b.start_date or 'Undated'),
            'modality': 'Radiotherapy (Brachy)', 'title': f"{b.number_of_planes} plane(s), {b.dose_prescribed_gy or '—'} Gy",
            'details': b.get_timing_relative_to_ebrt_display(),
            'status': b.status, 'special_notes': '',
            'url': f"/radiotherapy/patient/{mr_no}/brachy/{b.brachy_course_id}/edit/",
        })
    for a in patient.adjuvant_sast_courses.filter(soft_deleted=False).select_related('regimen'):
        chrono.append({
            'date': a.start_date or date.max, 'date_label': str(a.start_date or 'Undated'),
            'modality': 'Systemic Therapy (Adj SAST)', 'title': str(a.regimen or a.regimen_other or 'Adjuvant SAST'),
            'details': f"Cycles: {a.cycles_delivered or 0}/{a.cycles_planned or '—'}",
            'status': a.status, 'special_notes': '',
            'url': f"/systemic/patient/{mr_no}/adjuvant/{a.adj_course_id}/edit/",
        })
    for ot in patient.other_treatments.filter(soft_deleted=False).select_related('modality'):
        chrono.append({
            'date': ot.treatment_date or date.max, 'date_label': str(ot.treatment_date or 'Undated'),
            'modality': ot.modality.name if ot.modality else 'Other', 'title': ot.title,
            'details': ot.dose_details or '', 'status': ot.status, 'special_notes': ot.special_notes or '',
            'url': f"/journey/patient/{mr_no}/other-tx/{ot.other_tx_id}/edit/",
        })
    chrono.sort(key=lambda x: x['date'])

    return render(request, 'treatment_planning/treatment_journey.html', {
        'patient': patient,
        'episodes': episodes,
        'active_ep': active_ep,
        'plans': plans,
        'active_plan': active_plan,
        'active_version': active_version,
        'original_version': original_version,
        'phases_data': phases_data,
        'chrono_treatments': chrono,
        'modalities': TreatmentModalityLookup.objects.filter(is_active=True),
        'pending_checkpoints': pending_checkpoints,
        'next_action': next_action,
        'stagings': stagings,
        'mdts': mdts,
        'unlinked': unlinked,
        'has_unlinked': has_unlinked,
        'can_create_plan': can_create_treatment_plans(request.user),
        'can_approve_plan': can_approve_treatment_plans(request.user),
        'can_revise_plan': can_revise_treatment_plans(request.user),
        'component_types': TreatmentComponentType.objects.filter(is_active=True),
        'compliance_reasons': ComplianceReason.objects.filter(is_active=True),
    })


@login_required
def episode_create_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    if request.method == 'POST':
        diag_id = request.POST.get('diagnosis') or (patient.current_diagnosis.diagnosis_id if patient.current_diagnosis else None)
        if not diag_id:
            messages.error(request, 'Please add a Diagnosis before creating a Disease Episode.')
            return redirect('diagnosis_list', mr_no=mr_no)
        ep_num = patient.disease_episodes.count() + 1
        ep = DiseaseEpisode.objects.create(
            patient=patient, diagnosis_id=diag_id,
            episode_type_id=request.POST.get('episode_type') or None,
            episode_number=ep_num,
            label=request.POST.get('label', '').strip() or None,
            onset_date=request.POST.get('onset_date') or date.today(),
            notes=request.POST.get('notes', '').strip() or None,
            entered_by=request.user.username,
        )
        log_action(request.user, 'INSERT', 'tblDiseaseEpisode', ep.episode_id, f'Created episode {ep.display_title} for {mr_no}')
        messages.success(request, f'Created {ep.display_title}.')
        return redirect(f"/journey/patient/{mr_no}/?episode={ep.episode_id}")
    return render(request, 'treatment_planning/episode_form.html', {
        'patient': patient,
        'diagnoses': patient.diagnoses.filter(soft_deleted=False),
        'episode_types': DiseaseEpisodeType.objects.filter(is_active=True),
        'today': date.today(),
    })


@login_required
def staging_create_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    if request.method == 'POST':
        diag_id = request.POST.get('diagnosis') or (patient.current_diagnosis.diagnosis_id if patient.current_diagnosis else None)
        sa = StagingAssessment.objects.create(
            patient=patient, diagnosis_id=diag_id,
            disease_episode_id=request.POST.get('disease_episode') or None,
            phase_tag_id=request.POST.get('phase_tag') or None,
            assessment_date=request.POST.get('assessment_date') or date.today(),
            staging_prefix=request.POST.get('staging_prefix', 'c'),
            t_status=request.POST.get('t_status', '').strip() or None,
            n_status=request.POST.get('n_status', '').strip() or None,
            m_status=request.POST.get('m_status', '').strip() or None,
            stage_text=request.POST.get('stage_text', '').strip() or None,
            p16_status=request.POST.get('p16_status', '').strip() or None,
            ene_status=request.POST.get('ene_status', '').strip() or None,
            notes=request.POST.get('notes', '').strip() or None,
            entered_by=request.user.username,
        )
        log_action(request.user, 'INSERT', 'tblStagingAssessment', sa.assessment_id, f'Added staging snapshot {sa.tnm_display}')
        messages.success(request, 'Staging assessment recorded (original baseline staging preserved).')
        return redirect('treatment_journey', mr_no=mr_no)
    return render(request, 'treatment_planning/staging_form.html', {
        'patient': patient,
        'diagnoses': patient.diagnoses.filter(soft_deleted=False),
        'episodes': patient.disease_episodes.filter(soft_deleted=False),
        'phase_tags': PhaseTag.objects.filter(is_active=True),
        'today': date.today(),
    })


@login_required
def plan_create_view(request, mr_no):
    if not can_create_treatment_plans(request.user):
        messages.error(request, 'You do not have permission to create treatment plans.')
        return redirect('treatment_journey', mr_no=mr_no)
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    diag = patient.current_diagnosis
    if not diag:
        messages.warning(request, 'Please add a Diagnosis first before creating a Treatment Plan.')
        return redirect('diagnosis_list', mr_no=mr_no)

    if not patient.disease_episodes.filter(soft_deleted=False).exists():
        ep_prim = DiseaseEpisodeType.objects.filter(code='PRIMARY').first()
        DiseaseEpisode.objects.create(
            patient=patient, diagnosis=diag, episode_type=ep_prim, episode_number=1,
            label='Primary Disease Presentation', onset_date=diag.date_of_diagnosis or date.today(),
            entered_by=request.user.username,
        )

    if request.method == 'POST':
        with transaction.atomic():
            tmpl = TreatmentProtocolTemplate.objects.filter(pk=request.POST.get('template') or None).first()
            status = 'DRAFT'
            if request.POST.get('action') == 'activate':
                if can_approve_treatment_plans(request.user):
                    status = 'ACTIVE'
                else:
                    messages.warning(request, 'Saved as Draft — approval/activation requires Consultant/Admin permission.')
            plan = TreatmentPlan.objects.create(
                patient=patient,
                diagnosis_id=request.POST.get('diagnosis') or diag.diagnosis_id,
                disease_episode_id=request.POST.get('disease_episode') or patient.active_episode.episode_id,
                plan_title=request.POST.get('plan_title', '').strip() or (tmpl.name if tmpl else 'Custom Pathway'),
                intent_id=request.POST.get('intent') or (tmpl.default_intent_id if tmpl else None),
                decision_date=request.POST.get('decision_date') or date.today(),
                decision_source_id=request.POST.get('decision_source') or None,
                linked_mdt_id=request.POST.get('linked_mdt') or None,
                source_template=tmpl,
                responsible_consultant_id=request.POST.get('responsible_consultant') or patient.primary_consultant_id,
                responsible_department_id=request.POST.get('responsible_department') or None,
                status=status,
                comments=request.POST.get('comments', '').strip() or None,
                created_by=request.user.username,
                last_modified_by=request.user.username,
                approved_by=request.user.username if status == 'ACTIVE' else None,
                approved_on=timezone.now() if status == 'ACTIVE' else None,
            )
            ver = TreatmentPlanVersion.objects.create(
                plan=plan, version_number=1, is_original=True, is_active=True,
                effective_date=plan.decision_date, linked_mdt=plan.linked_mdt,
                created_by=request.user.username,
                approved_by=request.user.username if status == 'ACTIVE' else None,
                approved_on=timezone.now() if status == 'ACTIVE' else None,
            )
            # Generate phases & components from selected template
            if tmpl and tmpl.steps.exists():
                grouped = {}
                for step in tmpl.steps.select_related('component_type').order_by('phase_order', 'component_order'):
                    grouped.setdefault(step.phase_order, []).append(step)
                for p_ord in sorted(grouped):
                    slist = grouped[p_ord]
                    ph = TreatmentPhase.objects.create(
                        version=ver, phase_order=p_ord, phase_name=slist[0].phase_name,
                        is_conditional=any(s.is_conditional for s in slist),
                        is_decision_checkpoint=any(s.is_decision_checkpoint for s in slist),
                    )
                    for c_ord, s in enumerate(slist, 1):
                        TreatmentComponent.objects.create(
                            phase=ph, component_order=c_ord, component_type=s.component_type,
                            title=s.title or s.component_type.name, intent=plan.intent,
                            is_optional=s.is_optional, status_code='PLANNED',
                        )
            ver.refresh_snapshot()
            log_action(request.user, 'INSERT', 'tblTreatmentPlan', plan.plan_id, f'Created plan ({status}) from template {tmpl}')
            messages.success(request, f'Treatment Plan #{plan.plan_id} created ({plan.get_status_display()}).')
            return redirect('treatment_journey', mr_no=mr_no)

    prefill_mdt_id = request.GET.get('mdt')
    prefill_mdt = MDTConsensus.objects.filter(pk=prefill_mdt_id, patient=patient).first() if prefill_mdt_id else None
    return render(request, 'treatment_planning/plan_create.html', {
        'patient': patient,
        'diagnoses': patient.diagnoses.filter(soft_deleted=False),
        'episodes': patient.disease_episodes.filter(soft_deleted=False),
        'intents': TreatmentIntent.objects.filter(is_active=True),
        'decision_sources': TreatmentDecisionSource.objects.filter(is_active=True),
        'templates': TreatmentProtocolTemplate.objects.filter(is_active=True).prefetch_related('steps__component_type'),
        'consultants': Consultant.objects.filter(is_active=True).select_related('department'),
        'departments': Department.objects.filter(is_active=True),
        'mdts': patient.mdt_cases.filter(soft_deleted=False),
        'prefill_mdt': prefill_mdt,
        'today': date.today(),
        'can_approve': can_approve_treatment_plans(request.user),
    })


@login_required
def plan_approve_view(request, plan_id):
    plan = get_object_or_404(TreatmentPlan, plan_id=plan_id, soft_deleted=False)
    if not can_approve_treatment_plans(request.user):
        messages.error(request, 'Only Consultants, SubAdmin, or Admin can approve/activate treatment plans.')
        return redirect('treatment_journey', mr_no=plan.patient_id)
    if request.method == 'POST':
        plan.status = 'ACTIVE'
        plan.approved_by = request.user.username
        plan.approved_on = timezone.now()
        plan.last_modified_by = request.user.username
        plan.save()
        av = plan.active_version
        if av:
            av.approved_by = request.user.username
            av.approved_on = timezone.now()
            av.save(update_fields=['approved_by', 'approved_on'])
        log_action(request.user, 'APPROVE', 'tblTreatmentPlan', plan.plan_id, 'Approved and activated treatment plan')
        messages.success(request, f'Treatment Plan #{plan.plan_id} is now ACTIVE.')
    return redirect('treatment_journey', mr_no=plan.patient_id)


@login_required
def plan_revise_view(request, plan_id):
    """Creates a NEW TreatmentPlanVersion preserving Original Plan & completed linked treatment records!"""
    plan = get_object_or_404(TreatmentPlan, plan_id=plan_id, soft_deleted=False)
    if not can_revise_treatment_plans(request.user):
        messages.error(request, 'Permission denied to revise treatment plan.')
        return redirect('treatment_journey', mr_no=plan.patient_id)
    prev_ver = plan.active_version

    if request.method == 'POST':
        reason_id = request.POST.get('revision_reason') or None
        if not reason_id:
            messages.error(request, 'Please select a Revision Reason.')
            return redirect('plan_revise', plan_id=plan.plan_id)

        with transaction.atomic():
            if prev_ver:
                prev_ver.is_active = False
                prev_ver.save(update_fields=['is_active'])
            next_num = (prev_ver.version_number + 1) if prev_ver else 1
            new_ver = TreatmentPlanVersion.objects.create(
                plan=plan, version_number=next_num, is_original=False, is_active=True,
                effective_date=request.POST.get('effective_date') or date.today(),
                previous_version=prev_ver,
                revision_reason_id=reason_id,
                revision_notes=request.POST.get('revision_notes', '').strip() or None,
                linked_encounter_id=request.POST.get('linked_encounter') or None,
                linked_mdt_id=request.POST.get('linked_mdt') or None,
                created_by=request.user.username,
                approved_by=request.user.username,
                approved_on=timezone.now(),
            )
            # Carry forward all existing phases & linked components cleanly (no deleted/duplicated clinical records!)
            if prev_ver:
                for ph in prev_ver.phases.filter(soft_deleted=False).order_by('phase_order', 'phase_id'):
                    nph = TreatmentPhase.objects.create(
                        version=new_ver, phase_order=ph.phase_order, phase_name=ph.phase_name,
                        is_conditional=ph.is_conditional, is_decision_checkpoint=ph.is_decision_checkpoint,
                        checkpoint_resolved=ph.checkpoint_resolved, checkpoint_date=ph.checkpoint_date,
                        checkpoint_response=ph.checkpoint_response, checkpoint_outcome=ph.checkpoint_outcome,
                        notes=ph.notes,
                    )
                    for comp in ph.components.filter(soft_deleted=False).order_by('component_order', 'component_id'):
                        TreatmentComponent.objects.create(
                            phase=nph, component_order=comp.component_order, component_type=comp.component_type,
                            title=comp.title, intent=comp.intent, is_optional=comp.is_optional,
                            status_code=comp.effective_status, compliance_reason=comp.compliance_reason,
                            compliance_notes=comp.compliance_notes,
                            planned_start_date=comp.planned_start_date, actual_start_date=comp.actual_start_date,
                            completion_date=comp.completion_date, outcome_summary=comp.outcome_summary,
                            surgery=comp.surgery, nast_course=comp.nast_course, ebrt_course=comp.ebrt_course,
                            concurrent_course=comp.concurrent_course, brachy_course=comp.brachy_course,
                            adjuvant_course=comp.adjuvant_course, encounter=comp.encounter,
                            mdt_case=comp.mdt_case, followup_record=comp.followup_record,
                        )
            # Optional newly added phase
            add_comp_type = request.POST.get('add_component_type')
            if add_comp_type:
                add_ph_name = request.POST.get('add_phase_name', '').strip() or 'Added Phase'
                last_ord = (new_ver.phases.order_by('-phase_order').first().phase_order + 1) if new_ver.phases.exists() else 1
                ct = TreatmentComponentType.objects.get(pk=add_comp_type)
                nph = TreatmentPhase.objects.create(
                    version=new_ver, phase_order=last_ord, phase_name=add_ph_name,
                    is_decision_checkpoint=ct.is_checkpoint,
                )
                TreatmentComponent.objects.create(
                    phase=nph, component_order=1, component_type=ct,
                    title=request.POST.get('add_component_title', '').strip() or ct.name,
                    intent=plan.intent, status_code='PLANNED',
                )
            new_ver.refresh_snapshot()
            plan.last_modified_by = request.user.username
            plan.save(update_fields=['last_modified_by'])
            log_action(request.user, 'PLAN_REVISE', 'tblTreatmentPlanVersion', f"{plan.plan_id}-v{next_num}", f"Revised plan to v{next_num}")
        messages.success(request, f'Created Plan Version v{next_num} (Original Plan preserved).')
        return redirect('treatment_journey', mr_no=plan.patient_id)

    return render(request, 'treatment_planning/plan_revise.html', {
        'patient': plan.patient,
        'plan': plan,
        'prev_ver': prev_ver,
        'revision_reasons': PlanRevisionReason.objects.filter(is_active=True),
        'component_types': TreatmentComponentType.objects.filter(is_active=True),
        'encounters': plan.patient.encounters.filter(soft_deleted=False),
        'mdts': plan.patient.mdt_cases.filter(soft_deleted=False),
        'today': date.today(),
    })


@login_required
def phase_add_view(request, version_id):
    ver = get_object_or_404(TreatmentPlanVersion, version_id=version_id)
    if request.method == 'POST':
        ct = get_object_or_404(TreatmentComponentType, pk=request.POST.get('component_type'))
        last_ord = (ver.phases.order_by('-phase_order').first().phase_order + 1) if ver.phases.exists() else 1
        ph = TreatmentPhase.objects.create(
            version=ver,
            phase_order=int(request.POST.get('phase_order') or last_ord),
            phase_name=request.POST.get('phase_name', '').strip() or ct.name,
            is_conditional=request.POST.get('is_conditional') == 'on',
            is_decision_checkpoint=request.POST.get('is_decision_checkpoint') == 'on' or ct.is_checkpoint,
        )
        TreatmentComponent.objects.create(
            phase=ph, component_order=1, component_type=ct,
            title=request.POST.get('title', '').strip() or ct.name,
            intent=ver.plan.intent, is_optional=request.POST.get('is_optional') == 'on',
            planned_start_date=request.POST.get('planned_start_date') or None,
        )
        ver.refresh_snapshot()
        messages.success(request, f'Added phase "{ph.phase_name}".')
    return redirect('treatment_journey', mr_no=ver.plan.patient_id)


@login_required
def component_add_to_phase_view(request, phase_id):
    """Adds a concurrent/combined component inside an existing phase (e.g. Concurrent Chemo alongside EBRT)."""
    ph = get_object_or_404(TreatmentPhase, phase_id=phase_id)
    if request.method == 'POST':
        ct = get_object_or_404(TreatmentComponentType, pk=request.POST.get('component_type'))
        next_ord = ph.components.count() + 1
        TreatmentComponent.objects.create(
            phase=ph, component_order=next_ord, component_type=ct,
            title=request.POST.get('title', '').strip() or ct.name,
            intent=ph.version.plan.intent, status_code='PLANNED',
        )
        ph.version.refresh_snapshot()
        messages.success(request, f'Added concurrent component "{ct.name}" to "{ph.phase_name}".')
    return redirect('treatment_journey', mr_no=ph.version.plan.patient_id)


@login_required
def component_status_update_view(request, component_id):
    """Updates component status with standardized ComplianceReason (clinician-directed vs patient non-compliance)."""
    comp = get_object_or_404(TreatmentComponent, component_id=component_id, soft_deleted=False)
    if request.method == 'POST':
        new_status = request.POST.get('status_code', 'PLANNED')
        reason_id = request.POST.get('compliance_reason') or None
        if new_status in ('NOT_STARTED', 'ON_HOLD', 'DISCONTINUED', 'CANCELLED') and not reason_id:
            messages.error(request, 'A structured Compliance/Modification Reason is required for this status.')
            return redirect('treatment_journey', mr_no=comp.phase.version.plan.patient_id)
        comp.status_code = new_status
        comp.compliance_reason_id = reason_id
        comp.compliance_notes = request.POST.get('compliance_notes', '').strip() or None
        comp.save()
        log_action(request.user, 'UPDATE', 'tblTreatmentComponent', comp.component_id, f'Status -> {new_status} (reason={reason_id})')
        messages.success(request, f'Updated "{comp.display_name}" status to {new_status}.')
    return redirect('treatment_journey', mr_no=comp.phase.version.plan.patient_id)


@login_required
def checkpoint_resolve_view(request, phase_id):
    """Resolves a conditional decision checkpoint (e.g. Post-NAST / Post-Op Pathology Review)."""
    ph = get_object_or_404(TreatmentPhase, phase_id=phase_id, soft_deleted=False)
    plan = ph.version.plan
    patient = plan.patient
    if request.method == 'POST':
        ph.checkpoint_resolved = True
        ph.checkpoint_date = request.POST.get('checkpoint_date') or date.today()
        ph.checkpoint_response = request.POST.get('checkpoint_response', '').strip() or None
        ph.checkpoint_outcome = request.POST.get('checkpoint_outcome', '').strip() or None
        ph.linked_encounter_id = request.POST.get('linked_encounter') or None
        ph.linked_mdt_id = request.POST.get('linked_mdt') or None
        ph.save()
        # Optionally append chosen subsequent treatment phase directly!
        next_ct_id = request.POST.get('next_component_type')
        if next_ct_id:
            ct = TreatmentComponentType.objects.get(pk=next_ct_id)
            next_ord = ph.phase_order + 1
            nph = TreatmentPhase.objects.create(version=ph.version, phase_order=next_ord, phase_name=ct.name)
            TreatmentComponent.objects.create(phase=nph, component_order=1, component_type=ct, title=ct.name, intent=plan.intent)
            ph.version.refresh_snapshot()
        log_action(request.user, 'CHECKPOINT', 'tblTreatmentPhase', ph.phase_id, f'Resolved checkpoint {ph.phase_name}')
        messages.success(request, f'Checkpoint "{ph.phase_name}" resolved.')
        return redirect('treatment_journey', mr_no=patient.mr_no)
    return render(request, 'treatment_planning/checkpoint_form.html', {
        'patient': patient,
        'phase': ph,
        'encounters': patient.encounters.filter(soft_deleted=False),
        'mdts': patient.mdt_cases.filter(soft_deleted=False),
        'component_types': TreatmentComponentType.objects.filter(is_active=True),
        'today': date.today(),
    })


@login_required
def retrospective_link_view(request, mr_no):
    """Links an existing unlinked historical treatment record directly into the active plan."""
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    if request.method == 'POST':
        kind = request.POST.get('kind')
        rec_id = request.POST.get('rec_id')
        plan = patient.treatment_plans.filter(soft_deleted=False).first()
        if not plan or not plan.active_version:
            messages.error(request, 'Create a Treatment Plan first before linking records.')
            return redirect('treatment_journey', mr_no=mr_no)
        ver = plan.active_version
        next_ord = (ver.phases.order_by('-phase_order').first().phase_order + 1) if ver.phases.exists() else 1
        code_map = {'surgery': 'SURGERY', 'nast': 'NAST', 'ebrt': 'EBRT', 'brachy': 'BRACHY'}
        fk_map = {'surgery': 'surgery_id', 'nast': 'nast_course_id', 'ebrt': 'ebrt_course_id', 'brachy': 'brachy_course_id'}
        if kind in code_map:
            ct = TreatmentComponentType.objects.get(code=code_map[kind])
            ph = TreatmentPhase.objects.create(version=ver, phase_order=next_ord, phase_name=ct.name)
            comp = TreatmentComponent.objects.create(phase=ph, component_order=1, component_type=ct, title=ct.name, **{fk_map[kind]: rec_id})
            comp.sync_dates_from_linked()
            comp.save()
            ver.refresh_snapshot()
            messages.success(request, f'Linked historical {ct.name} into Treatment Journey.')
    return redirect('treatment_journey', mr_no=mr_no)


@login_required
def worklists_hub_view(request):
    """All 15 operational departmental worklists derived automatically from structured records."""
    key = request.GET.get('list', 'awaiting_plan')
    site_filter = request.GET.get('site', '').strip()
    today = timezone.localdate()

    pts_base = Patient.objects.filter(soft_deleted=False).select_related('primary_consultant')
    if site_filter:
        pts_base = pts_base.filter(diagnoses__primary_site_id=site_filter, diagnoses__is_current=True).distinct()

    def _pt_rows(qs):
        return [{'mr_no': p.mr_no, 'pt_name': p.pt_name, 'diag': p.diagnosis_display, 'consultant': p.all_consultants_display, 'info': ''} for p in qs[:100]]

    lists_meta = [
        ('awaiting_plan', 'Awaiting Treatment Planning'),
        ('awaiting_init', 'Awaiting Treatment Initiation'),
        ('awaiting_nast', 'Awaiting NACT'),
        ('receiving_nast', 'Receiving NACT'),
        ('awaiting_post_nast', 'Awaiting Post-NACT Reassessment'),
        ('awaiting_surgery', 'Awaiting Surgery'),
        ('awaiting_postop_path', 'Awaiting Post-Op Pathology Review'),
        ('awaiting_adj_rt', 'Awaiting Adjuvant RT'),
        ('receiving_rt', 'Receiving RT / CRT'),
        ('interrupted', 'Interrupted Treatment'),
        ('not_started', 'Did Not Start Planned Treatment'),
        ('discontinued', 'Discontinued Treatment'),
        ('awaiting_mdt', 'Awaiting MDT'),
        ('overdue_reassess', 'Overdue for Reassessment'),
        ('overdue_fu', 'Overdue for Follow-Up'),
    ]

    rows = []
    if key == 'awaiting_plan':
        rows = _pt_rows(pts_base.exclude(treatment_plans__soft_deleted=False))
    elif key == 'awaiting_init':
        rows = _pt_rows(pts_base.filter(treatment_plans__versions__is_active=True, treatment_plans__versions__phases__components__status_code='PLANNED').distinct())
    elif key == 'awaiting_nast':
        rows = _pt_rows(pts_base.filter(treatment_plans__versions__is_active=True, treatment_plans__versions__phases__components__component_type__code='NAST', treatment_plans__versions__phases__components__nast_course__isnull=True).distinct())
    elif key == 'receiving_nast':
        rows = _pt_rows(pts_base.filter(nast_courses__status='ONGOING', nast_courses__soft_deleted=False).distinct())
    elif key == 'awaiting_post_nast':
        rows = _pt_rows(pts_base.filter(nast_courses__status='COMPLETED', nast_courses__soft_deleted=False).exclude(encounters__phase_tag__phase_code='POST_NAST', encounters__soft_deleted=False).distinct())
    elif key == 'awaiting_surgery':
        rows = _pt_rows(pts_base.filter(treatment_plans__versions__is_active=True, treatment_plans__versions__phases__components__component_type__code='SURGERY', treatment_plans__versions__phases__components__surgery__isnull=True).distinct())
    elif key == 'awaiting_postop_path':
        rows = _pt_rows(pts_base.filter(surgeries__soft_deleted=False, surgeries__margin_status__isnull=True).distinct())
    elif key == 'awaiting_adj_rt':
        rows = _pt_rows(pts_base.filter(surgeries__soft_deleted=False).exclude(ebrt_courses__soft_deleted=False).exclude(brachy_courses__soft_deleted=False).distinct())
    elif key == 'receiving_rt':
        rows = _pt_rows(pts_base.filter(Q(ebrt_courses__status='ONGOING', ebrt_courses__soft_deleted=False) | Q(brachy_courses__status='ONGOING', brachy_courses__soft_deleted=False)).distinct())
    elif key == 'interrupted':
        rows = _pt_rows(pts_base.filter(Q(ebrt_courses__status='ON_HOLD', ebrt_courses__soft_deleted=False) | Q(weekly_rt_reviews__treatment_interruption=True, weekly_rt_reviews__soft_deleted=False)).distinct())
    elif key == 'not_started':
        rows = _pt_rows(pts_base.filter(treatment_plans__versions__is_active=True, treatment_plans__versions__phases__components__status_code='NOT_STARTED').distinct())
    elif key == 'discontinued':
        rows = _pt_rows(pts_base.filter(Q(ebrt_courses__status='DISCONTINUED') | Q(nast_courses__status='DISCONTINUED') | Q(adjuvant_sast_courses__status='DISCONTINUED')).distinct())
    elif key == 'awaiting_mdt':
        rows = _pt_rows(pts_base.filter(mdt_cases__status__in=['Draft', 'Scheduled', 'Discussed / Awaiting Approval', 'Deferred', 'Rescheduled'], mdt_cases__soft_deleted=False).distinct())
    elif key == 'overdue_reassess':
        rows = _pt_rows(pts_base.filter(treatment_plans__versions__is_active=True, treatment_plans__versions__phases__is_decision_checkpoint=True, treatment_plans__versions__phases__checkpoint_resolved=False).distinct())
    elif key == 'overdue_fu':
        rows = _pt_rows(pts_base.filter(follow_up_records__next_follow_up_date__lt=today, follow_up_records__soft_deleted=False).distinct())

    return render(request, 'treatment_planning/worklists_hub.html', {
        'lists_meta': lists_meta,
        'current_key': key,
        'current_label': dict(lists_meta).get(key, key),
        'rows': rows,
        'primary_sites': PrimarySite.objects.filter(is_active=True),
        'site_filter': site_filter,
    })


@login_required
def research_export_view(request):
    """Admin & SubAdmin ONLY: De-identified Research Excel + separate CONFIDENTIAL Linkage Key ZIP."""
    if not can_export_research(request.user):
        messages.error(request, 'Research export is restricted to Administrators and SubAdmins.')
        return redirect('dashboard')
    d_from = request.GET.get('date_from', '').strip() or None
    d_to = request.GET.get('date_to', '').strip() or None
    resp, fname = export_deidentified_zip_response(date_from=d_from, date_to=d_to)
    log_action(request.user, 'EXPORT_RESEARCH', 'DEIDENTIFIED_BUNDLE', fname, f'Exported de-identified research bundle + linkage key (from={d_from}, to={d_to})')
    return resp


@login_required
def add_treatment_dispatch_view(request, mr_no):
    """Single '+ Add Treatment' dispatcher driven by TreatmentModalityLookup."""
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    mod_id = request.GET.get('modality') or request.POST.get('modality')
    mod = TreatmentModalityLookup.objects.filter(pk=mod_id).first() if mod_id else None
    if not mod:
        return redirect('treatment_journey', mr_no=mr_no)
    if mod.handler == 'surgery':
        return redirect('surgery_create', mr_no=mr_no)
    if mod.handler == 'systemic':
        return redirect('systemic_hub', mr_no=mr_no)
    if mod.handler == 'radiotherapy':
        return redirect('radiotherapy_hub', mr_no=mr_no)
    return redirect(f"/journey/patient/{mr_no}/other-tx/new/?modality={mod.modality_id}")


@login_required
def other_treatment_form_view(request, mr_no, other_tx_id=None):
    """Form for Nuclear Medicine (e.g. I-131 ablation) and Other configurable modalities."""
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    obj = get_object_or_404(OtherTreatmentRecord, other_tx_id=other_tx_id, patient=patient, soft_deleted=False) if other_tx_id else None
    default_mod_id = request.GET.get('modality')
    if request.method == 'POST':
        tdate = (request.POST.get('treatment_date') or '').strip()
        title = (request.POST.get('title') or '').strip()
        if not tdate or not title:
            messages.error(request, 'Treatment Date and Procedure/Agent Name are required.')
            return redirect(request.path)
        rec = obj or OtherTreatmentRecord(patient=patient, entered_by=request.user.username)
        rec.modality_id = request.POST.get('modality') or None
        rec.treatment_date = tdate
        rec.end_date = request.POST.get('end_date') or None
        rec.title = title
        rec.dose_details = request.POST.get('dose_details', '').strip() or None
        rec.status = request.POST.get('status', 'COMPLETED')
        rec.notes = request.POST.get('notes', '').strip() or None
        rec.special_notes = request.POST.get('special_notes', '').strip() or None
        comp_val = request.POST.get('complications_present')
        rec.complications_present = True if comp_val == 'True' else (False if comp_val == 'False' else None)
        rec.complications_notes = request.POST.get('complications_notes', '').strip() or None if rec.complications_present else None
        rec.last_modified_by = request.user.username
        rec.save()
        log_action(request.user, 'UPDATE' if obj else 'INSERT', 'tblOtherTreatmentRecord', rec.other_tx_id, f'Saved {rec.modality}: {rec.title}')
        messages.success(request, f'Saved {rec.title}.')
        return redirect('treatment_journey', mr_no=mr_no)
    return render(request, 'treatment_planning/other_treatment_form.html', {
        'patient': patient, 'obj': obj,
        'modalities': TreatmentModalityLookup.objects.filter(is_active=True, handler='other'),
        'default_mod_id': int(default_mod_id) if default_mod_id and default_mod_id.isdigit() else None,
        'statuses': TreatmentStatusLookup.objects.filter(is_active=True),
        'today': date.today(),
    })


@login_required
def form_config_view(request):
    """Admin-configurable treatment form fields (visible, required, label, order)."""
    if not is_admin_user(request.user):
        messages.error(request, 'Only Administrators can configure treatment forms.')
        return redirect('dashboard')
    form_key = request.GET.get('form', 'surgery')
    if request.method == 'POST':
        fid = request.POST.get('field_config_id')
        fc = get_object_or_404(TreatmentFormFieldConfig, pk=fid)
        fc.label = request.POST.get('label', fc.label).strip() or fc.label
        fc.is_visible = request.POST.get('is_visible') == 'on'
        fc.is_required = request.POST.get('is_required') == 'on'
        try:
            fc.display_order = int(request.POST.get('display_order', fc.display_order))
        except ValueError:
            pass
        fc.save()
        messages.success(request, f'Updated field "{fc.field_name}".')
        return redirect(f'/journey/form-config/?form={fc.form_key}')
    return render(request, 'treatment_planning/form_config.html', {
        'form_choices': TreatmentFormFieldConfig.FORM_CHOICES,
        'current_form': form_key,
        'fields': TreatmentFormFieldConfig.objects.filter(form_key=form_key).order_by('display_order'),
    })
