import csv
import io
from datetime import datetime
from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from patients.models import Patient
from clinical.models import Encounter, ClinicalLesion, ClinicalSVGFinding, Diagnosis, SurgeryRecord
from investigations.models import BloodInvestigation, PathologyInvestigation, ImagingInvestigation, MolecularInvestigation, EchocardiogramInvestigation
from mdt.models import MDTConsensus
from radiotherapy.models import EBRTCourse, BrachyCourse, WeeklyRTFollowUp
from systemic.models import NASTCourse, ConcurrentChemoCourse, AdjuvantSASTCourse
from followup.models import FollowUpStatus


def _style_header(ws):
    fill = PatternFill(start_color="003366", end_color="003366", fill_type="solid")
    font = Font(color="FFFFFF", bold=True)
    for cell in ws[1]:
        cell.fill = fill
        cell.font = font


def export_cohort_excel():
    wb = Workbook()

    # 1. Patients
    ws = wb.active
    ws.title = "Patients"
    ws.append(['MR No', 'Patient Name', 'Sex', 'DOB', 'Age', 'Registration Date', 'Phone', 'District', 'State', 'Consultant', 'Current Diagnosis'])
    for p in Patient.objects.filter(soft_deleted=False).select_related('state', 'district', 'primary_consultant'):
        ws.append([
            p.mr_no, p.pt_name, p.sex, str(p.date_of_birth or ''), p.age or '',
            str(p.date_of_registration or ''), p.phone,
            p.district.district_name if p.district else '',
            p.state.state_name if p.state else '',
            p.primary_consultant.consultant_name if p.primary_consultant else '',
            p.diagnosis_display,
        ])
    _style_header(ws)

    # 2. Encounters & Lesions
    ws = wb.create_sheet("Clinical Encounters")
    ws.append(['MR No', 'Date', 'Type', 'Phase', 'ECOG', 'No. Lesions', 'Mouth Opening mm', 'Trismus', 'Neck Nodes', 'Overall Response', 'Notes'])
    for e in Encounter.objects.filter(soft_deleted=False).select_related('patient', 'encounter_type', 'phase_tag', 'ecog'):
        ws.append([
            e.patient_id, str(e.encounter_date),
            e.encounter_type.encounter_type_name if e.encounter_type else '',
            e.phase_tag.phase_name if e.phase_tag else '',
            e.ecog.score if e.ecog else '', e.number_of_lesions, e.mouth_opening_mm or '',
            e.trismus, e.neck_nodes_present, e.overall_response, e.examination_findings or '',
        ])
    _style_header(ws)

    ws = wb.create_sheet("Lesions")
    ws.append(['MR No', 'Encounter Date', 'Lesion #', 'Site', 'Laterality', 'AP (mm)', 'LL (mm)', 'Thickness (mm)', 'Notes'])
    for l in ClinicalLesion.objects.filter(soft_deleted=False).select_related('encounter'):
        ws.append([l.encounter.patient_id, str(l.encounter.encounter_date), l.lesion_number, l.site, l.laterality, l.size_ap_mm or '', l.size_ll_mm or '', l.size_thickness_mm or '', l.lesion_notes or ''])
    _style_header(ws)

    ws = wb.create_sheet("SVG Findings")
    ws.append(['MR No', 'Encounter Date', 'Diagram', 'RegionID', 'Structure', 'Side', 'Involvement', 'Lesion Type', 'Notes'])
    for s in ClinicalSVGFinding.objects.filter(soft_deleted=False).select_related('encounter', 'region'):
        ws.append([s.encounter.patient_id, str(s.encounter.encounter_date), s.region.get_diagram_key_display(), s.region.region_code, s.region.display_label, s.region.side or '', s.involvement_type or '', s.lesion_type or '', s.region_notes or ''])
    _style_header(ws)

    # 3. Diagnoses & Surgeries
    ws = wb.create_sheet("Diagnoses")
    ws.append(['MR No', 'Date', 'Primary Site', 'Histology', 'Grade', 'T', 'N', 'M', 'Stage', 'p16', 'HPV', 'ENE', 'Current'])
    for d in Diagnosis.objects.filter(soft_deleted=False).select_related('primary_site', 'histology', 'grade'):
        ws.append([d.patient_id, str(d.date_of_diagnosis), str(d.primary_site or ''), str(d.histology or ''), str(d.grade or ''), d.t_status or '', d.n_status or '', d.m_status or '', d.stage_text or '', d.p16_status, d.hpv_status, d.ene_clinical, d.is_current])
    _style_header(ws)

    ws = wb.create_sheet("Surgeries")
    ws.append(['MR No', 'Date', 'Procedure', 'Intent', 'Reconstruction', 'Neck Dissection', 'DOI mm', 'Margin', 'Closest mm', 'PNI', 'LVI', 'ENE', 'Nodes + / Examined'])
    for sg in SurgeryRecord.objects.filter(soft_deleted=False):
        ws.append([sg.patient_id, str(sg.surgery_date or ''), sg.procedure_name, sg.surgical_intent or '', sg.reconstruction or '', sg.neck_dissection_type or '', sg.doi_mm or '', sg.margin_status or '', sg.closest_margin_mm or '', sg.pni, sg.lvi, sg.ene, f"{sg.nodes_positive or 0}/{sg.nodes_examined or 0}"])
    _style_header(ws)

    # 4. MDT
    ws = wb.create_sheet("MDT Consensus")
    ws.append(['MDT ID', 'MR No', 'Planned Date', 'Conducted Date', 'Purpose', 'Phase', 'Status', 'Consensus', 'Not Done Reason', 'Approved By'])
    for m in MDTConsensus.objects.filter(soft_deleted=False).select_related('purpose', 'phase_tag'):
        ws.append([m.mdt_id, m.patient_id, str(m.date_mdt_planned or ''), str(m.date_mdt_conducted or ''), str(m.purpose or ''), str(m.phase_tag or ''), m.status, m.consensus or '', m.not_done_reason or '', m.approved_by or ''])
    _style_header(ws)

    # 5. RT & Weekly FU
    ws = wb.create_sheet("EBRT")
    ws.append(['MR No', 'Course #', 'Intent', 'Technique', 'Start', 'End', 'Planned Gy', 'Delivered Gy', 'Fx Delivered', 'Concurrent', 'Status'])
    for r in EBRTCourse.objects.filter(soft_deleted=False).select_related('intent', 'technique'):
        ws.append([r.patient_id, r.course_number, str(r.intent or ''), str(r.technique or ''), str(r.start_date or ''), str(r.end_date or ''), r.planned_dose_gy or '', r.delivered_dose_gy or '', r.fractions_delivered or '', r.concurrent_chemo_given, r.status])
    _style_header(ws)

    ws = wb.create_sheet("Brachytherapy")
    ws.append(['MR No', 'Course #', 'Timing vs EBRT', 'Site', 'Technique', 'Planes', 'Dose Gy', 'Fx Planned', 'Fx Delivered', 'Start', 'End', 'Status'])
    for b in BrachyCourse.objects.filter(soft_deleted=False):
        ws.append([b.patient_id, b.course_number, b.get_timing_relative_to_ebrt_display(), b.site or '', b.technique or '', b.number_of_planes, b.dose_prescribed_gy or '', b.fractions_planned or '', b.fractions_delivered or '', str(b.start_date or ''), str(b.end_date or ''), b.status])
    _style_header(ws)

    ws = wb.create_sheet("Weekly RT FU")
    ws.append(['MR No', 'Week #', 'Date', 'Fx', 'Dose Gy', 'Weight kg', 'Mucositis', 'Dermatitis', 'Dysphagia', 'Pain', 'Xerostomia', 'Voice', 'Feeding Tube', 'Gap Days'])
    for w in WeeklyRTFollowUp.objects.filter(soft_deleted=False):
        ws.append([w.patient_id, w.week_number, str(w.visit_date), w.fractions_delivered or '', w.dose_delivered_gy or '', w.weight_kg or '', w.mucositis_grade, w.dermatitis_grade, w.dysphagia_grade, w.pain_grade, w.xerostomia_grade, w.voice_grade, w.feeding_tube, w.gap_days or ''])
    _style_header(ws)

    # 6. Systemic
    ws = wb.create_sheet("Systemic Therapy")
    ws.append(['Type', 'MR No', 'Course #', 'Regimen', 'Start', 'End', 'Cycles Delivered/Planned', 'Status', 'Response'])
    for n in NASTCourse.objects.filter(soft_deleted=False).select_related('regimen', 'response_status'):
        ws.append(['NAST', n.patient_id, n.course_number, str(n.regimen or n.regimen_other or ''), str(n.start_date or ''), str(n.end_date or ''), f"{n.cycles_delivered or 0}/{n.cycles_planned or 0}", n.status, str(n.response_status or '')])
    for c in ConcurrentChemoCourse.objects.filter(soft_deleted=False).select_related('regimen'):
        ws.append(['Concurrent', c.patient_id, '', str(c.regimen or c.regimen_other or ''), str(c.start_date or ''), str(c.end_date or ''), f"{c.cycles_delivered or 0}/{c.cycles_planned or 0}", c.status, ''])
    for a in AdjuvantSASTCourse.objects.filter(soft_deleted=False).select_related('regimen', 'response_status'):
        ws.append(['Adjuvant SAST', a.patient_id, a.course_number, str(a.regimen or a.regimen_other or ''), str(a.start_date or ''), str(a.end_date or ''), f"{a.cycles_delivered or 0}/{a.cycles_planned or 0}", a.status, str(a.response_status or '')])
    _style_header(ws)

    # 7. Imaging (Simple) & Follow-Up
    ws = wb.create_sheet("Imaging")
    ws.append(['MR No', 'Date', 'Phase', 'Modality', 'Sites', 'Largest Lesion mm', 'Nodal Summary', 'Impression'])
    for im in ImagingInvestigation.objects.filter(soft_deleted=False).select_related('imaging_type', 'phase_tag'):
        ws.append([im.patient_id, str(im.imaging_date), str(im.phase_tag or ''), str(im.imaging_type or im.other_modality or ''), im.sites_display, im.largest_lesion_mm or '', im.nodal_summary or '', im.impression or ''])
    _style_header(ws)

    ws = wb.create_sheet("Follow-Up")
    ws.append(['MR No', 'Date', 'Vital Status', 'Disease Status', 'Recurrence', 'Date Recurrence', 'Local', 'Nodal', 'Distant', 'Next FU'])
    for fu in FollowUpStatus.objects.filter(soft_deleted=False).select_related('disease_status'):
        ws.append([fu.patient_id, str(fu.follow_up_date), fu.vital_status, str(fu.disease_status or ''), fu.recurrence_detected, str(fu.date_of_recurrence or ''), fu.recurrence_local, fu.recurrence_nodal, fu.recurrence_distant, str(fu.next_follow_up_date or '')])
    _style_header(ws)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    ts = datetime.now().strftime('%Y%m%d_%H%M')
    resp = HttpResponse(buf.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = f'attachment; filename="HnN_Oncology_Export_{ts}.xlsx"'
    return resp


def export_patients_csv():
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['MR_No', 'Patient_Name', 'Sex', 'DOB', 'Age', 'Registration_Date', 'Phone', 'District', 'State', 'Consultant', 'Diagnosis'])
    for p in Patient.objects.filter(soft_deleted=False).select_related('state', 'district', 'primary_consultant'):
        writer.writerow([
            p.mr_no, p.pt_name, p.sex, p.date_of_birth or '', p.age or '', p.date_of_registration or '',
            p.phone, p.district.district_name if p.district else '', p.state.state_name if p.state else '',
            p.primary_consultant.consultant_name if p.primary_consultant else '', p.diagnosis_display,
        ])
    ts = datetime.now().strftime('%Y%m%d_%H%M')
    resp = HttpResponse(buf.getvalue(), content_type='text/csv')
    resp['Content-Disposition'] = f'attachment; filename="HnN_Patients_{ts}.csv"'
    return resp
