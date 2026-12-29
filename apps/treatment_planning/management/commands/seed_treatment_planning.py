from datetime import time
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Idempotently seed all Treatment Planning, MDT, Status & Compliance lookups, 20 templates, and updated RBAC flags."

    def handle(self, *args, **options):
        from core.models import Role, ComplianceReason, TreatmentStatusLookup
        from mdt.models import MDTPriority, MDTStatusLookup, MDTCloseReason, MDTDefaultSchedule, DiscussionPurpose
        from treatment_planning.models import (
            DiseaseEpisodeType, TreatmentIntent, TreatmentDecisionSource,
            TreatmentComponentType, PlanRevisionReason,
            TreatmentProtocolTemplate, TreatmentProtocolTemplateStep,
        )

        # 1. TreatmentStatusLookup (9 standardized statuses)
        for idx, (code, name, req_r, term, css) in enumerate([
            ('PLANNED', 'Planned', False, False, 'badge-draft'),
            ('SCHEDULED', 'Scheduled', False, False, 'badge-scheduled'),
            ('ONGOING', 'Ongoing', False, False, 'badge-scheduled'),
            ('ON_HOLD', 'On Hold', True, False, 'badge-mdt-open'),
            ('COMPLETED', 'Completed', False, True, 'badge-approved'),
            ('NOT_STARTED', 'Not Started', True, False, 'badge-locked'),
            ('DISCONTINUED', 'Discontinued', True, True, 'badge-locked'),
            ('CANCELLED', 'Cancelled', True, True, 'badge-not-done'),
            ('SUPERSEDED', 'Superseded', False, True, 'badge-draft'),
        ], 1):
            TreatmentStatusLookup.objects.update_or_create(
                status_code=code,
                defaults={'status_name': name, 'requires_reason': req_r, 'is_terminal': term, 'color_class': css, 'display_order': idx, 'is_active': True},
            )

        # 2. Enhanced ComplianceReasons (separate clinician-directed vs patient non-compliance!)
        for idx, (code, name, clin_dir) in enumerate([
            ('PATIENT_UNWILLING', 'Patient unwilling', False),
            ('FINANCIAL', 'Financial constraints', False),
            ('LOGISTICS', 'Logistical constraints / Machine downtime', False),
            ('TOXICITY', 'Treatment toxicity', True),
            ('PROGRESSION', 'Disease progression', True),
            ('INADEQUATE_RESPONSE', 'Inadequate response', True),
            ('POOR_PS', 'Poor performance status', True),
            ('COMORBIDITY', 'Medical comorbidity', True),
            ('DEATH', 'Death', False),
            ('LTFU', 'Lost to follow-up', False),
            ('REFERRED_ELSEWHERE', 'Referred elsewhere', True),
            ('COMPLETED_ELSEWHERE', 'Treatment completed elsewhere', False),
            ('REVISED_DECISION', 'Revised clinical decision', True),
            ('PATIENT_DECLINED', 'Patient declined / Defaulted', False),
            ('OTHER', 'Other', False),
        ], 1):
            ComplianceReason.objects.update_or_create(
                reason_code=code,
                defaults={
                    'reason_name': name, 'is_clinician_directed': clin_dir,
                    'applicable_to_not_started': True, 'applicable_to_on_hold': True,
                    'applicable_to_discontinued': True, 'applicable_to_cancelled': True,
                    'display_order': idx, 'is_active': True,
                },
            )

        # 3. MDT Lookups
        for idx, (code, name, css) in enumerate([('ROUTINE', 'Routine', 'badge-draft'), ('URGENT', 'Urgent', 'badge-locked')], 1):
            MDTPriority.objects.update_or_create(code=code, defaults={'name': name, 'color_class': css, 'display_order': idx, 'is_active': True})

        for idx, (code, name, is_open, req_r, css) in enumerate([
            ('DRAFT', 'Draft', True, False, 'badge-draft'),
            ('SCHEDULED', 'Scheduled', True, False, 'badge-scheduled'),
            ('DISCUSSED', 'Discussed / Awaiting Approval', True, False, 'badge-mdt-open'),
            ('APPROVED', 'Approved', False, False, 'badge-approved'),
            ('DEFERRED', 'Deferred', True, True, 'badge-mdt-open'),
            ('RESCHEDULED', 'Rescheduled', True, True, 'badge-scheduled'),
            ('NOT_DONE', 'Not Done', False, True, 'badge-not-done'),
            ('CANCELLED', 'Cancelled', False, True, 'badge-not-done'),
        ], 1):
            MDTStatusLookup.objects.update_or_create(
                code=code, defaults={'name': name, 'is_open': is_open, 'requires_reason': req_r, 'color_class': css, 'display_order': idx, 'is_active': True}
            )

        for idx, (code, name) in enumerate([
            ('NOT_DISCUSSED', 'Not discussed / Time constraints'),
            ('PENDING_INV', 'Pending investigations / pathology'),
            ('PATIENT_DEFAULTED', 'Patient did not attend / Defaulted'),
            ('CANCELLED_CLIN', 'Cancelled by clinical team'),
            ('SUPERSEDED', 'Superseded by updated plan'),
            ('EMERGENCY_RESCHED', 'Rescheduled due to urgent clinical need'),
            ('OTHER', 'Other'),
        ], 1):
            MDTCloseReason.objects.update_or_create(code=code, defaults={'name': name, 'display_order': idx, 'is_active': True})

        # Ensure full list of MDT discussion purposes
        for idx, pname in enumerate([
            'Diagnostic / Staging Review', 'Initial Treatment Planning', 'Post-Neoadjuvant Reassessment',
            'Preoperative Review', 'Postoperative Pathology Review', 'Radiotherapy / Brachy Planning',
            'Treatment Modification', 'Recurrence / Progression', 'Salvage Treatment Planning',
            'Palliative Care Planning',
        ], 1):
            DiscussionPurpose.objects.get_or_create(name=pname, defaults={'display_order': idx, 'is_active': True})

        # Default MDT cut-off time = 12:00 noon
        sched = MDTDefaultSchedule.get_settings()
        if sched.lock_time == time(9, 0):
            sched.lock_time = time(12, 0)
            sched.save(update_fields=['lock_time'])

        # 4. Treatment Planning Lookups
        for idx, (code, name) in enumerate([
            ('PRIMARY', 'Primary Disease Presentation'),
            ('PERSISTENT', 'Persistent / Residual Disease'),
            ('RECURRENT', 'Recurrent Disease'),
            ('PROGRESSIVE', 'Progressive Disease'),
            ('METASTATIC', 'Metastatic Disease'),
            ('OTHER', 'Other'),
        ], 1):
            DiseaseEpisodeType.objects.update_or_create(code=code, defaults={'name': name, 'display_order': idx, 'is_active': True})

        for idx, (code, name) in enumerate([
            ('CURATIVE', 'Curative'), ('PALLIATIVE', 'Palliative'), ('UNDECIDED', 'Undecided'), ('OTHER', 'Other')
        ], 1):
            TreatmentIntent.objects.update_or_create(code=code, defaults={'name': name, 'display_order': idx, 'is_active': True})

        for idx, (code, name) in enumerate([
            ('CLINICAL_TEAM', 'Clinical Team / Consultant'), ('MDT', 'MDT'), ('OTHER', 'Other')
        ], 1):
            TreatmentDecisionSource.objects.update_or_create(code=code, defaults={'name': name, 'display_order': idx, 'is_active': True})

        comp_defs = [
            ('NAST', 'Neoadjuvant / Induction Systemic Therapy', 'nast', False),
            ('SURGERY', 'Surgery', 'surgery', False),
            ('EBRT', 'External Beam Radiotherapy', 'ebrt', False),
            ('CONC_CHEMO', 'Concurrent Chemotherapy', 'concurrent', False),
            ('CONC_CRT', 'Concurrent Chemoradiotherapy', 'ebrt', False),
            ('BRACHY', 'Brachytherapy', 'brachy', False),
            ('ADJ_SAST', 'Adjuvant Systemic Therapy', 'adjuvant', False),
            ('PALL_SAST', 'Palliative Systemic Therapy', 'adjuvant', False),
            ('SALVAGE', 'Salvage Treatment', 'other', False),
            ('IMMUNO', 'Immunotherapy', 'adjuvant', False),
            ('TARGETED', 'Targeted Therapy', 'adjuvant', False),
            ('CLIN_REASSESS', 'Clinical Reassessment', 'checkpoint', True),
            ('RAD_REASSESS', 'Radiological Reassessment', 'checkpoint', True),
            ('PATH_REVIEW', 'Postoperative Pathology Review', 'checkpoint', True),
            ('MDT_DISC', 'MDT Discussion', 'mdt', True),
            ('OBSERVATION', 'Observation / Surveillance', 'observation', False),
            ('SUPPORTIVE', 'Supportive Care', 'observation', False),
            ('OTHER', 'Other', 'other', False),
        ]
        comp_map = {}
        for idx, (code, name, grp, is_cp) in enumerate(comp_defs, 1):
            obj, _ = TreatmentComponentType.objects.update_or_create(
                code=code, defaults={'name': name, 'modality_group': grp, 'is_checkpoint': is_cp, 'display_order': idx, 'is_active': True}
            )
            comp_map[code] = obj

        for idx, (code, name, cd) in enumerate([
            ('POST_NAST_REASSESS', 'Post-NAST reassessment outcome', True),
            ('POST_OP_PATH', 'Postoperative pathology findings', True),
            ('MDT_REC', 'MDT recommendation', True),
            ('TOXICITY', 'Treatment toxicity / intolerance', True),
            ('PROGRESSION', 'Disease progression / recurrence', True),
            ('POOR_PS', 'Performance status / comorbidity change', True),
            ('PATIENT_PREF', 'Patient preference / unwilling', False),
            ('FINANCIAL_LOG', 'Financial / logistical constraints', False),
            ('OTHER', 'Other', True),
        ], 1):
            PlanRevisionReason.objects.update_or_create(code=code, defaults={'name': name, 'is_clinician_directed': cd, 'display_order': idx, 'is_active': True})

        # 5. All 20 Configurable Treatment Protocol Templates
        int_cur = TreatmentIntent.objects.get(code='CURATIVE')
        int_pal = TreatmentIntent.objects.get(code='PALLIATIVE')
        int_und = TreatmentIntent.objects.get(code='UNDECIDED')

        # Each step tuple: (phase_order, phase_name, comp_code, title, is_conditional, is_checkpoint)
        templates = [
            ('SURG_ALONE', 'Surgery alone', int_cur, [(1, 'Surgery', 'SURGERY', 'Surgery', False, False)]),
            ('SURG_RT', 'Surgery → Radiotherapy', int_cur, [(1, 'Surgery', 'SURGERY', 'Surgery', False, False), (2, 'Adjuvant Radiotherapy', 'EBRT', 'External Beam Radiotherapy', False, False)]),
            ('SURG_CRT', 'Surgery → Concurrent Chemoradiotherapy', int_cur, [(1, 'Surgery', 'SURGERY', 'Surgery', False, False), (2, 'Adjuvant Concurrent CRT', 'EBRT', 'External Beam Radiotherapy', False, False), (2, 'Adjuvant Concurrent CRT', 'CONC_CHEMO', 'Concurrent Chemotherapy', False, False)]),
            ('SURG_REASSESS', 'Surgery → Postoperative Reassessment', int_cur, [(1, 'Surgery', 'SURGERY', 'Surgery', False, False), (2, 'Postoperative Pathology Review', 'PATH_REVIEW', 'Postoperative Pathology Review', True, True)]),
            ('NACT_SURG_RT', 'Neoadjuvant Chemotherapy → Surgery → Radiotherapy', int_cur, [(1, 'Neoadjuvant Therapy', 'NAST', 'Neoadjuvant Chemotherapy', False, False), (2, 'Surgery', 'SURGERY', 'Surgery', False, False), (3, 'Adjuvant Radiotherapy', 'EBRT', 'External Beam Radiotherapy', False, False)]),
            ('NACT_SURG_CRT', 'Neoadjuvant Chemotherapy → Surgery → Concurrent Chemoradiotherapy', int_cur, [(1, 'Neoadjuvant Therapy', 'NAST', 'Neoadjuvant Chemotherapy', False, False), (2, 'Surgery', 'SURGERY', 'Surgery', False, False), (3, 'Adjuvant Concurrent CRT', 'EBRT', 'External Beam Radiotherapy', False, False), (3, 'Adjuvant Concurrent CRT', 'CONC_CHEMO', 'Concurrent Chemotherapy', False, False)]),
            ('NACT_RT', 'Neoadjuvant Chemotherapy → Radiotherapy', int_cur, [(1, 'Neoadjuvant Therapy', 'NAST', 'Neoadjuvant Chemotherapy', False, False), (2, 'Definitive Radiotherapy', 'EBRT', 'External Beam Radiotherapy', False, False)]),
            ('NACT_CRT', 'Neoadjuvant Chemotherapy → Concurrent Chemoradiotherapy', int_cur, [(1, 'Neoadjuvant Therapy', 'NAST', 'Neoadjuvant Chemotherapy', False, False), (2, 'Definitive Concurrent CRT', 'EBRT', 'External Beam Radiotherapy', False, False), (2, 'Definitive Concurrent CRT', 'CONC_CHEMO', 'Concurrent Chemotherapy', False, False)]),
            ('NACT_REASSESS', 'Neoadjuvant Chemotherapy → Reassessment', int_und, [(1, 'Neoadjuvant Therapy', 'NAST', 'Neoadjuvant Chemotherapy', False, False), (2, 'Post-NAST Reassessment', 'CLIN_REASSESS', 'Clinical & Radiological Reassessment', True, True)]),
            ('NACT_RE_SURG_RE', 'Neoadjuvant Chemotherapy → Reassessment → Surgery → Postoperative Reassessment', int_cur, [(1, 'Neoadjuvant Therapy', 'NAST', 'Neoadjuvant Chemotherapy', False, False), (2, 'Post-NAST Reassessment', 'CLIN_REASSESS', 'Post-NAST Reassessment', True, True), (3, 'Surgery', 'SURGERY', 'Surgery', True, False), (4, 'Postoperative Pathology Review', 'PATH_REVIEW', 'Postoperative Pathology Review', True, True)]),
            ('DEF_RT', 'Definitive Radiotherapy', int_cur, [(1, 'Definitive Radiotherapy', 'EBRT', 'External Beam Radiotherapy', False, False)]),
            ('DEF_CRT', 'Definitive Concurrent Chemoradiotherapy', int_cur, [(1, 'Definitive Concurrent CRT', 'EBRT', 'External Beam Radiotherapy', False, False), (1, 'Definitive Concurrent CRT', 'CONC_CHEMO', 'Concurrent Chemotherapy', False, False)]),
            ('BRACHY_ALONE', 'Brachytherapy alone', int_cur, [(1, 'Brachytherapy', 'BRACHY', 'Brachytherapy', False, False)]),
            ('EBRT_BRACHY', 'External Beam Radiotherapy + Brachytherapy', int_cur, [(1, 'External Beam Radiotherapy', 'EBRT', 'External Beam Radiotherapy', False, False), (2, 'Brachytherapy Boost', 'BRACHY', 'Brachytherapy', False, False)]),
            ('SYSTEMIC_ALONE', 'Systemic Therapy', int_und, [(1, 'Systemic Therapy', 'ADJ_SAST', 'Systemic Therapy', False, False)]),
            ('PALL_RT', 'Palliative Radiotherapy', int_pal, [(1, 'Palliative Radiotherapy', 'EBRT', 'Palliative EBRT', False, False)]),
            ('PALL_SYSTEMIC', 'Palliative Systemic Therapy', int_pal, [(1, 'Palliative Systemic Therapy', 'PALL_SAST', 'Palliative Systemic Therapy', False, False)]),
            ('OBSERVATION', 'Observation / Surveillance', int_cur, [(1, 'Observation / Surveillance', 'OBSERVATION', 'Observation / Surveillance', False, False)]),
            ('BSC', 'Best Supportive Care', int_pal, [(1, 'Best Supportive Care', 'SUPPORTIVE', 'Best Supportive Care', False, False)]),
            ('CUSTOM', 'Custom Treatment Pathway', int_und, []),
        ]
        for idx, (tcode, tname, def_int, steps) in enumerate(templates, 1):
            tmpl, created = TreatmentProtocolTemplate.objects.get_or_create(
                code=tcode,
                defaults={'name': tname, 'default_intent': def_int, 'display_order': idx, 'is_active': True},
            )
            if created and steps:
                order_tracker = {}
                for p_ord, p_name, c_code, c_title, is_cond, is_cp in steps:
                    c_ord = order_tracker.get(p_ord, 0) + 1
                    order_tracker[p_ord] = c_ord
                    TreatmentProtocolTemplateStep.objects.create(
                        template=tmpl, phase_order=p_ord, phase_name=p_name,
                        component_order=c_ord, component_type=comp_map[c_code],
                        title=c_title, is_conditional=is_cond, is_decision_checkpoint=is_cp,
                    )

        # 6. Update RBAC Flags strictly matching confirmed permissions:
        #    Export & Research Export -> Admin & SubAdmin ONLY!
        #    Approve/Revise plans & Close MDT ("Not Done" / "Approve") -> Admin, SubAdmin, Consultant
        #    Draft plans & Raise MDT -> Admin, SubAdmin, Consultant, Resident
        rbac_matrix = {
            'Admin': dict(cap_export_data=True, cap_export_research=True, cap_view_treatment_plans=True, cap_create_treatment_plans=True, cap_edit_draft_plans=True, cap_approve_treatment_plans=True, cap_revise_treatment_plans=True, cap_manage_templates=True, cap_raise_mdt=True, cap_mdt_approve=True, cap_mdt_mark_not_done=True, cap_cancel_reschedule_mdt=True),
            'SubAdmin': dict(cap_export_data=True, cap_export_research=True, cap_view_treatment_plans=True, cap_create_treatment_plans=True, cap_edit_draft_plans=True, cap_approve_treatment_plans=True, cap_revise_treatment_plans=True, cap_manage_templates=True, cap_raise_mdt=True, cap_mdt_approve=True, cap_mdt_mark_not_done=True, cap_cancel_reschedule_mdt=True),
            'Consultant': dict(cap_export_data=False, cap_export_research=False, cap_view_treatment_plans=True, cap_create_treatment_plans=True, cap_edit_draft_plans=True, cap_approve_treatment_plans=True, cap_revise_treatment_plans=True, cap_manage_templates=False, cap_raise_mdt=True, cap_mdt_approve=True, cap_mdt_mark_not_done=True, cap_cancel_reschedule_mdt=True),
            'Resident': dict(cap_export_data=False, cap_export_research=False, cap_view_treatment_plans=True, cap_create_treatment_plans=True, cap_edit_draft_plans=True, cap_approve_treatment_plans=False, cap_revise_treatment_plans=False, cap_manage_templates=False, cap_raise_mdt=True, cap_mdt_approve=False, cap_mdt_mark_not_done=False, cap_cancel_reschedule_mdt=False),
            'Data Entry': dict(cap_export_data=False, cap_export_research=False, cap_view_treatment_plans=True, cap_create_treatment_plans=False, cap_edit_draft_plans=False, cap_approve_treatment_plans=False, cap_revise_treatment_plans=False, cap_manage_templates=False, cap_raise_mdt=False, cap_mdt_approve=False, cap_mdt_mark_not_done=False, cap_cancel_reschedule_mdt=False),
            'Viewer': dict(cap_export_data=False, cap_export_research=False, cap_view_treatment_plans=True, cap_create_treatment_plans=False, cap_edit_draft_plans=False, cap_approve_treatment_plans=False, cap_revise_treatment_plans=False, cap_manage_templates=False, cap_raise_mdt=False, cap_mdt_approve=False, cap_mdt_mark_not_done=False, cap_cancel_reschedule_mdt=False),
            'Nursing': dict(cap_export_data=False, cap_export_research=False, cap_view_treatment_plans=True, cap_create_treatment_plans=False, cap_edit_draft_plans=False, cap_approve_treatment_plans=False, cap_revise_treatment_plans=False, cap_manage_templates=False, cap_raise_mdt=False, cap_mdt_approve=False, cap_mdt_mark_not_done=False, cap_cancel_reschedule_mdt=False),
            'Speech and Swallow Specialist': dict(cap_export_data=False, cap_export_research=False, cap_view_treatment_plans=True, cap_create_treatment_plans=False, cap_edit_draft_plans=False, cap_approve_treatment_plans=False, cap_revise_treatment_plans=False, cap_manage_templates=False, cap_raise_mdt=False, cap_mdt_approve=False, cap_mdt_mark_not_done=False, cap_cancel_reschedule_mdt=False),
        }
        for rname, flags in rbac_matrix.items():
            Role.objects.filter(role_name=rname).update(**flags)

        self.stdout.write(self.style.SUCCESS(
            f"Seeded Treatment Planning lookups, {TreatmentProtocolTemplate.objects.count()} templates, MDT lookups (cut-off 12:00 noon), and RBAC matrix!"
        ))
