"""Seeds 5 realistic demo Head & Neck Oncology patients covering all 5 treatment pathways, each with 1+ MDTs."""
import io
from datetime import date, timedelta
from django.core.management.base import BaseCommand
from django.core.files.base import ContentFile
from django.contrib.auth.models import User
from django.utils import timezone
from PIL import Image, ImageDraw

from core.models import State, District, Consultant, PhaseTag
from patients.models import Patient
from clinical.models import (
    PrimarySite, Histology, Grade, StagingSystem, BasisOfDiagnosis,
    ECOGScore, EncounterType, SVGRegion,
    Encounter, ClinicalLesion, ClinicalSVGFinding, ClinicalHistory, Diagnosis, SurgeryRecord,
)
from investigations.models import (
    ImagingType, ImagingSite, PathSpecimen, PathBiopsySite, PathType,
    MolecularType, MolecularMarker,
    BloodInvestigation, PathologyInvestigation, ImagingInvestigation,
    MolecularInvestigation, MolecularResult, EchocardiogramInvestigation,
)
from mdt.models import MDTConsensus, DiscussionPurpose
from radiotherapy.models import (
    EBRTIntent, EBRTTechnique, EBRTSite, TreatmentCentre, RTMachine,
    EBRTCourse, EBRTCourseSite, BrachyCourse, WeeklyRTFollowUp,
)
from systemic.models import (
    ChemoAgent, ChemoRegimen, ChemoRoute, DoseUnit, ResponseStatus,
    NASTCourse, NASTCycle, NASTDrug,
    ConcurrentChemoCourse, ConcurrentChemoCycle, ConcurrentChemoDrug,
)
from followup.models import DiseaseStatus, FollowUpContactType, FollowUpStatus
from documents.models import ClinicalPhoto


def _make_demo_image(title, subtitle, bg=(30, 64, 110), accent=(239, 68, 68)):
    img = Image.new('RGB', (480, 320), bg)
    draw = ImageDraw.Draw(img)
    draw.rectangle([16, 16, 464, 304], outline=(255, 255, 255), width=2)
    draw.ellipse([160, 85, 320, 225], fill=accent, outline=(255, 255, 255), width=3)
    draw.text((34, 34), title, fill=(255, 255, 255))
    draw.text((34, 265), subtitle, fill=(226, 232, 240))
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return ContentFile(buf.getvalue())


class Command(BaseCommand):
    help = "Populate 5 realistic fake H&N Oncology patients (1 each for the 5 requested pathways), each with 1+ MDTs."

    def handle(self, *args, **options):
        today = date.today()
        admin = User.objects.filter(username='admin').first()
        ka = State.objects.filter(state_name='Karnataka').first()
        blr = District.objects.filter(district_name='Bengaluru Urban').first()
        mys = District.objects.filter(district_name='Mysuru').first()
        c_hnn = Consultant.objects.filter(department__name='Head and Neck Oncology').first()
        c_rad = Consultant.objects.filter(department__name='Radiation Oncology').first()
        c_med = Consultant.objects.filter(department__name='Medical Oncology').first()

        ph_base = PhaseTag.objects.get(phase_code='BASELINE')
        ph_pn = PhaseTag.objects.get(phase_code='POST_NAST')
        ph_po = PhaseTag.objects.get(phase_code='POST_OP')
        ph_fu = PhaseTag.objects.get(phase_code='FOLLOWUP')

        et_base = EncounterType.objects.get(encounter_type_name='Baseline')
        et_pn = EncounterType.objects.get(encounter_type_name='Post-NAST')
        et_fu = EncounterType.objects.filter(encounter_type_name='Follow-Up').first()

        scc = Histology.objects.filter(histology_name__icontains='Squamous').first()
        g2 = Grade.objects.filter(grade_name__icontains='Grade 2').first()
        g1 = Grade.objects.filter(grade_name__icontains='Grade 1').first()
        ajcc = StagingSystem.objects.filter(staging_system_id=1).first()
        basis_bx = BasisOfDiagnosis.objects.filter(basis_name__icontains='Biopsy').first()
        ecog1 = ECOGScore.objects.filter(score=1).first()
        ecog0 = ECOGScore.objects.filter(score=0).first()

        ct_scan = ImagingType.objects.filter(imaging_type_name__icontains='CT').first()
        mri_scan = ImagingType.objects.filter(imaging_type_name__icontains='MRI').first()
        img_hn = ImagingSite.objects.filter(imaging_site_name__icontains='Head').first()
        img_neck = ImagingSite.objects.filter(imaging_site_name__icontains='Neck').first()
        spec_bx = PathSpecimen.objects.filter(specimen_name__icontains='Punch').first()
        ptype_hp = PathType.objects.filter(path_type_name__icontains='Histopathology').first()
        mol_ihc = MolecularType.objects.filter(test_type_mol='IHC').first()
        mk_p16 = MolecularMarker.objects.filter(marker_name='p16').first()
        mk_pdl1 = MolecularMarker.objects.filter(marker_name__icontains='PD-L1 (CPS)').first()

        pur_base = DiscussionPurpose.objects.filter(name__icontains='Baseline').first()
        pur_pn = DiscussionPurpose.objects.filter(name__icontains='Post-NAST').first()
        pur_po = DiscussionPurpose.objects.filter(name__icontains='Post-Op').first()
        pur_fu = DiscussionPurpose.objects.filter(name__icontains='Radiotherapy').first()

        int_def = EBRTIntent.objects.filter(intent_name='Definitive').first()
        int_adj = EBRTIntent.objects.filter(intent_name__icontains='Adjuvant').first()
        tech_imrt = EBRTTechnique.objects.filter(technique_name='IMRT').first()
        tech_vmat = EBRTTechnique.objects.filter(technique_name='VMAT').first()
        centre = TreatmentCentre.objects.first()
        linac1 = RTMachine.objects.filter(machine_name__icontains='LINAC 1').first()
        linac2 = RTMachine.objects.filter(machine_name__icontains='LINAC 2').first()
        site_prim_bilat = EBRTSite.objects.filter(site_name__icontains='Bilateral').first()
        site_bed = EBRTSite.objects.filter(site_name__icontains='Tumour Bed').first()

        reg_tpf = ChemoRegimen.objects.filter(regimen_name__icontains='TPF').first()
        reg_wcis = ChemoRegimen.objects.filter(regimen_name__icontains='Weekly Cisplatin').first()
        ag_cis = ChemoAgent.objects.filter(agent_name='Cisplatin').first()
        ag_doc = ChemoAgent.objects.filter(agent_name='Docetaxel').first()
        ag_5fu = ChemoAgent.objects.filter(agent_name__icontains='5-FU').first()
        unit_mgm2 = DoseUnit.objects.filter(unit_name__icontains='m²').first()
        route_iv = ChemoRoute.objects.filter(route_name__icontains='IV Infusion').first()
        resp_pr = ResponseStatus.objects.filter(response_name__icontains='Partial').first()
        ds_ned = DiseaseStatus.objects.filter(status_name__icontains='NED').first()
        ct_inperson = FollowUpContactType.objects.filter(contact_type__icontains='In-Person').first()

        def _reset(mr):
            Patient.objects.filter(mr_no=mr).delete()

        def _add_svgs(enc, codes):
            for c in codes:
                reg = SVGRegion.objects.filter(region_code=c).first()
                if reg:
                    ClinicalSVGFinding.objects.get_or_create(
                        encounter=enc, region=reg,
                        defaults={'involvement_type': 'Involved', 'entered_by': 'demo_seed'},
                    )

        def _add_photo(pt, mod, oid, cat, caption, fname, bg, accent):
            cp = ClinicalPhoto(
                patient=pt, module=mod, object_id=oid, photo_category=cat,
                caption=caption, taken_date=today - timedelta(days=5), uploaded_by='demo_seed',
            )
            cp.file.save(fname, _make_demo_image(f"{pt.mr_no} | {mod.upper()}", caption, bg, accent), save=True)

        def _add_mdt(pt, enc, phase, purpose, d_plan, status, summary, disc, cons, actions):
            m = MDTConsensus.objects.create(
                patient=pt, encounter=enc, phase_tag=phase, purpose=purpose,
                date_mdt_planned=d_plan,
                date_mdt_conducted=d_plan if status == 'Approved' else None,
                clinical_summary=summary, mdt_discussion=disc, consensus=cons,
                followup_actions=actions, status=status, entered_by='demo_seed',
                approved_by='admin' if status == 'Approved' else None,
                approved_on=timezone.now() if status == 'Approved' else None,
            )
            if admin:
                m.attendee_users.add(admin)
            return m

        # =====================================================================
        # 1. NACT -> Surgery -> Adjuvant RT
        # =====================================================================
        _reset('DEMO-HNN-001')
        p1 = Patient.objects.create(
            mr_no='DEMO-HNN-001', pt_name='Rajesh Kumar (Demo)', sex='Male',
            date_of_birth=date(1972, 4, 18), date_of_registration=today - timedelta(days=190),
            phone='9845000001', address='Jayanagar 4th Block, Bengaluru', state=ka, district=blr,
            primary_consultant=c_hnn, entered_by='demo_seed',
            notes='Pathway 1: NACT -> Surgery -> Adjuvant RT',
        )
        p1.consultants.set([c for c in [c_hnn, c_rad, c_med] if c])
        ClinicalHistory.objects.create(
            patient=p1, snapshot_date=today - timedelta(days=189),
            hpi='Non-healing right buccal mucosa ulcer x 4 months with restricted mouth opening.',
            tobacco_chewing=True, gutkha_areca=True, smoking=True, smoking_pack_years='15 pack-years',
            hypertension=True, sym_ulcer_growth=True, sym_trismus=True, sym_pain_otalgia=True,
            symptom_duration='4 months', entered_by='demo_seed',
        )
        Diagnosis.objects.create(
            patient=p1, date_of_diagnosis=today - timedelta(days=185),
            primary_site=PrimarySite.objects.filter(site__icontains='Buccal Mucosa').first(),
            histology=scc, grade=g2, basis=basis_bx, staging_system=ajcc,
            t_status='T4a', n_status='N2b', m_status='M0', stage_text='IVA',
            laterality='Right', ene_clinical='Absent', is_current=True, entered_by='demo_seed',
        )
        e1 = Encounter.objects.create(
            patient=p1, encounter_type=et_base, phase_tag=ph_base, encounter_date=today - timedelta(days=188),
            height=170, weight=64, ecog=ecog1, mouth_opening_mm=22, trismus=True,
            number_of_lesions=2, neck_nodes_present=True, neck_node_levels='Right IB, II', neck_node_largest_mm=24,
            examination_findings='Ulceroproliferative right buccal mucosa growth extending to anterior FOM with skin induration.',
            entered_by='demo_seed',
        )
        ClinicalLesion.objects.create(encounter=e1, lesion_number=1, site='Right Buccal Mucosa', laterality='Right', size_ap_mm=45, size_ll_mm=32, size_thickness_mm=18, lesion_notes='Ulceroproliferative')
        ClinicalLesion.objects.create(encounter=e1, lesion_number=2, site='Right Anterior FOM extension', laterality='Right', size_ap_mm=18, size_ll_mm=12, size_thickness_mm=7, lesion_notes='Contiguous satellite')
        _add_svgs(e1, ['OC_BM_A_Rt', 'OC_BM_P_Rt', 'OC_AOM_Rt', 'OC_FOM_Rt'])
        _add_photo(p1, 'clinical', e1.clinical_id, 'clinical', 'Baseline Right Buccal Mucosa Lesion', 'demo1_base.png', (30, 58, 95), (220, 38, 38))
        im1 = ImagingInvestigation.objects.create(
            patient=p1, phase_tag=ph_base, encounter=e1, imaging_date=today - timedelta(days=186),
            imaging_type=ct_scan, largest_lesion_mm='46 x 34 x 19 mm', nodal_summary='Right IB (16mm), II (24mm)',
            impression='Locally advanced right buccal mucosa SCC with masticator space abutment.', entered_by='demo_seed',
        )
        im1.imaging_sites.set([x for x in [img_hn, img_neck] if x])
        PathologyInvestigation.objects.create(
            patient=p1, phase_tag=ph_base, path_date=today - timedelta(days=185), specimen=spec_bx,
            path_type=ptype_hp, histology=scc, grade=g2, impression='Moderately differentiated SCC.', entered_by='demo_seed',
        )
        m1 = MolecularInvestigation.objects.create(patient=p1, phase_tag=ph_base, test_date=today - timedelta(days=184), molecular_type=mol_ihc, impression='PD-L1 CPS 15.', entered_by='demo_seed')
        if mk_pdl1:
            MolecularResult.objects.create(molecular=m1, marker=mk_pdl1, result_value='Positive', result_numeric=15)
        BloodInvestigation.objects.create(patient=p1, phase_tag=ph_base, test_date=today - timedelta(days=184), hb=12.4, tc=7800, platelet=2.4, serum_creatinine=0.9, tsh=2.1, entered_by='demo_seed')
        EchocardiogramInvestigation.objects.create(patient=p1, phase_tag=ph_base, echo_date=today - timedelta(days=183), ejection_fraction=60, findings='Normal LV systolic function.', entered_by='demo_seed')

        _add_mdt(p1, e1, ph_base, pur_base, today - timedelta(days=180), 'Approved',
                 '54M cT4aN2bM0 R buccal mucosa SCC, borderline resectability.',
                 'Reviewed CT; masticator space abutment noted. Team favours neoadjuvant TPF x 3 cycles.',
                 'Proceed to NACT (TPF x 3 cycles) followed by reassessment CT and MDT.',
                 'Start NACT; repeat imaging and clinical exam after 3 cycles.')

        n1 = NASTCourse.objects.create(
            patient=p1, course_number=1, regimen=reg_tpf,
            start_date=today - timedelta(days=172), end_date=today - timedelta(days=125),
            cycles_planned=3, cycles_delivered=3, status='COMPLETED', response_status=resp_pr,
            response_notes='Good partial clinical and radiological response.', entered_by='demo_seed',
        )
        for cn in range(1, 4):
            cyc = NASTCycle.objects.create(course=n1, cycle_number=cn, cycle_date=today - timedelta(days=172 - (cn-1)*21), toxicity_notes='Grade 1 mucositis')
            for ag, dose in [(ag_doc, 75), (ag_cis, 75), (ag_5fu, 750)]:
                if ag:
                    NASTDrug.objects.create(cycle=cyc, agent=ag, dose=dose, dose_unit=unit_mgm2, route=route_iv)

        e1p = Encounter.objects.create(
            patient=p1, encounter_type=et_pn, phase_tag=ph_pn, encounter_date=today - timedelta(days=118),
            mouth_opening_mm=30, trismus=False, number_of_lesions=1, neck_nodes_present=True, neck_node_levels='Right II', neck_node_largest_mm=12,
            overall_response='PR', response_notes='~55% reduction in primary lesion.',
            examination_findings='Residual indurated ulcer right buccal mucosa, improved mouth opening.',
            autopopulated_from_clinical_id=e1.clinical_id, entered_by='demo_seed',
        )
        ClinicalLesion.objects.create(encounter=e1p, lesion_number=1, site='Right Buccal Mucosa', laterality='Right', size_ap_mm=20, size_ll_mm=14, size_thickness_mm=8)
        _add_svgs(e1p, ['OC_BM_A_Rt', 'OC_BM_P_Rt'])
        ImagingInvestigation.objects.create(
            patient=p1, phase_tag=ph_pn, encounter=e1p, imaging_date=today - timedelta(days=117),
            imaging_type=ct_scan, largest_lesion_mm='21 x 15 x 8 mm', nodal_summary='Right II 12mm',
            impression='Partial response post 3 cycles TPF; now clearly resectable.', entered_by='demo_seed',
        )
        _add_mdt(p1, e1p, ph_pn, pur_pn, today - timedelta(days=114), 'Approved',
                 'Post-NAST PR (cT2N1). Now clearly resectable.',
                 'Clear fat plane from pterygoids. Plan composite resection + reconstruction.',
                 'Proceed to Right Composite Resection + Hemimandibulectomy + MND + PMMC reconstruction.',
                 'Schedule OT; plan adjuvant RT based on final histopathology.')

        sg1 = SurgeryRecord.objects.create(
            patient=p1, phase_tag=ph_po, surgery_date=today - timedelta(days=100),
            procedure_name='WLE Right Buccal Mucosa + Hemimandibulectomy + MND + PMMC Flap',
            surgical_intent='Post-NAST', reconstruction='PMMC Flap',
            neck_dissection_performed=True, neck_dissection_type='Right MND Type II', neck_levels_dissected='I-V',
            doi_mm=12, margin_status='Negative (R0)', closest_margin_mm=7,
            pni=True, lvi=False, ene=False, bone_invasion=False,
            nodes_examined=28, nodes_positive=2, nodal_status='Positive without ENE',
            path_t='ypT2', path_n='ypN2b', pathology_notes='R0 margins, PNI present, no ENE.', entered_by='demo_seed',
        )
        _add_photo(p1, 'surgery', sg1.surgery_id, 'intraop', 'Resection Specimen & PMMC Reconstruction', 'demo1_surg.png', (20, 70, 55), (16, 185, 129))

        eb1 = EBRTCourse.objects.create(
            patient=p1, course_number=1, intent=int_adj, technique=tech_imrt,
            treatment_centre=centre, rt_machine=linac1,
            sim_date=today - timedelta(days=75), start_date=today - timedelta(days=68), end_date=today - timedelta(days=26),
            planned_dose_gy=60, delivered_dose_gy=60, dose_per_fraction_gy=2.0,
            fractions_planned=30, fractions_delivered=30, concurrent_chemo_given=False,
            status='COMPLETED', notes='Adjuvant IMRT post NACT + Surgery (PNI+, N2b).', entered_by='demo_seed',
        )
        if site_bed:
            EBRTCourseSite.objects.create(ebrt_course=eb1, site=site_bed, dose_gy=60, fractions=30)
        for wk, muc, derm, wt in [(1, 0, 0, 63.5), (3, 2, 1, 61.8), (5, 2, 2, 60.2)]:
            WeeklyRTFollowUp.objects.create(
                patient=p1, ebrt_course=eb1, week_number=wk, visit_date=today - timedelta(days=68 - wk*7),
                fractions_delivered=wk*5, dose_delivered_gy=wk*10, weight_kg=wt,
                mucositis_grade=muc, dermatitis_grade=derm, dysphagia_grade=muc, pain_grade=min(muc, 2),
                xerostomia_grade=1 if wk >= 3 else 0, voice_grade=0, feeding_tube='None', entered_by='demo_seed',
            )
        FollowUpStatus.objects.create(
            patient=p1, follow_up_date=today - timedelta(days=5), next_follow_up_date=today + timedelta(days=85),
            contact_type=ct_inperson, vital_status='Alive', disease_status=ds_ned,
            swallowing_status='Soft solids oral', speech_voice_status='Good', notes='Doing well post adjuvant RT.', entered_by='demo_seed',
        )

        # =====================================================================
        # 2. Surgery -> Adjuvant CRT
        # =====================================================================
        _reset('DEMO-HNN-002')
        p2 = Patient.objects.create(
            mr_no='DEMO-HNN-002', pt_name='Sunita Devi (Demo)', sex='Female',
            date_of_birth=date(1979, 9, 10), date_of_registration=today - timedelta(days=120),
            phone='9845000002', address='Indiranagar, Bengaluru', state=ka, district=blr,
            primary_consultant=c_hnn, entered_by='demo_seed',
            notes='Pathway 2: Surgery -> Adjuvant CRT',
        )
        p2.consultants.set([c for c in [c_hnn, c_rad, c_med] if c])
        Diagnosis.objects.create(
            patient=p2, date_of_diagnosis=today - timedelta(days=118),
            primary_site=PrimarySite.objects.filter(site__icontains='Oral Tongue').first(),
            histology=scc, grade=g2, basis=basis_bx, staging_system=ajcc,
            t_status='T3', n_status='N2b', m_status='M0', stage_text='IVA',
            laterality='Left', is_current=True, entered_by='demo_seed',
        )
        e2 = Encounter.objects.create(
            patient=p2, encounter_type=et_base, phase_tag=ph_base, encounter_date=today - timedelta(days=118),
            height=158, weight=54, ecog=ecog0, mouth_opening_mm=38, number_of_lesions=1,
            neck_nodes_present=True, neck_node_levels='Left II', neck_node_largest_mm=20,
            examination_findings='Infiltrative ulcer on left lateral border of oral tongue.', entered_by='demo_seed',
        )
        ClinicalLesion.objects.create(encounter=e2, lesion_number=1, site='Left Lateral Border Oral Tongue', laterality='Left', size_ap_mm=38, size_ll_mm=24, size_thickness_mm=14)
        _add_svgs(e2, ['OC_TONG_L_M_Lt', 'OC_TONG_M_M_Lt', 'OC_TONG_V_UP_Lt'])
        _add_mdt(p2, e2, ph_base, pur_base, today - timedelta(days=112), 'Approved',
                 '47F cT3N2bM0 Left Oral Tongue SCC.', 'Upfront surgery recommended.',
                 'Left partial glossectomy + Left MND + FRAFF reconstruction.', 'Review in post-op MDT.')
        sg2 = SurgeryRecord.objects.create(
            patient=p2, phase_tag=ph_po, surgery_date=today - timedelta(days=102),
            procedure_name='Left Partial Glossectomy + Left MND + FRAFF',
            surgical_intent='Primary', reconstruction='Free Radial Forearm Flap',
            neck_dissection_performed=True, neck_dissection_type='Left MND', neck_levels_dissected='I-V',
            doi_mm=14, margin_status='Close (<5mm)', closest_margin_mm=2.0,
            pni=True, lvi=True, ene=True, nodes_examined=32, nodes_positive=3,
            nodal_status='Positive with ENE', path_t='pT3', path_n='pN3b', entered_by='demo_seed',
        )
        _add_photo(p2, 'surgery', sg2.surgery_id, 'intraop', 'Post-Glossectomy FRAFF Flap', 'demo2_surg.png', (40, 50, 90), (245, 158, 11))
        _add_mdt(p2, e2, ph_po, pur_po, today - timedelta(days=88), 'Approved',
                 'Post-op pT3N3b (ENE+, close margin 2mm, PNI+, LVI+).',
                 'High-risk adverse features mandate concurrent chemoradiation.',
                 'Adjuvant CRT: 66 Gy / 33# VMAT + weekly Cisplatin 40 mg/m².', 'Start RT within 6 weeks of surgery.')
        eb2 = EBRTCourse.objects.create(
            patient=p2, course_number=1, intent=int_adj, technique=tech_vmat,
            treatment_centre=centre, rt_machine=linac2,
            sim_date=today - timedelta(days=70), start_date=today - timedelta(days=62), end_date=today - timedelta(days=16),
            planned_dose_gy=66, delivered_dose_gy=66, dose_per_fraction_gy=2.0,
            fractions_planned=33, fractions_delivered=33, concurrent_chemo_given=True,
            status='COMPLETED', notes='Adjuvant concurrent CRT (ENE+, close margin).', entered_by='demo_seed',
        )
        cc2 = ConcurrentChemoCourse.objects.create(
            patient=p2, ebrt_course=eb2, regimen=reg_wcis,
            start_date=today - timedelta(days=62), end_date=today - timedelta(days=20),
            cycles_planned=6, cycles_delivered=6, status='COMPLETED', entered_by='demo_seed',
        )
        for cn in range(1, 7):
            cyc = ConcurrentChemoCycle.objects.create(course=cc2, cycle_number=cn, cycle_date=today - timedelta(days=62 - (cn-1)*7))
            if ag_cis:
                ConcurrentChemoDrug.objects.create(cycle=cyc, agent=ag_cis, dose=40, dose_unit=unit_mgm2, route=route_iv)
        for wk, muc, derm, tube in [(2, 1, 1, 'None'), (4, 3, 2, 'NG'), (6, 3, 2, 'NG')]:
            wf = WeeklyRTFollowUp.objects.create(
                patient=p2, ebrt_course=eb2, week_number=wk, visit_date=today - timedelta(days=62 - wk*7),
                fractions_delivered=wk*5, dose_delivered_gy=wk*10, weight_kg=54 - wk*0.8,
                mucositis_grade=muc, dermatitis_grade=derm, dysphagia_grade=muc, pain_grade=2,
                xerostomia_grade=2 if wk >= 4 else 1, voice_grade=1, feeding_tube=tube, entered_by='demo_seed',
            )
            if wk == 4:
                _add_photo(p2, 'weekly_rt', wf.weekly_id, 'toxicity', 'Week 4 Grade 3 Mucositis / Skin Reaction', 'demo2_wk4.png', (100, 40, 40), (249, 115, 22))
        FollowUpStatus.objects.create(
            patient=p2, follow_up_date=today - timedelta(days=2), next_follow_up_date=today + timedelta(days=60),
            contact_type=ct_inperson, vital_status='Alive', disease_status=ds_ned, entered_by='demo_seed',
        )

        # =====================================================================
        # 3. Brachy -> EBRT
        # =====================================================================
        _reset('DEMO-HNN-003')
        p3 = Patient.objects.create(
            mr_no='DEMO-HNN-003', pt_name='Abdul Rahman (Demo)', sex='Male',
            date_of_birth=date(1965, 1, 22), date_of_registration=today - timedelta(days=95),
            phone='9845000003', address='Bannimantap, Mysuru', state=ka, district=mys,
            primary_consultant=c_rad, entered_by='demo_seed',
            notes='Pathway 3: Brachytherapy -> EBRT',
        )
        p3.consultants.set([c for c in [c_rad, c_hnn] if c])
        Diagnosis.objects.create(
            patient=p3, date_of_diagnosis=today - timedelta(days=92),
            primary_site=PrimarySite.objects.filter(site__icontains='Oral Tongue').first(),
            histology=scc, grade=g1, basis=basis_bx, staging_system=ajcc,
            t_status='T2', n_status='N0', m_status='M0', stage_text='II',
            laterality='Right', is_current=True, entered_by='demo_seed',
        )
        e3 = Encounter.objects.create(
            patient=p3, encounter_type=et_base, phase_tag=ph_base, encounter_date=today - timedelta(days=92),
            mouth_opening_mm=40, number_of_lesions=1, neck_nodes_present=False,
            examination_findings='Exophytic right anterior oral tongue lesion, well suited for interstitial brachy.', entered_by='demo_seed',
        )
        ClinicalLesion.objects.create(encounter=e3, lesion_number=1, site='Right Anterior Oral Tongue', laterality='Right', size_ap_mm=26, size_ll_mm=18, size_thickness_mm=9)
        _add_svgs(e3, ['OC_TONG_R_M_Rt', 'OC_TONG_TIP_Rt', 'OC_TONG_V_UP_Rt'])
        _add_mdt(p3, e3, ph_base, pur_base, today - timedelta(days=86), 'Approved',
                 '61M cT2N0M0 Right Oral Tongue SCC seeking organ preservation.',
                 'Suitable for interstitial HDR brachytherapy first followed by elective neck/primary EBRT.',
                 'Brachytherapy (2 planes, 21 Gy/7#) -> EBRT (46 Gy/23# IMRT).', 'Plan brachy insertion next week.')
        br3 = BrachyCourse.objects.create(
            patient=p3, course_number=1, timing_relative_to_ebrt='BEFORE_EBRT',
            site='Right Oral Tongue', technique='Interstitial HDR',
            number_of_planes=2, dose_prescribed_gy=21, dose_per_fraction_gy=3.0,
            fractions_planned=7, fractions_delivered=7,
            start_date=today - timedelta(days=76), end_date=today - timedelta(days=72),
            status='COMPLETED', notes='Delivered BEFORE EBRT for organ preservation.', entered_by='demo_seed',
        )
        _add_photo(p3, 'brachy', br3.brachy_course_id, 'clinical', '2-Plane Interstitial Catheters (Clinical)', 'demo3_br_clin.png', (30, 64, 110), (239, 68, 68))
        _add_photo(p3, 'brachy', br3.brachy_course_id, 'plan', 'HDR 2-Plane Isodose Plan', 'demo3_br_plan.png', (15, 23, 42), (34, 197, 94))
        eb3 = EBRTCourse.objects.create(
            patient=p3, course_number=1, intent=int_def, technique=tech_imrt,
            treatment_centre=centre, rt_machine=linac1,
            sim_date=today - timedelta(days=60), start_date=today - timedelta(days=52), end_date=today - timedelta(days=20),
            planned_dose_gy=46, delivered_dose_gy=46, dose_per_fraction_gy=2.0,
            fractions_planned=23, fractions_delivered=23, status='COMPLETED',
            notes='Delivered AFTER brachytherapy.', entered_by='demo_seed',
        )
        br3.linked_ebrt = eb3
        br3.save(update_fields=['linked_ebrt'])
        if site_prim_bilat:
            EBRTCourseSite.objects.create(ebrt_course=eb3, site=site_prim_bilat, dose_gy=46, fractions=23)
        WeeklyRTFollowUp.objects.create(
            patient=p3, ebrt_course=eb3, week_number=2, visit_date=today - timedelta(days=38),
            fractions_delivered=10, dose_delivered_gy=20, weight_kg=68, mucositis_grade=1, dermatitis_grade=0,
            dysphagia_grade=1, pain_grade=1, xerostomia_grade=0, voice_grade=0, feeding_tube='None', entered_by='demo_seed',
        )
        FollowUpStatus.objects.create(
            patient=p3, follow_up_date=today - timedelta(days=4), next_follow_up_date=today + timedelta(days=80),
            contact_type=ct_inperson, vital_status='Alive', disease_status=ds_ned, entered_by='demo_seed',
        )

        # =====================================================================
        # 4. EBRT -> Brachy (plus 1 OPEN MDT to demonstrate the open-MDT lock!)
        # =====================================================================
        _reset('DEMO-HNN-004')
        p4 = Patient.objects.create(
            mr_no='DEMO-HNN-004', pt_name='Meenakshi Nair (Demo)', sex='Female',
            date_of_birth=date(1970, 11, 5), date_of_registration=today - timedelta(days=88),
            phone='9845000004', address='Koramangala, Bengaluru', state=ka, district=blr,
            primary_consultant=c_rad, entered_by='demo_seed',
            notes='Pathway 4: EBRT -> Brachytherapy',
        )
        p4.consultants.set([c for c in [c_rad, c_med, c_hnn] if c])
        Diagnosis.objects.create(
            patient=p4, date_of_diagnosis=today - timedelta(days=86),
            primary_site=PrimarySite.objects.filter(site__icontains='Base of Tongue').first(),
            histology=scc, grade=g2, basis=basis_bx, staging_system=ajcc,
            t_status='T3', n_status='N1', m_status='M0', stage_text='III',
            laterality='Left', p16_status='Negative', hpv_status='Negative', is_current=True, entered_by='demo_seed',
        )
        e4 = Encounter.objects.create(
            patient=p4, encounter_type=et_base, phase_tag=ph_base, encounter_date=today - timedelta(days=86),
            mouth_opening_mm=36, number_of_lesions=1, neck_nodes_present=True, neck_node_levels='Left II', neck_node_largest_mm=18,
            idl_findings='IDL shows ulcerative growth involving left base of tongue extending to vallecula.',
            examination_findings='BOT lesion confirmed on IDL; vocal cords mobile.', entered_by='demo_seed',
        )
        ClinicalLesion.objects.create(encounter=e4, lesion_number=1, site='Left Base of Tongue', laterality='Left', size_ap_mm=34, size_ll_mm=28, size_thickness_mm=15)
        _add_svgs(e4, ['IDL_BOT_LAT_Lt', 'IDL_BOT_MED_Lt', 'IDL_VAL_Lt'])
        m4_mol = MolecularInvestigation.objects.create(patient=p4, phase_tag=ph_base, test_date=today - timedelta(days=84), molecular_type=mol_ihc, impression='p16 Negative.', entered_by='demo_seed')
        if mk_p16:
            MolecularResult.objects.create(molecular=m4_mol, marker=mk_p16, result_value='Negative')
        ImagingInvestigation.objects.create(
            patient=p4, phase_tag=ph_base, encounter=e4, imaging_date=today - timedelta(days=85),
            imaging_type=mri_scan, largest_lesion_mm='35 x 27 x 15 mm', nodal_summary='Left II 18mm',
            impression='T3N1 left base of tongue carcinoma.', entered_by='demo_seed',
        )
        _add_mdt(p4, e4, ph_base, pur_base, today - timedelta(days=80), 'Approved',
                 '56F cT3N1M0 p16-negative Left BOT SCC.', 'Definitive EBRT followed by interstitial HDR boost.',
                 'EBRT 50 Gy/25# VMAT -> Interstitial HDR Brachy boost (3 planes, 24 Gy/8#).', 'Proceed with EBRT planning.')
        eb4 = EBRTCourse.objects.create(
            patient=p4, course_number=1, intent=int_def, technique=tech_vmat,
            treatment_centre=centre, rt_machine=linac2,
            sim_date=today - timedelta(days=70), start_date=today - timedelta(days=64), end_date=today - timedelta(days=30),
            planned_dose_gy=50, delivered_dose_gy=50, dose_per_fraction_gy=2.0,
            fractions_planned=25, fractions_delivered=25, status='COMPLETED', entered_by='demo_seed',
        )
        br4 = BrachyCourse.objects.create(
            patient=p4, course_number=1, linked_ebrt=eb4, timing_relative_to_ebrt='AFTER_EBRT',
            site='Left Base of Tongue', technique='Interstitial HDR Boost',
            number_of_planes=3, dose_prescribed_gy=24, dose_per_fraction_gy=3.0,
            fractions_planned=8, fractions_delivered=8,
            start_date=today - timedelta(days=18), end_date=today - timedelta(days=13),
            status='COMPLETED', notes='Boost delivered AFTER EBRT using 3-plane implant.', entered_by='demo_seed',
        )
        _add_photo(p4, 'brachy', br4.brachy_course_id, 'clinical', '3-Plane BOT Implant (Clinical)', 'demo4_br_clin.png', (40, 40, 90), (239, 68, 68))
        _add_photo(p4, 'brachy', br4.brachy_course_id, 'plan', '3-Plane HDR Boost Isodose Plan', 'demo4_br_plan.png', (15, 23, 42), (56, 189, 248))
        _add_mdt(p4, e4, ph_fu, pur_fu, today + timedelta(days=3), 'Scheduled',
                 'Post EBRT + Brachy response review (OPEN MDT example).', '', '', '')

        # =====================================================================
        # 5. Surgery -> Brachy
        # =====================================================================
        _reset('DEMO-HNN-005')
        p5 = Patient.objects.create(
            mr_no='DEMO-HNN-005', pt_name='Vikram Shetty (Demo)', sex='Male',
            date_of_birth=date(1981, 7, 14), date_of_registration=today - timedelta(days=75),
            phone='9845000005', address='Malleshwaram, Bengaluru', state=ka, district=blr,
            primary_consultant=c_hnn, entered_by='demo_seed',
            notes='Pathway 5: Surgery -> Brachytherapy',
        )
        p5.consultants.set([c for c in [c_hnn, c_rad] if c])
        Diagnosis.objects.create(
            patient=p5, date_of_diagnosis=today - timedelta(days=73),
            primary_site=PrimarySite.objects.filter(site__icontains='Lip').first(),
            histology=scc, grade=g1, basis=basis_bx, staging_system=ajcc,
            t_status='T2', n_status='N0', m_status='M0', stage_text='II',
            laterality='Left', is_current=True, entered_by='demo_seed',
        )
        e5 = Encounter.objects.create(
            patient=p5, encounter_type=et_base, phase_tag=ph_base, encounter_date=today - timedelta(days=73),
            mouth_opening_mm=42, number_of_lesions=1, neck_nodes_present=False,
            examination_findings='Well-circumscribed left lower lip/angle of mouth ulcer.', entered_by='demo_seed',
        )
        ClinicalLesion.objects.create(encounter=e5, lesion_number=1, site='Left Lower Lip / Angle of Mouth', laterality='Left', size_ap_mm=24, size_ll_mm=15, size_thickness_mm=8)
        _add_svgs(e5, ['LIP_L_Lt', 'OC_AOM_Lt'])
        _add_mdt(p5, e5, ph_base, pur_base, today - timedelta(days=68), 'Approved',
                 '45M cT2N0M0 Left lower lip SCC.', 'Proceed to WLE with primary closure.',
                 'WLE Left lower lip; decide adjuvant brachytherapy based on margins.', 'Review post-op histology.')
        SurgeryRecord.objects.create(
            patient=p5, phase_tag=ph_po, surgery_date=today - timedelta(days=60),
            procedure_name='WLE Left Lower Lip + Primary Closure',
            surgical_intent='Primary', reconstruction='Primary Closure',
            neck_dissection_performed=False, doi_mm=8, margin_status='Close (<5mm)', closest_margin_mm=2.5,
            pni=False, lvi=False, ene=False, nodes_examined=0, nodes_positive=0, nodal_status='Not Dissected (Nx)',
            path_t='pT2', path_n='pNx', entered_by='demo_seed',
        )
        _add_mdt(p5, e5, ph_po, pur_po, today - timedelta(days=48), 'Approved',
                 'Post-op close medial margin (2.5mm), DOI 8mm, no PNI/LVI.',
                 'Cosmetic preservation favoured with adjuvant interstitial brachytherapy alone.',
                 'Adjuvant Interstitial HDR Brachytherapy (1 plane, 36 Gy / 9#).', 'Plan surface/interstitial implant.')
        br5 = BrachyCourse.objects.create(
            patient=p5, course_number=1, timing_relative_to_ebrt='STANDALONE',
            site='Left Lower Lip / Tumour Bed', technique='Interstitial HDR (Single Plane)',
            number_of_planes=1, dose_prescribed_gy=36, dose_per_fraction_gy=4.0,
            fractions_planned=9, fractions_delivered=9,
            start_date=today - timedelta(days=34), end_date=today - timedelta(days=28),
            status='COMPLETED', notes='Standalone adjuvant brachytherapy post-surgery.', entered_by='demo_seed',
        )
        _add_photo(p5, 'brachy', br5.brachy_course_id, 'clinical', 'Single-Plane Lip Implant (Clinical)', 'demo5_br_clin.png', (30, 58, 95), (239, 68, 68))
        _add_photo(p5, 'brachy', br5.brachy_course_id, 'plan', 'Single-Plane HDR Dose Distribution', 'demo5_br_plan.png', (15, 23, 42), (168, 85, 247))
        FollowUpStatus.objects.create(
            patient=p5, follow_up_date=today - timedelta(days=3), next_follow_up_date=today + timedelta(days=90),
            contact_type=ct_inperson, vital_status='Alive', disease_status=ds_ned,
            notes='Excellent cosmesis, NED.', entered_by='demo_seed',
        )

        self.stdout.write(self.style.SUCCESS(
            "Seeded 5 demo patients successfully:\n"
            "  DEMO-HNN-001 (Rajesh Kumar)   : NACT -> Surgery -> Adjuvant RT (2 Approved MDTs)\n"
            "  DEMO-HNN-002 (Sunita Devi)    : Surgery -> Adjuvant CRT (2 Approved MDTs)\n"
            "  DEMO-HNN-003 (Abdul Rahman)   : Brachy -> EBRT (1 Approved MDT)\n"
            "  DEMO-HNN-004 (Meenakshi Nair) : EBRT -> Brachy (1 Approved + 1 Open/Scheduled MDT)\n"
            "  DEMO-HNN-005 (Vikram Shetty)  : Surgery -> Brachy (2 Approved MDTs)"
        ))
