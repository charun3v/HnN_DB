import csv
import os
from django.core.management.base import BaseCommand
from django.conf import settings
from django.contrib.auth.models import User


class Command(BaseCommand):
    help = "Idempotently seed all Head & Neck Oncology reference lookups, 96 SVG regions, RBAC roles, Departments, and MDT defaults."

    def handle(self, *args, **options):
        from core.models import Role, Department, State, District, Consultant, PhaseTag, ComplianceReason, UserProfile
        from clinical.models import (
            PrimarySite, Histology, Grade, StagingSystem, BasisOfDiagnosis,
            ECOGScore, EncounterType, SVGRegion,
        )
        from investigations.models import (
            ImagingType, ImagingSite, PathSpecimen, PathBiopsySite, FNACSite,
            PathType, MolecularType, MolecularMarker,
        )
        from mdt.models import DiscussionPurpose, MDTDefaultSchedule
        from radiotherapy.models import (
            EBRTIntent, EBRTTechnique, EBRTSite, TreatmentCentre, RTMachine, InterruptionReason,
        )
        from systemic.models import ChemoAgent, ChemoRegimen, ChemoRoute, DoseUnit, ResponseStatus
        from followup.models import (
            DiseaseStatus, FollowUpContactType, ProxyStatus, RecurrenceSite, CauseOfDeath,
        )

        # 1. Roles
        roles_data = [
            dict(role_id=1, role_name='Admin', role_description='Full system administrator', display_order=1,
                 cap_login=True, cap_view_patients=True, cap_register_patient=True, cap_edit_demographics=True,
                 cap_enter_clinical=True, cap_enter_investigations=True, cap_enter_treatment=True,
                 cap_enter_dosimetry=True, cap_enter_followup=True, cap_approve=True, cap_unlock_approved=True,
                 cap_delete_records=True, cap_manage_users=True, cap_manage_roles=True, cap_view_reports=True,
                 cap_export_data=True, cap_mdt_participate=True, cap_mdt_approve=True, cap_mdt_mark_not_done=True),
            dict(role_id=2, role_name='SubAdmin', role_description='Departmental sub-administrator (can mark MDT Not Done & manage users)', display_order=2,
                 cap_login=True, cap_view_patients=True, cap_register_patient=True, cap_edit_demographics=True,
                 cap_enter_clinical=True, cap_enter_investigations=True, cap_enter_treatment=True,
                 cap_enter_dosimetry=True, cap_enter_followup=True, cap_approve=True, cap_unlock_approved=True,
                 cap_delete_records=False, cap_manage_users=True, cap_manage_roles=False, cap_view_reports=True,
                 cap_export_data=True, cap_mdt_participate=True, cap_mdt_approve=True, cap_mdt_mark_not_done=True),
            dict(role_id=3, role_name='Consultant', role_description='Attending consultant / faculty', display_order=3,
                 cap_login=True, cap_view_patients=True, cap_register_patient=True, cap_edit_demographics=True,
                 cap_enter_clinical=True, cap_enter_investigations=True, cap_enter_treatment=True,
                 cap_enter_dosimetry=True, cap_enter_followup=True, cap_approve=True, cap_unlock_approved=False,
                 cap_delete_records=False, cap_manage_users=False, cap_manage_roles=False, cap_view_reports=True,
                 cap_export_data=True, cap_mdt_participate=True, cap_mdt_approve=True, cap_mdt_mark_not_done=False),
            dict(role_id=4, role_name='Resident', role_description='Resident / Fellow / Senior Resident', display_order=4,
                 cap_login=True, cap_view_patients=True, cap_register_patient=True, cap_edit_demographics=True,
                 cap_enter_clinical=True, cap_enter_investigations=True, cap_enter_treatment=True,
                 cap_enter_dosimetry=True, cap_enter_followup=True, cap_approve=False, cap_unlock_approved=False,
                 cap_delete_records=False, cap_manage_users=False, cap_manage_roles=False, cap_view_reports=True,
                 cap_export_data=False, cap_mdt_participate=True, cap_mdt_approve=False, cap_mdt_mark_not_done=False),
            dict(role_id=5, role_name='Data Entry', role_description='Data manager / clinical coordinator', display_order=5,
                 cap_login=True, cap_view_patients=True, cap_register_patient=True, cap_edit_demographics=True,
                 cap_enter_clinical=True, cap_enter_investigations=True, cap_enter_treatment=False,
                 cap_enter_dosimetry=False, cap_enter_followup=True, cap_approve=False, cap_unlock_approved=False,
                 cap_delete_records=False, cap_manage_users=False, cap_manage_roles=False, cap_view_reports=True,
                 cap_export_data=False, cap_mdt_participate=False, cap_mdt_approve=False, cap_mdt_mark_not_done=False),
            dict(role_id=6, role_name='Viewer', role_description='Read-only reviewer', display_order=6,
                 cap_login=True, cap_view_patients=True, cap_register_patient=False, cap_edit_demographics=False,
                 cap_enter_clinical=False, cap_enter_investigations=False, cap_enter_treatment=False,
                 cap_enter_dosimetry=False, cap_enter_followup=False, cap_approve=False, cap_unlock_approved=False,
                 cap_delete_records=False, cap_manage_users=False, cap_manage_roles=False, cap_view_reports=True,
                 cap_export_data=False, cap_mdt_participate=False, cap_mdt_approve=False, cap_mdt_mark_not_done=False),
            dict(role_id=7, role_name='Nursing', role_description='Oncology nursing staff (clinical notes, weekly RT FU & follow-up)', display_order=7,
                 cap_login=True, cap_view_patients=True, cap_register_patient=False, cap_edit_demographics=False,
                 cap_enter_clinical=True, cap_enter_investigations=False, cap_enter_treatment=False,
                 cap_enter_dosimetry=False, cap_enter_followup=True, cap_approve=False, cap_unlock_approved=False,
                 cap_delete_records=False, cap_manage_users=False, cap_manage_roles=False, cap_view_reports=True,
                 cap_export_data=False, cap_mdt_participate=True, cap_mdt_approve=False, cap_mdt_mark_not_done=False),
            dict(role_id=8, role_name='Speech and Swallow Specialist', role_description='Speech, voice & swallowing therapy specialist', display_order=8,
                 cap_login=True, cap_view_patients=True, cap_register_patient=False, cap_edit_demographics=False,
                 cap_enter_clinical=True, cap_enter_investigations=False, cap_enter_treatment=False,
                 cap_enter_dosimetry=False, cap_enter_followup=True, cap_approve=False, cap_unlock_approved=False,
                 cap_delete_records=False, cap_manage_users=False, cap_manage_roles=False, cap_view_reports=True,
                 cap_export_data=False, cap_mdt_participate=True, cap_mdt_approve=False, cap_mdt_mark_not_done=False),
        ]
        for r in roles_data:
            Role.objects.update_or_create(role_id=r['role_id'], defaults=r)

        # 2. Departments (used in User Registration & MDT Quorum!)
        depts = [
            ('Head and Neck Oncology', 'H&N Onc', True, 1),
            ('Radiation Oncology', 'Rad Onc', True, 2),
            ('Medical Oncology', 'Med Onc', True, 3),
            ('Surgical Oncology', 'Surg Onc', True, 4),
            ('Pathology', 'Path', True, 5),
            ('Radiology', 'Rad', True, 6),
            ('Nuclear Medicine', 'Nuc Med', False, 7),
            ('Dental & Maxillofacial Prosthodontics', 'Dental', False, 8),
            ('Speech & Swallowing Therapy', 'Speech', False, 9),
            ('Palliative Medicine', 'Palliative', False, 10),
            ('ENT / Otorhinolaryngology', 'ENT', False, 11),
            ('Nursing / Allied Health', 'Nursing', False, 12),
        ]
        for name, code, quorum, order in depts:
            Department.objects.update_or_create(
                name=name,
                defaults={'short_code': code, 'counts_for_quorum': quorum, 'display_order': order, 'is_active': True},
            )

        # 3. Phase Tags
        phases = [
            ('BASELINE', 'Baseline', 1),
            ('POST_NAST', 'Post-NAST', 2),
            ('POST_OP', 'Post-Op', 3),
            ('PRE_RT', 'Pre-RT', 4),
            ('DURING_RT', 'During RT', 5),
            ('FOLLOWUP', 'Follow-Up', 6),
            ('RECURRENCE', 'Recurrence', 7),
            ('OTHER', 'Other', 8),
        ]
        for code, name, order in phases:
            PhaseTag.objects.update_or_create(
                phase_code=code, defaults={'phase_name': name, 'display_order': order, 'is_active': True}
            )

        # 4. States & Sample Karnataka Districts (KMIO)
        states = [
            (1, 'Karnataka'), (2, 'Andhra Pradesh'), (3, 'Telangana'), (4, 'Tamil Nadu'),
            (5, 'Kerala'), (6, 'Maharashtra'), (7, 'West Bengal'), (8, 'Odisha'), (9, 'Other'),
        ]
        for sid, sname in states:
            State.objects.update_or_create(state_id=sid, defaults={'state_name': sname})
        ka = State.objects.get(state_id=1)
        ka_districts = [
            'Bengaluru Urban', 'Bengaluru Rural', 'Mysuru', 'Tumakuru', 'Mandya', 'Hassan',
            'Kolar', 'Chikkaballapur', 'Ramanagara', 'Shivamogga', 'Davanagere', 'Hubballi-Dharwad',
            'Belagavi', 'Ballari', 'Kalaburagi', 'Mangaluru (Dakshina Kannada)', 'Udupi', 'Raichur',
        ]
        for idx, dname in enumerate(ka_districts, 1):
            District.objects.update_or_create(district_id=idx, defaults={'district_name': dname, 'state': ka})

        # 5. Default Consultants across multiple departments
        hnn_dept = Department.objects.filter(name='Head and Neck Oncology').first()
        rad_dept = Department.objects.filter(name='Radiation Oncology').first()
        med_dept = Department.objects.filter(name='Medical Oncology').first()
        surg_dept = Department.objects.filter(name='Surgical Oncology').first()
        for cid, cname, dept in [
            (1, 'Dr. Unit 1 - H&N Oncology', hnn_dept),
            (2, 'Dr. Unit 2 - H&N Oncology', hnn_dept),
            (3, 'Dr. Unit 1 - Radiation Oncology', rad_dept),
            (4, 'Dr. Unit 1 - Medical Oncology', med_dept),
            (5, 'Dr. Unit 1 - Surgical Oncology', surg_dept),
        ]:
            Consultant.objects.update_or_create(
                consultant_id=cid,
                defaults={'consultant_name': cname, 'department': dept, 'display_order': cid, 'is_active': True},
            )

        # 6. Compliance Reasons
        for code, name, order in [
            ('TOXICITY', 'Treatment-related Toxicity', 1),
            ('FINANCIAL', 'Financial Constraints', 2),
            ('PATIENT_DECLINED', 'Patient Declined / Defaulted', 3),
            ('PROGRESSION', 'Disease Progression', 4),
            ('COMORBIDITY', 'Intercurrent Illness / Comorbidity', 5),
            ('LOGISTICS', 'Machine Downtime / Logistics', 6),
            ('DEATH', 'Death', 7),
            ('OTHER', 'Other', 8),
        ]:
            ComplianceReason.objects.update_or_create(
                reason_code=code, defaults={'reason_name': name, 'display_order': order, 'is_active': True}
            )

        # 7. Head & Neck Primary Sites
        primary_sites = [
            (1, 'Oral Cavity - Oral Tongue', 'Oral Cavity'),
            (2, 'Oral Cavity - Buccal Mucosa', 'Oral Cavity'),
            (3, 'Oral Cavity - Floor of Mouth', 'Oral Cavity'),
            (4, 'Oral Cavity - Lower Alveolus / Gingiva', 'Oral Cavity'),
            (5, 'Oral Cavity - Upper Alveolus / Gingiva', 'Oral Cavity'),
            (6, 'Oral Cavity - Hard Palate', 'Oral Cavity'),
            (7, 'Oral Cavity - Retromolar Trigone', 'Oral Cavity'),
            (8, 'Oral Cavity - Lip', 'Oral Cavity'),
            (9, 'Oral Cavity - Gingivobuccal Sulcus', 'Oral Cavity'),
            (10, 'Oropharynx - Base of Tongue', 'Oropharynx'),
            (11, 'Oropharynx - Tonsil', 'Oropharynx'),
            (12, 'Oropharynx - Soft Palate / Uvula', 'Oropharynx'),
            (13, 'Oropharynx - Posterior Pharyngeal Wall', 'Oropharynx'),
            (14, 'Hypopharynx - Pyriform Sinus', 'Hypopharynx'),
            (15, 'Hypopharynx - Postcricoid', 'Hypopharynx'),
            (16, 'Hypopharynx - Posterior Pharyngeal Wall', 'Hypopharynx'),
            (17, 'Larynx - Supraglottis', 'Larynx'),
            (18, 'Larynx - Glottis', 'Larynx'),
            (19, 'Larynx - Subglottis', 'Larynx'),
            (20, 'Nasopharynx', 'Nasopharynx'),
            (21, 'Nasal Cavity & Paranasal Sinuses (PNS)', 'Sinonasal'),
            (22, 'Salivary Gland - Parotid / Submandibular / Minor', 'Salivary'),
            (23, 'Thyroid', 'Thyroid'),
            (24, 'Carcinoma of Unknown Primary (CUP)', 'CUP'),
            (25, 'Other Head & Neck Site', 'Other'),
        ]
        for sid, sname, grp in primary_sites:
            PrimarySite.objects.update_or_create(
                site_id=sid, defaults={'site': sname, 'site_group': grp, 'display_order': sid, 'is_active': True}
            )

        # 8. Histology, Grade, Staging System, Basis, ECOG, Encounter Types
        for idx, name in enumerate([
            'Squamous Cell Carcinoma (SCC)', 'Verrucous Carcinoma', 'Adenocarcinoma',
            'Mucoepidermoid Carcinoma', 'Adenoid Cystic Carcinoma', 'Acinic Cell Carcinoma',
            'Undifferentiated Nasopharyngeal Carcinoma', 'Papillary Thyroid Carcinoma',
            'Follicular Thyroid Carcinoma', 'Medullary Thyroid Carcinoma',
            'Anaplastic Thyroid Carcinoma', 'Lymphoma', 'Sarcoma', 'Melanoma', 'Other',
        ], 1):
            Histology.objects.update_or_create(
                histology_id=idx, defaults={'histology_name': name, 'display_order': idx, 'is_active': True}
            )

        for idx, name in enumerate([
            'Grade 1 (Well Differentiated)', 'Grade 2 (Moderately Differentiated)',
            'Grade 3 (Poorly Differentiated)', 'Undifferentiated', 'Not Applicable / GX',
        ], 1):
            Grade.objects.update_or_create(grade_id=idx, defaults={'grade_name': name, 'display_order': idx, 'is_active': True})

        for idx, name, ver, app in [
            (1, 'AJCC TNM', '8th Ed', 'Oral Cavity / General H&N'),
            (2, 'AJCC TNM (HPV+/p16+)', '8th Ed', 'Oropharynx p16+'),
            (3, 'AJCC TNM (HPV-/p16-)', '8th Ed', 'Oropharynx p16-'),
            (4, 'AJCC TNM', '8th Ed', 'Nasopharynx'),
            (5, 'AJCC TNM', '8th Ed', 'Larynx / Hypopharynx'),
            (6, 'AJCC TNM', '8th Ed', 'Thyroid / Salivary'),
        ]:
            StagingSystem.objects.update_or_create(
                staging_system_id=idx,
                defaults={'system_name': name, 'system_version': ver, 'applies_to_disease': app, 'display_order': idx, 'is_active': True},
            )

        for idx, name in enumerate(['Histopathology (Biopsy)', 'Histopathology (Resection)', 'Cytology / FNAC', 'Imaging / Clinical', 'Other'], 1):
            BasisOfDiagnosis.objects.update_or_create(basis_id=idx, defaults={'basis_name': name, 'display_order': idx, 'is_active': True})

        for score, desc in [
            (0, 'Fully active, able to carry on all pre-disease performance'),
            (1, 'Restricted in strenuous activity, ambulatory'),
            (2, 'Ambulatory, capable of selfcare, unable to work'),
            (3, 'Limited selfcare, confined to bed/chair >50% waking hours'),
            (4, 'Completely disabled'),
        ]:
            ECOGScore.objects.update_or_create(
                ecog_id=score + 1, defaults={'score': score, 'description': desc, 'display_order': score + 1, 'is_active': True}
            )

        for idx, name in enumerate([
            'Baseline', 'Post-NAST', 'Pre-Surgery', 'Post-Op', 'Pre-RT', 'Pre-Brachy', 'Follow-Up', 'Recurrence'
        ], 1):
            EncounterType.objects.update_or_create(
                encounter_type_id=idx, defaults={'encounter_type_name': name, 'display_order': idx, 'is_active': True}
            )

        # 9. Seed all 96 SVG Regions from the 3 CSV dictionaries!
        csv_specs = [
            ('oral_cavity', os.path.join(settings.BASE_DIR, 'apps', 'core', 'data_oral_cavity.csv')),
            ('oc_fom', os.path.join(settings.BASE_DIR, 'apps', 'core', 'data_oc_fom.csv')),
            ('idl', os.path.join(settings.BASE_DIR, 'apps', 'core', 'data_idl.csv')),
        ]
        svg_count = 0
        for diagram_key, csv_path in csv_specs:
            if not os.path.exists(csv_path):
                self.stdout.write(self.style.WARNING(f"CSV missing: {csv_path}"))
                continue
            with open(csv_path, encoding='utf-8-sig') as f:
                for order_idx, row in enumerate(csv.DictReader(f), 1):
                    rid = row['RegionID'].strip()
                    struct = row['Structure'].strip()
                    side = row.get('Side', '').strip()
                    SVGRegion.objects.update_or_create(
                        region_code=rid,
                        defaults={
                            'diagram_key': diagram_key,
                            'display_label': struct,
                            'side': side,
                            'display_order': order_idx,
                            'is_active': True,
                        },
                    )
                    svg_count += 1

        # 10. Investigations Lookups
        for idx, name in enumerate(['CT Scan', 'MRI', 'PET-CT', 'USG Neck', 'Chest X-Ray', 'OPG / Orthopantomogram', 'Endoscopy / Nasopharyngoscopy', 'Other'], 1):
            ImagingType.objects.update_or_create(imaging_type_id=idx, defaults={'imaging_type_name': name, 'display_order': idx, 'is_active': True})
        for idx, name in enumerate(['Head & Neck (Primary)', 'Neck', 'Thorax / Chest', 'Abdomen', 'Pelvis', 'Brain', 'Whole Body', 'Other'], 1):
            ImagingSite.objects.update_or_create(imaging_site_id=idx, defaults={'imaging_site_name': name, 'display_order': idx, 'is_active': True})
        for idx, name in enumerate(['Punch Biopsy', 'Incisional Biopsy', 'Excisional Biopsy', 'Resection Specimen', 'Neck Dissection Specimen', 'FNAC', 'Cell Block', 'Slide Review'], 1):
            PathSpecimen.objects.update_or_create(specimen_id=idx, defaults={'specimen_name': name, 'display_order': idx, 'is_active': True})
        for idx, name in enumerate(['Oral Tongue', 'Buccal Mucosa', 'Floor of Mouth', 'Alveolus / Gingiva', 'Hard/Soft Palate', 'Base of Tongue', 'Tonsil', 'Pyriform Sinus', 'Larynx / Vocal Cord', 'Nasopharynx', 'Parotid / Salivary', 'Thyroid', 'Neck Node', 'Other'], 1):
            PathBiopsySite.objects.update_or_create(biopsy_site_id=idx, defaults={'biopsy_site_name': name, 'display_order': idx, 'is_active': True})
        for idx, name in enumerate(['Right Neck Node', 'Left Neck Node', 'Bilateral Neck Nodes', 'Thyroid', 'Parotid / Submandibular', 'Other'], 1):
            FNACSite.objects.update_or_create(fnac_site_id=idx, defaults={'fnac_site_name': name, 'display_order': idx, 'is_active': True})
        for idx, name in enumerate(['Histopathology', 'Cytology / FNAC', 'Frozen Section', 'Slide Review'], 1):
            PathType.objects.update_or_create(path_type_id=idx, defaults={'path_type_name': name, 'display_order': idx, 'is_active': True})
        for idx, name in enumerate(['IHC', 'PCR / ISH', 'NGS Panel', 'HPV / EBV Testing', 'Other'], 1):
            MolecularType.objects.update_or_create(molecular_type_id=idx, defaults={'test_type_mol': name, 'display_order': idx, 'is_active': True})
        for idx, name, cat, rt in [
            (1, 'p16', 'IHC', 'Positive/Negative'),
            (2, 'HPV DNA/ISH', 'Molecular', 'Positive/Negative'),
            (3, 'PD-L1 (CPS)', 'IHC', 'Numeric'),
            (4, 'PD-L1 (TPS)', 'IHC', 'Numeric'),
            (5, 'EBV (EBER-ISH)', 'Molecular', 'Positive/Negative'),
            (6, 'EGFR', 'IHC/Molecular', 'Text'),
            (7, 'p53', 'IHC', 'Text'),
            (8, 'Ki-67 (%)', 'IHC', 'Numeric'),
            (9, 'HER2', 'IHC', 'Text'),
            (10, 'Other', 'Other', 'Text'),
        ]:
            MolecularMarker.objects.update_or_create(
                marker_id=idx, defaults={'marker_name': name, 'marker_category': cat, 'result_type': rt, 'display_order': idx, 'is_active': True}
            )

        # 11. MDT Lookups & Default Schedule
        for idx, name in enumerate([
            'Baseline Treatment Plan', 'Post-NAST Reassessment', 'Post-Op Adjuvant Plan',
            'Radiotherapy / Brachy Planning', 'Recurrence / Salvage Discussion',
            'Palliative / Supportive Care', 'Diagnostic / Staging Review',
        ], 1):
            DiscussionPurpose.objects.update_or_create(
                name=name, defaults={'display_order': idx, 'is_active': True}
            )
        MDTDefaultSchedule.get_settings()

        # 12. Radiotherapy Lookups
        for idx, name in enumerate(['Definitive', 'Adjuvant (Post-Op)', 'Neoadjuvant', 'Re-irradiation', 'Palliative'], 1):
            EBRTIntent.objects.update_or_create(intent_id=idx, defaults={'intent_name': name, 'display_order': idx, 'is_active': True})
        for idx, name in enumerate(['IMRT', 'VMAT', '3D-CRT', '2D Conventional', 'SBRT', 'Electrons'], 1):
            EBRTTechnique.objects.update_or_create(technique_id=idx, defaults={'technique_name': name, 'display_order': idx, 'is_active': True})
        for idx, name in enumerate([
            'Primary Site', 'Primary + Bilateral Neck', 'Primary + Unilateral Neck',
            'Post-Op Tumour Bed', 'Post-Op Tumour Bed + Neck', 'Neck Only', 'Brain / Spine / Bone', 'Other'
        ], 1):
            EBRTSite.objects.update_or_create(site_id=idx, defaults={'site_name': name, 'display_order': idx, 'is_active': True})
        for idx, name in enumerate(['KMIO Main Block', 'External Centre'], 1):
            TreatmentCentre.objects.update_or_create(centre_id=idx, defaults={'centre_name': name, 'display_order': idx, 'is_active': True})
        for idx, name in enumerate(['LINAC 1', 'LINAC 2', 'LINAC 3', 'Telecobalt (Bhabhatron / Equinox)', 'External Machine'], 1):
            RTMachine.objects.update_or_create(machine_id=idx, defaults={'machine_name': name, 'display_order': idx, 'is_active': True})
        for idx, name in enumerate(['Mucositis / Dermatitis Toxicity', 'Cytopenia / Infection', 'Machine Breakdown', 'Public Holiday', 'Patient Personal / Logistics', 'Other'], 1):
            InterruptionReason.objects.update_or_create(reason_id=idx, defaults={'reason_name': name, 'display_order': idx, 'is_active': True})

        # 13. Systemic Therapy Lookups (Chemotherapy + Targeted + Immunotherapy)
        agents = [
            (1, 'Cisplatin', 'Chemotherapy'),
            (2, 'Carboplatin', 'Chemotherapy'),
            (3, 'Docetaxel', 'Chemotherapy'),
            (4, 'Paclitaxel', 'Chemotherapy'),
            (5, '5-Fluorouracil (5-FU)', 'Chemotherapy'),
            (6, 'Methotrexate', 'Chemotherapy'),
            (7, 'Capecitabine', 'Chemotherapy'),
            (8, 'Cetuximab', 'Targeted'),
            (9, 'Nimotuzumab', 'Targeted'),
            (10, 'Pembrolizumab', 'Immunotherapy'),
            (11, 'Nivolumab', 'Immunotherapy'),
            (12, 'Other', 'Other'),
        ]
        for aid, aname, aclass in agents:
            ChemoAgent.objects.update_or_create(
                agent_id=aid, defaults={'agent_name': aname, 'agent_class': aclass, 'display_order': aid, 'is_active': True}
            )
        regimens = [
            (1, 'TPF (Docetaxel + Cisplatin + 5-FU)', 'NAST'),
            (2, 'TP (Paclitaxel/Docetaxel + Cisplatin)', 'NAST'),
            (3, 'TC (Paclitaxel + Carboplatin)', 'NAST'),
            (4, 'Weekly Cisplatin', 'Concurrent'),
            (5, '3-Weekly Cisplatin', 'Concurrent'),
            (6, 'Weekly Carboplatin', 'Concurrent'),
            (7, 'Cetuximab + RT', 'Concurrent'),
            (8, 'Nimotuzumab + RT', 'Concurrent'),
            (9, 'Cisplatin + 5-FU', 'NAST / Adjuvant SAST'),
            (10, 'Pembrolizumab (Mono / Chemo)', 'Adjuvant SAST'),
            (11, 'Nivolumab', 'Adjuvant SAST'),
            (12, 'Metronomic MTX + Celecoxib', 'Adjuvant SAST'),
            (13, 'Capecitabine', 'Adjuvant SAST'),
            (14, 'Other', 'Other'),
        ]
        for rid, rname, rcat in regimens:
            ChemoRegimen.objects.update_or_create(
                regimen_id=rid, defaults={'regimen_name': rname, 'regimen_category': rcat, 'display_order': rid, 'is_active': True}
            )
        for idx, name in enumerate(['IV Infusion', 'IV Bolus', 'Oral', 'Subcutaneous'], 1):
            ChemoRoute.objects.update_or_create(route_id=idx, defaults={'route_name': name, 'display_order': idx, 'is_active': True})
        for idx, name in enumerate(['mg/m²', 'mg', 'AUC', 'mg/kg', 'mg flat'], 1):
            DoseUnit.objects.update_or_create(unit_id=idx, defaults={'unit_name': name, 'display_order': idx, 'is_active': True})
        for idx, name in enumerate(['Complete Response (CR)', 'Partial Response (PR)', 'Stable Disease (SD)', 'Progressive Disease (PD)', 'Not Evaluable (NE)'], 1):
            ResponseStatus.objects.update_or_create(response_id=idx, defaults={'response_name': name, 'display_order': idx, 'is_active': True})

        # 14. Follow-Up Lookups
        for idx, name in enumerate(['No Evidence of Disease (NED)', 'Residual Disease', 'Local Recurrence', 'Regional/Nodal Recurrence', 'Distant Metastasis', 'Progression', 'Stable Disease'], 1):
            DiseaseStatus.objects.update_or_create(disease_status_id=idx, defaults={'status_name': name, 'display_order': idx, 'is_active': True})
        for idx, name, is_proxy in [
            (1, 'In-Person Clinic', False), (2, 'Telephone', False), (3, 'Video Consult', False), (4, 'Proxy / Family', True)
        ]:
            FollowUpContactType.objects.update_or_create(
                contact_type_id=idx, defaults={'contact_type': name, 'is_proxy': is_proxy, 'display_order': idx, 'is_active': True}
            )
        for idx, name in enumerate(['Patient Alive & Well', 'Patient Alive with Disease', 'Patient Expired', 'Unknown'], 1):
            ProxyStatus.objects.update_or_create(proxy_status_id=idx, defaults={'status_name': name, 'display_order': idx, 'is_active': True})
        for idx, name, cat in [
            (1, 'Local Primary Site', 'Local'), (2, 'Ipsilateral Neck', 'Nodal'), (3, 'Contralateral Neck', 'Nodal'),
            (4, 'Bilateral Neck', 'Nodal'), (5, 'Lung', 'Distant'), (6, 'Bone', 'Distant'), (7, 'Liver', 'Distant'),
            (8, 'Brain', 'Distant'), (9, 'Second Primary H&N', 'Second Primary'), (10, 'Other', 'Other'),
        ]:
            RecurrenceSite.objects.update_or_create(
                recurrence_site_id=idx, defaults={'site_name': name, 'site_category': cat, 'display_order': idx, 'is_active': True}
            )
        for idx, name in enumerate(['Disease Progression', 'Treatment-related Toxicity', 'Airway / Bleeding Event', 'Cardiovascular', 'Infection / Sepsis', 'Other Non-cancer Cause', 'Unknown'], 1):
            CauseOfDeath.objects.update_or_create(cause_of_death_id=idx, defaults={'cause_name': name, 'display_order': idx, 'is_active': True})

        # 15. Ensure default admin user exists
        admin_role = Role.objects.get(role_id=1)
        if not User.objects.filter(is_superuser=True).exists():
            admin_user = User.objects.create_superuser('admin', 'admin@kmio.local', 'admin123')
            admin_user.first_name = 'System'
            admin_user.last_name = 'Admin'
            admin_user.save()
            UserProfile.objects.update_or_create(
                user=admin_user,
                defaults={'prefix': 'Dr.', 'role': admin_role, 'department': hnn_dept, 'is_approved': True},
            )
            self.stdout.write(self.style.WARNING("Created default superuser: admin / admin123 (please change password after login)"))

        self.stdout.write(self.style.SUCCESS(f"Reference lookups seeded successfully! Total SVG regions synced: {svg_count}"))
