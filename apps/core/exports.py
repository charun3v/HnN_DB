"""
Head & Neck Oncology Excel Export & Round-Trip Import Engine.
- Filename convention: dd_mm_yyyy_mm_hh_main_data.xlsx and dd_mm_yyyy_mm_hh_user_data.xlsx
- Supports From / To date filtering on Patient Registration Date.
- Exported files can be directly re-imported with duplicate checking.
"""
import io
from datetime import date, datetime
from django.http import HttpResponse
from django.utils import timezone
from django.contrib.auth.models import User
from django.db import transaction
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from core.models import State, District, Consultant, Department, Role, UserProfile, PhaseTag
from patients.models import Patient
from clinical.models import (
    Encounter, EncounterType, ClinicalLesion, ClinicalSVGFinding, SVGRegion,
    Diagnosis, PrimarySite, Histology, Grade, SurgeryRecord,
)
from investigations.models import ImagingInvestigation, ImagingType, ImagingSite
from mdt.models import MDTConsensus, DiscussionPurpose
from radiotherapy.models import EBRTCourse, EBRTIntent, EBRTTechnique, BrachyCourse, WeeklyRTFollowUp
from systemic.models import NASTCourse, ConcurrentChemoCourse, AdjuvantSASTCourse, ChemoRegimen, ResponseStatus
from followup.models import FollowUpStatus, DiseaseStatus


def build_export_filename(kind='main_data', ext='xlsx', dt=None):
    """Exact requested format: dd_mm_yyyy_mm_hh_<kind>.<ext>"""
    local_dt = timezone.localtime(dt or timezone.now())
    stamp = local_dt.strftime('%d_%m_%Y_%M_%H')
    return f"{stamp}_{kind}.{ext.lstrip('.')}"


def _style_header(ws):
    fill = PatternFill(start_color="003366", end_color="003366", fill_type="solid")
    font = Font(color="FFFFFF", bold=True)
    for cell in ws[1]:
        cell.fill = fill
        cell.font = font


def _parse_date(val):
    if not val:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = str(val).strip()[:10]
    for fmt in ('%Y-%m-%d', '%d-%m-%Y', '%d/%m/%Y'):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def _parse_float(val):
    if val in (None, ''):
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def _parse_int(val):
    if val in (None, ''):
        return None
    try:
        return int(float(val))
    except (ValueError, TypeError):
        return None


def _parse_bool(val):
    if isinstance(val, bool):
        return val
    if val is None:
        return False
    return str(val).strip().lower() in ('true', '1', 'yes', 'y')


def generate_main_data_excel_bytes(date_from=None, date_to=None):
    """Builds the Main Data workbook filtered by Patient.date_of_registration (if provided)."""
    pts_qs = Patient.objects.filter(soft_deleted=False).select_related(
        'state', 'district', 'primary_consultant'
    ).prefetch_related('consultants__department')
    d_from = _parse_date(date_from)
    d_to = _parse_date(date_to)
    if d_from:
        pts_qs = pts_qs.filter(date_of_registration__gte=d_from)
    if d_to:
        pts_qs = pts_qs.filter(date_of_registration__lte=d_to)
    pts = list(pts_qs)
    mr_nos = [p.mr_no for p in pts]

    wb = Workbook()

    # 1. Patients
    ws = wb.active
    ws.title = "Patients"
    ws.append([
        'MR No', 'Patient Name', 'Sex', 'DOB', 'DOB Estimated', 'Registration Date',
        'Phone', 'Alt Phone', 'Address', 'District', 'State', 'Pincode', 'Country',
        'Primary Consultant', 'Assigned Consultants', 'Notes',
    ])
    for p in pts:
        multi_names = "; ".join(c.consultant_name for c in p.consultants.all())
        ws.append([
            p.mr_no, p.pt_name, p.sex, str(p.date_of_birth or ''), p.dob_is_estimated,
            str(p.date_of_registration or ''), p.phone, p.phone_alternate or '',
            p.address or '', p.district.district_name if p.district else '',
            p.state.state_name if p.state else '', p.pincode or '', p.country or 'India',
            p.primary_consultant.consultant_name if p.primary_consultant else '',
            multi_names, p.notes or '',
        ])
    _style_header(ws)

    # 2. Clinical Encounters
    ws = wb.create_sheet("Clinical Encounters")
    ws.append(['MR No', 'Date', 'Type', 'Phase', 'No. Lesions', 'Mouth Opening mm', 'Trismus', 'Neck Nodes', 'Neck Levels', 'Overall Response', 'Notes'])
    for e in Encounter.objects.filter(patient_id__in=mr_nos, soft_deleted=False).select_related('encounter_type', 'phase_tag'):
        ws.append([
            e.patient_id, str(e.encounter_date),
            e.encounter_type.encounter_type_name if e.encounter_type else '',
            e.phase_tag.phase_name if e.phase_tag else '',
            e.number_of_lesions, e.mouth_opening_mm or '', e.trismus, e.neck_nodes_present,
            e.neck_node_levels or '', e.overall_response or '', e.examination_findings or '',
        ])
    _style_header(ws)

    # 3. Lesions
    ws = wb.create_sheet("Lesions")
    ws.append(['MR No', 'Encounter Date', 'Lesion #', 'Site', 'Laterality', 'AP (mm)', 'LL (mm)', 'Thickness (mm)', 'Notes'])
    for l in ClinicalLesion.objects.filter(encounter__patient_id__in=mr_nos, soft_deleted=False).select_related('encounter'):
        ws.append([
            l.encounter.patient_id, str(l.encounter.encounter_date), l.lesion_number,
            l.site, l.laterality, l.size_ap_mm or '', l.size_ll_mm or '', l.size_thickness_mm or '',
            l.lesion_notes or '',
        ])
    _style_header(ws)

    # 4. SVG Findings
    ws = wb.create_sheet("SVG Findings")
    ws.append(['MR No', 'Encounter Date', 'Diagram', 'RegionID', 'Structure', 'Side', 'Involvement', 'Notes'])
    for s in ClinicalSVGFinding.objects.filter(encounter__patient_id__in=mr_nos, soft_deleted=False).select_related('encounter', 'region'):
        ws.append([
            s.encounter.patient_id, str(s.encounter.encounter_date), s.region.diagram_key,
            s.region.region_code, s.region.display_label, s.region.side or '',
            s.involvement_type or '', s.region_notes or '',
        ])
    _style_header(ws)

    # 5. Diagnoses
    ws = wb.create_sheet("Diagnoses")
    ws.append(['MR No', 'Date', 'Primary Site', 'Histology', 'Grade', 'T', 'N', 'M', 'Stage', 'Laterality', 'p16', 'HPV', 'ENE', 'Current'])
    for d in Diagnosis.objects.filter(patient_id__in=mr_nos, soft_deleted=False).select_related('primary_site', 'histology', 'grade'):
        ws.append([
            d.patient_id, str(d.date_of_diagnosis), str(d.primary_site or ''), str(d.histology or ''),
            str(d.grade or ''), d.t_status or '', d.n_status or '', d.m_status or '',
            d.stage_text or '', d.laterality or '', d.p16_status, d.hpv_status, d.ene_clinical, d.is_current,
        ])
    _style_header(ws)

    # 6. Surgeries
    ws = wb.create_sheet("Surgeries")
    ws.append(['MR No', 'Date', 'Procedure', 'Intent', 'Reconstruction', 'Neck Dissection', 'Neck Levels', 'DOI mm', 'Margin', 'Closest mm', 'PNI', 'LVI', 'ENE', 'Nodes Positive', 'Nodes Examined'])
    for sg in SurgeryRecord.objects.filter(patient_id__in=mr_nos, soft_deleted=False):
        ws.append([
            sg.patient_id, str(sg.surgery_date or ''), sg.procedure_name, sg.surgical_intent or '',
            sg.reconstruction or '', sg.neck_dissection_type or '', sg.neck_levels_dissected or '',
            sg.doi_mm or '', sg.margin_status or '', sg.closest_margin_mm or '',
            sg.pni, sg.lvi, sg.ene, sg.nodes_positive or '', sg.nodes_examined or '',
        ])
    _style_header(ws)

    # 7. MDT Consensus
    ws = wb.create_sheet("MDT Consensus")
    ws.append(['MDT ID', 'MR No', 'Planned Date', 'Conducted Date', 'Purpose', 'Phase', 'Status', 'Case Summary', 'Discussion', 'Consensus', 'Follow-up Actions', 'Not Done Reason', 'Approved By'])
    for m in MDTConsensus.objects.filter(patient_id__in=mr_nos, soft_deleted=False).select_related('purpose', 'phase_tag'):
        ws.append([
            m.mdt_id, m.patient_id, str(m.date_mdt_planned or ''), str(m.date_mdt_conducted or ''),
            str(m.purpose or ''), str(m.phase_tag or ''), m.status, m.clinical_summary or '',
            m.mdt_discussion or '', m.consensus or '', m.followup_actions or '',
            m.not_done_reason or '', m.approved_by or '',
        ])
    _style_header(ws)

    # 8. EBRT
    ws = wb.create_sheet("EBRT")
    ws.append(['MR No', 'Course #', 'Intent', 'Technique', 'Sim Date', 'Start', 'End', 'Planned Gy', 'Delivered Gy', 'Fx Planned', 'Fx Delivered', 'Concurrent', 'Status', 'Notes'])
    for r in EBRTCourse.objects.filter(patient_id__in=mr_nos, soft_deleted=False).select_related('intent', 'technique'):
        ws.append([
            r.patient_id, r.course_number, str(r.intent or ''), str(r.technique or ''),
            str(r.sim_date or ''), str(r.start_date or ''), str(r.end_date or ''),
            r.planned_dose_gy or '', r.delivered_dose_gy or '', r.fractions_planned or '',
            r.fractions_delivered or '', r.concurrent_chemo_given, r.status, r.notes or '',
        ])
    _style_header(ws)

    # 9. Brachytherapy
    ws = wb.create_sheet("Brachytherapy")
    ws.append(['MR No', 'Course #', 'Timing vs EBRT', 'Site', 'Technique', 'Planes', 'Dose Gy', 'Fx Planned', 'Fx Delivered', 'Start', 'End', 'Status', 'Notes'])
    for b in BrachyCourse.objects.filter(patient_id__in=mr_nos, soft_deleted=False):
        ws.append([
            b.patient_id, b.course_number, b.timing_relative_to_ebrt, b.site or '',
            b.technique or '', b.number_of_planes, b.dose_prescribed_gy or '',
            b.fractions_planned or '', b.fractions_delivered or '', str(b.start_date or ''),
            str(b.end_date or ''), b.status, b.notes or '',
        ])
    _style_header(ws)

    # 10. Weekly RT FU
    ws = wb.create_sheet("Weekly RT FU")
    ws.append(['MR No', 'Week #', 'Date', 'Fx', 'Dose Gy', 'Weight kg', 'Mucositis', 'Dermatitis', 'Dysphagia', 'Pain', 'Xerostomia', 'Voice', 'Feeding Tube', 'Interruption', 'Gap Days', 'Notes'])
    for w in WeeklyRTFollowUp.objects.filter(patient_id__in=mr_nos, soft_deleted=False):
        ws.append([
            w.patient_id, w.week_number, str(w.visit_date), w.fractions_delivered or '',
            w.dose_delivered_gy or '', w.weight_kg or '', w.mucositis_grade, w.dermatitis_grade,
            w.dysphagia_grade, w.pain_grade, w.xerostomia_grade, w.voice_grade,
            w.feeding_tube, w.treatment_interruption, w.gap_days or '', w.notes or '',
        ])
    _style_header(ws)

    # 11. Systemic Therapy
    ws = wb.create_sheet("Systemic Therapy")
    ws.append(['Type', 'MR No', 'Course #', 'Regimen', 'Start', 'End', 'Cycles Planned', 'Cycles Delivered', 'Status', 'Response', 'Notes'])
    for n in NASTCourse.objects.filter(patient_id__in=mr_nos, soft_deleted=False).select_related('regimen', 'response_status'):
        ws.append(['NAST', n.patient_id, n.course_number, str(n.regimen or n.regimen_other or ''), str(n.start_date or ''), str(n.end_date or ''), n.cycles_planned or '', n.cycles_delivered or '', n.status, str(n.response_status or ''), n.notes or ''])
    for c in ConcurrentChemoCourse.objects.filter(patient_id__in=mr_nos, soft_deleted=False).select_related('regimen'):
        ws.append(['Concurrent', c.patient_id, 1, str(c.regimen or c.regimen_other or ''), str(c.start_date or ''), str(c.end_date or ''), c.cycles_planned or '', c.cycles_delivered or '', c.status, '', c.notes or ''])
    for a in AdjuvantSASTCourse.objects.filter(patient_id__in=mr_nos, soft_deleted=False).select_related('regimen', 'response_status'):
        ws.append(['Adjuvant SAST', a.patient_id, a.course_number, str(a.regimen or a.regimen_other or ''), str(a.start_date or ''), str(a.end_date or ''), a.cycles_planned or '', a.cycles_delivered or '', a.status, str(a.response_status or ''), a.notes or ''])
    _style_header(ws)

    # 12. Imaging
    ws = wb.create_sheet("Imaging")
    ws.append(['MR No', 'Date', 'Phase', 'Modality', 'Sites', 'Largest Lesion mm', 'Nodal Summary', 'Details', 'Impression'])
    for im in ImagingInvestigation.objects.filter(patient_id__in=mr_nos, soft_deleted=False).select_related('imaging_type', 'phase_tag'):
        ws.append([im.patient_id, str(im.imaging_date), str(im.phase_tag or ''), str(im.imaging_type or im.other_modality or ''), im.sites_display, im.largest_lesion_mm or '', im.nodal_summary or '', im.details or '', im.impression or ''])
    _style_header(ws)

    # 13. Follow-Up
    ws = wb.create_sheet("Follow-Up")
    ws.append(['MR No', 'Date', 'Vital Status', 'Disease Status', 'Recurrence', 'Date Recurrence', 'Local', 'Nodal', 'Distant', 'Next FU', 'Notes'])
    for fu in FollowUpStatus.objects.filter(patient_id__in=mr_nos, soft_deleted=False).select_related('disease_status'):
        ws.append([fu.patient_id, str(fu.follow_up_date), fu.vital_status, str(fu.disease_status or ''), fu.recurrence_detected, str(fu.date_of_recurrence or ''), fu.recurrence_local, fu.recurrence_nodal, fu.recurrence_distant, str(fu.next_follow_up_date or ''), fu.notes or ''])
    _style_header(ws)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_user_data_excel_bytes():
    """Builds the User Data backup/export Excel workbook."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Users"
    ws.append([
        'Username', 'Prefix', 'First Name', 'Last Name', 'Email',
        'Department', 'Role', 'Designation', 'Is Active', 'Is Approved',
        'Is Staff', 'Is Superuser', 'Password Hash',
    ])
    for u in User.objects.select_related('profile', 'profile__department', 'profile__role').order_by('username'):
        prof = getattr(u, 'profile', None)
        ws.append([
            u.username,
            prof.prefix if prof else 'Dr.',
            u.first_name, u.last_name, u.email,
            prof.department.name if (prof and prof.department) else '',
            prof.role.role_name if (prof and prof.role) else '',
            prof.designation if prof else '',
            u.is_active,
            prof.is_approved if prof else True,
            u.is_staff, u.is_superuser,
            u.password,
        ])
    _style_header(ws)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_main_data_response(date_from=None, date_to=None):
    data = generate_main_data_excel_bytes(date_from=date_from, date_to=date_to)
    fname = build_export_filename('main_data', 'xlsx')
    resp = HttpResponse(data, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp, fname


def export_user_data_response():
    data = generate_user_data_excel_bytes()
    fname = build_export_filename('user_data', 'xlsx')
    resp = HttpResponse(data, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp, fname


def _sheet_rows(wb, name):
    if name not in wb.sheetnames:
        return []
    ws = wb[name]
    rows = list(ws.iter_rows(values_only=True))
    if len(rows) < 2:
        return []
    headers = [str(h or '').strip() for h in rows[0]]
    result = []
    for r in rows[1:]:
        if all(c in (None, '') for c in r):
            continue
        result.append({headers[i]: r[i] for i in range(min(len(headers), len(r)))})
    return result


def import_main_data_excel(file_obj, username='import'):
    """
    Imports an exported Main Data .xlsx directly back into the database,
    checking for duplicates on every sheet.
    Returns summary dict: {created: {...}, skipped: {...}, errors: [...]}.
    """
    wb = load_workbook(file_obj, data_only=True)
    created = {}
    skipped = {}
    errors = []

    def _inc(bucket, key):
        bucket[key] = bucket.get(key, 0) + 1

    with transaction.atomic():
        # 1. Patients
        for r in _sheet_rows(wb, 'Patients'):
            try:
                mr = str(r.get('MR No') or '').strip()
                if not mr:
                    continue
                if Patient.objects.filter(mr_no=mr).exists():
                    _inc(skipped, 'Patients')
                    continue
                state = State.objects.filter(state_name__iexact=str(r.get('State') or '').strip()).first() if r.get('State') else None
                district = District.objects.filter(district_name__iexact=str(r.get('District') or '').strip()).first() if r.get('District') else None
                prim_c = Consultant.objects.filter(consultant_name__iexact=str(r.get('Primary Consultant') or '').strip()).first() if r.get('Primary Consultant') else None
                pt = Patient.objects.create(
                    mr_no=mr,
                    pt_name=str(r.get('Patient Name') or mr).strip(),
                    sex=str(r.get('Sex') or 'Male').strip(),
                    date_of_birth=_parse_date(r.get('DOB')),
                    dob_is_estimated=_parse_bool(r.get('DOB Estimated')),
                    date_of_registration=_parse_date(r.get('Registration Date')) or date.today(),
                    phone=str(r.get('Phone') or 'NA').strip(),
                    phone_alternate=str(r.get('Alt Phone') or '').strip() or None,
                    address=str(r.get('Address') or '').strip() or None,
                    state=state, district=district,
                    pincode=str(r.get('Pincode') or '').strip() or None,
                    country=str(r.get('Country') or 'India').strip(),
                    primary_consultant=prim_c,
                    notes=str(r.get('Notes') or '').strip() or None,
                    entered_by=username,
                )
                multi = str(r.get('Assigned Consultants') or '').strip()
                if multi:
                    for nm in [x.strip() for x in multi.split(';') if x.strip()]:
                        cobj = Consultant.objects.filter(consultant_name__iexact=nm).first()
                        if cobj:
                            pt.consultants.add(cobj)
                _inc(created, 'Patients')
            except Exception as exc:
                errors.append(f"Patient row error ({r.get('MR No')}): {exc}")

        # 2. Clinical Encounters
        for r in _sheet_rows(wb, 'Clinical Encounters'):
            mr = str(r.get('MR No') or '').strip()
            ed = _parse_date(r.get('Date'))
            pt = Patient.objects.filter(mr_no=mr).first()
            if not pt or not ed:
                continue
            et = EncounterType.objects.filter(encounter_type_name__iexact=str(r.get('Type') or '').strip()).first() if r.get('Type') else None
            ph = PhaseTag.objects.filter(phase_name__iexact=str(r.get('Phase') or '').strip()).first() if r.get('Phase') else None
            if Encounter.objects.filter(patient=pt, encounter_date=ed, encounter_type=et, soft_deleted=False).exists():
                _inc(skipped, 'Encounters')
                continue
            Encounter.objects.create(
                patient=pt, encounter_date=ed, encounter_type=et, phase_tag=ph,
                number_of_lesions=_parse_int(r.get('No. Lesions')) or 1,
                mouth_opening_mm=_parse_float(r.get('Mouth Opening mm')),
                neck_node_levels=str(r.get('Neck Levels') or '').strip() or None,
                overall_response=str(r.get('Overall Response') or '').strip(),
                examination_findings=str(r.get('Notes') or '').strip() or None,
                entered_by=username,
            )
            _inc(created, 'Encounters')

        # 3. Lesions
        for r in _sheet_rows(wb, 'Lesions'):
            mr = str(r.get('MR No') or '').strip()
            ed = _parse_date(r.get('Encounter Date'))
            enc = Encounter.objects.filter(patient_id=mr, encounter_date=ed, soft_deleted=False).first()
            if not enc:
                continue
            lnum = _parse_int(r.get('Lesion #')) or 1
            if ClinicalLesion.objects.filter(encounter=enc, lesion_number=lnum, soft_deleted=False).exists():
                _inc(skipped, 'Lesions')
                continue
            ClinicalLesion.objects.create(
                encounter=enc, lesion_number=lnum,
                site=str(r.get('Site') or '').strip(),
                laterality=str(r.get('Laterality') or '').strip(),
                size_ap_mm=_parse_float(r.get('AP (mm)')),
                size_ll_mm=_parse_float(r.get('LL (mm)')),
                size_thickness_mm=_parse_float(r.get('Thickness (mm)')),
                lesion_notes=str(r.get('Notes') or '').strip() or None,
            )
            _inc(created, 'Lesions')

        # 4. SVG Findings
        for r in _sheet_rows(wb, 'SVG Findings'):
            mr = str(r.get('MR No') or '').strip()
            ed = _parse_date(r.get('Encounter Date'))
            rcode = str(r.get('RegionID') or '').strip()
            enc = Encounter.objects.filter(patient_id=mr, encounter_date=ed, soft_deleted=False).first()
            reg = SVGRegion.objects.filter(region_code=rcode).first()
            if not enc or not reg:
                continue
            if ClinicalSVGFinding.objects.filter(encounter=enc, region=reg, soft_deleted=False).exists():
                _inc(skipped, 'SVG Findings')
                continue
            ClinicalSVGFinding.objects.update_or_create(
                encounter=enc, region=reg,
                defaults={'involvement_type': str(r.get('Involvement') or 'Involved'), 'region_notes': str(r.get('Notes') or '').strip() or None, 'soft_deleted': False, 'entered_by': username},
            )
            _inc(created, 'SVG Findings')

        # 5. Surgeries
        for r in _sheet_rows(wb, 'Surgeries'):
            mr = str(r.get('MR No') or '').strip()
            pt = Patient.objects.filter(mr_no=mr).first()
            if not pt:
                continue
            sd = _parse_date(r.get('Date'))
            proc = str(r.get('Procedure') or '').strip()
            if SurgeryRecord.objects.filter(patient=pt, surgery_date=sd, procedure_name=proc, soft_deleted=False).exists():
                _inc(skipped, 'Surgeries')
                continue
            SurgeryRecord.objects.create(
                patient=pt, surgery_date=sd, procedure_name=proc,
                surgical_intent=str(r.get('Intent') or '').strip() or None,
                reconstruction=str(r.get('Reconstruction') or '').strip() or None,
                neck_dissection_type=str(r.get('Neck Dissection') or '').strip() or None,
                neck_levels_dissected=str(r.get('Neck Levels') or '').strip() or None,
                doi_mm=_parse_float(r.get('DOI mm')),
                margin_status=str(r.get('Margin') or '').strip() or None,
                closest_margin_mm=_parse_float(r.get('Closest mm')),
                nodes_positive=_parse_int(r.get('Nodes Positive')),
                nodes_examined=_parse_int(r.get('Nodes Examined')),
                entered_by=username,
            )
            _inc(created, 'Surgeries')

        # 6. MDT Consensus
        for r in _sheet_rows(wb, 'MDT Consensus'):
            mid = str(r.get('MDT ID') or '').strip()
            mr = str(r.get('MR No') or '').strip()
            pt = Patient.objects.filter(mr_no=mr).first()
            if not pt:
                continue
            if mid and MDTConsensus.objects.filter(mdt_id=mid).exists():
                _inc(skipped, 'MDT Consensus')
                continue
            pur = DiscussionPurpose.objects.filter(name__iexact=str(r.get('Purpose') or '').strip()).first() if r.get('Purpose') else None
            ph = PhaseTag.objects.filter(phase_name__iexact=str(r.get('Phase') or '').strip()).first() if r.get('Phase') else None
            MDTConsensus.objects.create(
                mdt_id=mid or '', patient=pt,
                date_mdt_planned=_parse_date(r.get('Planned Date')),
                date_mdt_conducted=_parse_date(r.get('Conducted Date')),
                purpose=pur, phase_tag=ph,
                status=str(r.get('Status') or 'Draft').strip(),
                clinical_summary=str(r.get('Case Summary') or '').strip() or None,
                mdt_discussion=str(r.get('Discussion') or '').strip() or None,
                consensus=str(r.get('Consensus') or '').strip() or None,
                followup_actions=str(r.get('Follow-up Actions') or '').strip() or None,
                not_done_reason=str(r.get('Not Done Reason') or '').strip() or None,
                approved_by=str(r.get('Approved By') or '').strip() or None,
                entered_by=username,
            )
            _inc(created, 'MDT Consensus')

        # 7. EBRT
        for r in _sheet_rows(wb, 'EBRT'):
            mr = str(r.get('MR No') or '').strip()
            pt = Patient.objects.filter(mr_no=mr).first()
            if not pt:
                continue
            cnum = _parse_int(r.get('Course #')) or 1
            if EBRTCourse.objects.filter(patient=pt, course_number=cnum, soft_deleted=False).exists():
                _inc(skipped, 'EBRT')
                continue
            EBRTCourse.objects.create(
                patient=pt, course_number=cnum,
                intent=EBRTIntent.objects.filter(intent_name__iexact=str(r.get('Intent') or '').strip()).first() if r.get('Intent') else None,
                technique=EBRTTechnique.objects.filter(technique_name__iexact=str(r.get('Technique') or '').strip()).first() if r.get('Technique') else None,
                sim_date=_parse_date(r.get('Sim Date')),
                start_date=_parse_date(r.get('Start')),
                end_date=_parse_date(r.get('End')),
                planned_dose_gy=_parse_float(r.get('Planned Gy')),
                delivered_dose_gy=_parse_float(r.get('Delivered Gy')),
                fractions_planned=_parse_int(r.get('Fx Planned')),
                fractions_delivered=_parse_int(r.get('Fx Delivered')),
                concurrent_chemo_given=_parse_bool(r.get('Concurrent')),
                status=str(r.get('Status') or 'PLANNED').strip(),
                notes=str(r.get('Notes') or '').strip() or None,
                entered_by=username,
            )
            _inc(created, 'EBRT')

        # 8. Brachytherapy
        for r in _sheet_rows(wb, 'Brachytherapy'):
            mr = str(r.get('MR No') or '').strip()
            pt = Patient.objects.filter(mr_no=mr).first()
            if not pt:
                continue
            cnum = _parse_int(r.get('Course #')) or 1
            if BrachyCourse.objects.filter(patient=pt, course_number=cnum, soft_deleted=False).exists():
                _inc(skipped, 'Brachytherapy')
                continue
            BrachyCourse.objects.create(
                patient=pt, course_number=cnum,
                timing_relative_to_ebrt=str(r.get('Timing vs EBRT') or 'AFTER_EBRT').strip(),
                site=str(r.get('Site') or '').strip() or None,
                technique=str(r.get('Technique') or '').strip() or None,
                number_of_planes=_parse_int(r.get('Planes')) or 1,
                dose_prescribed_gy=_parse_float(r.get('Dose Gy')),
                fractions_planned=_parse_int(r.get('Fx Planned')),
                fractions_delivered=_parse_int(r.get('Fx Delivered')),
                start_date=_parse_date(r.get('Start')),
                end_date=_parse_date(r.get('End')),
                status=str(r.get('Status') or 'PLANNED').strip(),
                notes=str(r.get('Notes') or '').strip() or None,
                entered_by=username,
            )
            _inc(created, 'Brachytherapy')

        # 9. Weekly RT FU
        for r in _sheet_rows(wb, 'Weekly RT FU'):
            mr = str(r.get('MR No') or '').strip()
            pt = Patient.objects.filter(mr_no=mr).first()
            if not pt:
                continue
            wk = _parse_int(r.get('Week #')) or 1
            vd = _parse_date(r.get('Date')) or date.today()
            if WeeklyRTFollowUp.objects.filter(patient=pt, week_number=wk, visit_date=vd, soft_deleted=False).exists():
                _inc(skipped, 'Weekly RT FU')
                continue
            WeeklyRTFollowUp.objects.create(
                patient=pt, week_number=wk, visit_date=vd,
                fractions_delivered=_parse_int(r.get('Fx')),
                dose_delivered_gy=_parse_float(r.get('Dose Gy')),
                weight_kg=_parse_float(r.get('Weight kg')),
                mucositis_grade=_parse_int(r.get('Mucositis')),
                dermatitis_grade=_parse_int(r.get('Dermatitis')),
                dysphagia_grade=_parse_int(r.get('Dysphagia')),
                pain_grade=_parse_int(r.get('Pain')),
                xerostomia_grade=_parse_int(r.get('Xerostomia')),
                voice_grade=_parse_int(r.get('Voice')),
                feeding_tube=str(r.get('Feeding Tube') or 'None').strip(),
                treatment_interruption=_parse_bool(r.get('Interruption')),
                gap_days=_parse_int(r.get('Gap Days')),
                notes=str(r.get('Notes') or '').strip() or None,
                entered_by=username,
            )
            _inc(created, 'Weekly RT FU')

        # 10. Follow-Up
        for r in _sheet_rows(wb, 'Follow-Up'):
            mr = str(r.get('MR No') or '').strip()
            pt = Patient.objects.filter(mr_no=mr).first()
            fd = _parse_date(r.get('Date'))
            if not pt or not fd:
                continue
            if FollowUpStatus.objects.filter(patient=pt, follow_up_date=fd, soft_deleted=False).exists():
                _inc(skipped, 'Follow-Up')
                continue
            FollowUpStatus.objects.create(
                patient=pt, follow_up_date=fd,
                vital_status=str(r.get('Vital Status') or 'Alive').strip(),
                disease_status=DiseaseStatus.objects.filter(status_name__iexact=str(r.get('Disease Status') or '').strip()).first() if r.get('Disease Status') else None,
                recurrence_detected=_parse_bool(r.get('Recurrence')),
                date_of_recurrence=_parse_date(r.get('Date Recurrence')),
                recurrence_local=_parse_bool(r.get('Local')),
                recurrence_nodal=_parse_bool(r.get('Nodal')),
                recurrence_distant=_parse_bool(r.get('Distant')),
                next_follow_up_date=_parse_date(r.get('Next FU')),
                notes=str(r.get('Notes') or '').strip() or None,
                entered_by=username,
            )
            _inc(created, 'Follow-Up')

    return {'created': created, 'skipped': skipped, 'errors': errors}


def import_user_data_excel(file_obj):
    """Imports exported User Data Excel back into DB with duplicate checking by username."""
    wb = load_workbook(file_obj, data_only=True)
    created = 0
    skipped = 0
    errors = []
    for r in _sheet_rows(wb, 'Users'):
        try:
            uname = str(r.get('Username') or '').strip()
            if not uname:
                continue
            if User.objects.filter(username__iexact=uname).exists():
                skipped += 1
                continue
            u = User(
                username=uname,
                first_name=str(r.get('First Name') or '').strip(),
                last_name=str(r.get('Last Name') or '').strip(),
                email=str(r.get('Email') or '').strip(),
                is_active=_parse_bool(r.get('Is Active', True)),
                is_staff=_parse_bool(r.get('Is Staff', False)),
                is_superuser=_parse_bool(r.get('Is Superuser', False)),
            )
            pw_hash = str(r.get('Password Hash') or '').strip()
            if pw_hash:
                u.password = pw_hash
            else:
                u.set_password('ChangeMe@123')
            u.save()
            dept = Department.objects.filter(name__iexact=str(r.get('Department') or '').strip()).first() if r.get('Department') else None
            role = Role.objects.filter(role_name__iexact=str(r.get('Role') or '').strip()).first() if r.get('Role') else None
            UserProfile.objects.create(
                user=u,
                prefix=str(r.get('Prefix') or 'Dr.').strip(),
                department=dept, role=role,
                designation=str(r.get('Designation') or '').strip() or None,
                is_approved=_parse_bool(r.get('Is Approved', True)),
            )
            created += 1
        except Exception as exc:
            errors.append(f"User {r.get('Username')}: {exc}")
    return {'created': {'Users': created}, 'skipped': {'Users': skipped}, 'errors': errors}
