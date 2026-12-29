"""
Idempotent retrospective backfill for existing patients:
Creates Primary DiseaseEpisode, Baseline StagingAssessment (without touching original Diagnosis!),
links all historical records (encounters, surgeries, NAST, EBRT, conc, brachy, adj, inv, MDT, FU),
and builds a Historical TreatmentPlan matching their delivered pathway!
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from patients.models import Patient
from core.models import PhaseTag
from treatment_planning.models import (
    DiseaseEpisodeType, TreatmentIntent, TreatmentDecisionSource, TreatmentComponentType,
    DiseaseEpisode, StagingAssessment, TreatmentPlan, TreatmentPlanVersion, TreatmentPhase, TreatmentComponent,
)


class Command(BaseCommand):
    help = "Backfill DiseaseEpisode, Baseline StagingAssessment, and retrospective TreatmentPlans for existing patients."

    def handle(self, *args, **options):
        ep_primary = DiseaseEpisodeType.objects.get(code='PRIMARY')
        int_cur = TreatmentIntent.objects.get(code='CURATIVE')
        src_mdt = TreatmentDecisionSource.objects.get(code='MDT')
        src_clin = TreatmentDecisionSource.objects.get(code='CLINICAL_TEAM')
        ph_base = PhaseTag.objects.filter(phase_code='BASELINE').first()
        ctype = {c.code: c for c in TreatmentComponentType.objects.all()}

        created_eps = 0
        created_plans = 0

        for pt in Patient.objects.filter(soft_deleted=False):
            with transaction.atomic():
                diag = pt.current_diagnosis
                if not diag:
                    continue

                ep = DiseaseEpisode.objects.filter(patient=pt, diagnosis=diag, soft_deleted=False).first()
                if not ep:
                    ep = DiseaseEpisode.objects.create(
                        patient=pt, diagnosis=diag, episode_type=ep_primary, episode_number=1,
                        label='Primary Disease Presentation', onset_date=diag.date_of_diagnosis or pt.date_of_registration,
                        is_active_episode=True, entered_by='backfill',
                    )
                    created_eps += 1

                # Preserve Baseline StagingAssessment without altering Diagnosis
                if not StagingAssessment.objects.filter(patient=pt, diagnosis=diag, disease_episode=ep, phase_tag=ph_base).exists():
                    StagingAssessment.objects.create(
                        patient=pt, diagnosis=diag, disease_episode=ep, phase_tag=ph_base,
                        assessment_date=diag.date_of_diagnosis, staging_prefix='c',
                        t_status=diag.t_status, n_status=diag.n_status, m_status=diag.m_status,
                        stage_text=diag.stage_text, p16_status=diag.p16_status, ene_status=diag.ene_clinical,
                        entered_by='backfill',
                    )

                # Attach existing records to this episode where NULL
                pt.encounters.filter(disease_episode__isnull=True).update(disease_episode=ep)
                pt.surgeries.filter(disease_episode__isnull=True).update(disease_episode=ep)
                pt.blood_tests.filter(disease_episode__isnull=True).update(disease_episode=ep)
                pt.pathology_reports.filter(disease_episode__isnull=True).update(disease_episode=ep)
                pt.imaging_studies.filter(disease_episode__isnull=True).update(disease_episode=ep)
                pt.molecular_tests.filter(disease_episode__isnull=True).update(disease_episode=ep)
                pt.echo_studies.filter(disease_episode__isnull=True).update(disease_episode=ep)
                pt.nast_courses.filter(disease_episode__isnull=True).update(disease_episode=ep)
                pt.ebrt_courses.filter(disease_episode__isnull=True).update(disease_episode=ep)
                pt.concurrent_chemo_courses.filter(disease_episode__isnull=True).update(disease_episode=ep)
                pt.brachy_courses.filter(disease_episode__isnull=True).update(disease_episode=ep)
                pt.adjuvant_sast_courses.filter(disease_episode__isnull=True).update(disease_episode=ep)
                pt.weekly_rt_reviews.filter(disease_episode__isnull=True).update(disease_episode=ep)
                pt.follow_up_records.filter(disease_episode__isnull=True).update(disease_episode=ep)
                pt.mdt_cases.filter(disease_episode__isnull=True).update(disease_episode=ep, diagnosis=diag)

                # Backfill TreatmentPlan if none exists and patient has delivered treatments
                if TreatmentPlan.objects.filter(patient=pt, disease_episode=ep, soft_deleted=False).exists():
                    continue

                timeline = []
                for n in pt.nast_courses.filter(soft_deleted=False):
                    timeline.append((n.start_date or pt.date_of_registration, 'NAST', 'Neoadjuvant Chemotherapy', {'nast_course': n}))
                for s in pt.surgeries.filter(soft_deleted=False):
                    timeline.append((s.surgery_date or pt.date_of_registration, 'SURGERY', s.procedure_name, {'surgery': s}))
                for b in pt.brachy_courses.filter(soft_deleted=False):
                    timeline.append((b.start_date or pt.date_of_registration, 'BRACHY', f'Brachytherapy ({b.number_of_planes} plane(s))', {'brachy_course': b}))
                for r in pt.ebrt_courses.filter(soft_deleted=False):
                    conc = list(pt.concurrent_chemo_courses.filter(ebrt_course=r, soft_deleted=False))
                    timeline.append((r.start_date or pt.date_of_registration, 'EBRT', 'External Beam Radiotherapy', {'ebrt_course': r, 'concurrent_list': conc}))
                for a in pt.adjuvant_sast_courses.filter(soft_deleted=False):
                    timeline.append((a.start_date or pt.date_of_registration, 'ADJ_SAST', 'Adjuvant Systemic Therapy', {'adjuvant_course': a}))

                if not timeline:
                    continue
                timeline.sort(key=lambda x: x[0])

                first_mdt = pt.mdt_cases.filter(soft_deleted=False).order_by('date_mdt_planned').first()
                plan = TreatmentPlan.objects.create(
                    patient=pt, diagnosis=diag, disease_episode=ep,
                    plan_title='Retrospective Historical Pathway',
                    intent=int_cur,
                    decision_date=first_mdt.date_mdt_conducted if (first_mdt and first_mdt.date_mdt_conducted) else diag.date_of_diagnosis,
                    decision_source=src_mdt if first_mdt else src_clin,
                    linked_mdt=first_mdt,
                    responsible_consultant=pt.primary_consultant,
                    responsible_department=pt.primary_consultant.department if pt.primary_consultant else None,
                    status='ACTIVE', is_retrospective=True, created_by='backfill', approved_by='backfill',
                )
                ver = TreatmentPlanVersion.objects.create(
                    plan=plan, version_number=1, is_original=True, is_active=True,
                    effective_date=plan.decision_date, linked_mdt=first_mdt, created_by='backfill', approved_by='backfill',
                )

                for idx, (dt, code, title, refs) in enumerate(timeline, 1):
                    conc_list = refs.pop('concurrent_list', [])
                    ph_name = 'Concurrent CRT' if conc_list else title[:100]
                    phase = TreatmentPhase.objects.create(version=ver, phase_order=idx, phase_name=ph_name)
                    comp = TreatmentComponent.objects.create(
                        phase=phase, component_order=1, component_type=ctype[code], title=title[:190], intent=int_cur, **refs
                    )
                    comp.sync_dates_from_linked()
                    comp.save()
                    for c_idx, cc in enumerate(conc_list, 2):
                        c_comp = TreatmentComponent.objects.create(
                            phase=phase, component_order=c_idx, component_type=ctype['CONC_CHEMO'],
                            title='Concurrent Chemotherapy', intent=int_cur, concurrent_course=cc,
                        )
                        c_comp.sync_dates_from_linked()
                        c_comp.save()

                ver.refresh_snapshot()
                created_plans += 1

        self.stdout.write(self.style.SUCCESS(
            f"Backfill complete: Created {created_eps} DiseaseEpisode(s) and {created_plans} retrospective TreatmentPlan(s)."
        ))
