"""
Structured Clinical Audit & De-Identified Research Export Engine.
- Admin & SubAdmin only (server-enforced via can_export_research).
- De-identified export replaces MR No. with stable pseudonymized Study ID (HNN-0001),
  strips Name/Phone/Address/DOB (keeps Age at Diagnosis, Year of Reg, District/State).
- Exports TWO files inside a ZIP (or separately downloadable):
  1) dd_mm_yyyy_mm_hh_research_deidentified.xlsx
  2) dd_mm_yyyy_mm_hh_study_id_linkage_key.xlsx  (CONFIDENTIAL Study ID <-> actual MR No.)
- Includes treatment intervals: Dx->Tx, NACT->Surgery, Surgery->Adjuvant, MDT->Tx!
"""
import io
import zipfile
from datetime import date
from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from core.exports import build_export_filename
from patients.models import Patient
from treatment_planning.models import TreatmentPlan, TreatmentComponent


def _style(ws):
    fill = PatternFill(start_color="003366", end_color="003366", fill_type="solid")
    font = Font(color="FFFFFF", bold=True)
    for cell in ws[1]:
        cell.fill = fill
        cell.font = font


def _days(d1, d2):
    if d1 and d2:
        return (d2 - d1).days
    return ''


def build_study_id_map(patients_qs):
    """Deterministic pseudonymized Study ID mapping (HNN-0001, HNN-0002, ...)."""
    pts = list(patients_qs.order_by('date_of_registration', 'mr_no'))
    return {p.mr_no: f"HNN-{idx:04d}" for idx, p in enumerate(pts, 1)}, pts


def generate_research_workbooks(deidentified=True, date_from=None, date_to=None):
    qs = Patient.objects.filter(soft_deleted=False).select_related('district', 'state', 'primary_consultant')
    if date_from:
        qs = qs.filter(date_of_registration__gte=date_from)
    if date_to:
        qs = qs.filter(date_of_registration__lte=date_to)
    id_map, pts = build_study_id_map(qs)

    # --- Workbook 1: Research Data ---
    wb = Workbook()
    ws = wb.active
    ws.title = "Patient Summary"
    hdr = ['Study ID' if deidentified else 'MR No', 'Sex', 'Age (yrs)', 'Reg Year', 'District', 'State',
           'Primary Site', 'Histology', 'Baseline Stage', 'T', 'N', 'M', 'p16',
           'Original Plan', 'Current Plan', 'Actual Sequence', 'Intent',
           'NACT Used', 'Converted to Surgery Post-NACT',
           'Dx-to-Tx (days)', 'NACT-to-Surg (days)', 'Surg-to-Adj (days)', 'MDT-to-Tx (days)',
           'Recurrence?', 'Vital Status']
    if not deidentified:
        hdr.insert(1, 'Patient Name')
    ws.append(hdr)

    for p in pts:
        sid = id_map[p.mr_no] if deidentified else p.mr_no
        diag = p.current_diagnosis
        plan = p.treatment_plans.filter(soft_deleted=False).order_by('-decision_date', '-plan_id').first()
        orig_plan = plan.original_version.derived_pathway_summary if (plan and plan.original_version) else ''
        curr_plan = plan.active_version.derived_pathway_summary if (plan and plan.active_version) else ''
        intent_nm = plan.intent.name if (plan and plan.intent) else ''

        nasts = list(p.nast_courses.filter(soft_deleted=False).order_by('start_date'))
        surgs = list(p.surgeries.filter(soft_deleted=False).order_by('surgery_date'))
        ebrts = list(p.ebrt_courses.filter(soft_deleted=False).order_by('start_date'))
        brachys = list(p.brachy_courses.filter(soft_deleted=False).order_by('start_date'))
        adjs = list(p.adjuvant_sast_courses.filter(soft_deleted=False).order_by('start_date'))
        mdts = list(p.mdt_cases.filter(soft_deleted=False, status='Approved').order_by('date_mdt_conducted'))
        fus = list(p.follow_up_records.filter(soft_deleted=False).order_by('-follow_up_date'))

        seq_items = []
        for n in nasts:
            seq_items.append((n.start_date or date.max, 'NAST'))
        for s in surgs:
            seq_items.append((s.surgery_date or date.max, 'Surgery'))
        for b in brachys:
            seq_items.append((b.start_date or date.max, 'Brachy'))
        for r in ebrts:
            seq_items.append((r.start_date or date.max, 'CRT' if r.concurrent_chemo_given else 'EBRT'))
        for a in adjs:
            seq_items.append((a.start_date or date.max, 'Adj SAST'))
        seq_items.sort(key=lambda x: x[0])
        actual_seq = " → ".join(x[1] for x in seq_items)

        first_tx = seq_items[0][0] if seq_items and seq_items[0][0] != date.max else None
        nast_used = bool(nasts)
        conv_surg = bool(nasts and surgs and (not nasts[0].start_date or not surgs[0].surgery_date or surgs[0].surgery_date >= nasts[0].start_date))
        dx_to_tx = _days(diag.date_of_diagnosis if diag else None, first_tx)
        nast_to_surg = _days(nasts[0].end_date or nasts[0].start_date if nasts else None, surgs[0].surgery_date if surgs else None)
        first_adj = ebrts[0].start_date if ebrts else (brachys[0].start_date if brachys else None)
        surg_to_adj = _days(surgs[0].surgery_date if surgs else None, first_adj)
        mdt_to_tx = _days(mdts[0].date_mdt_conducted if mdts else None, first_tx)

        row = [
            sid, p.sex, p.age or '', p.date_of_registration.year if p.date_of_registration else '',
            p.district.district_name if p.district else '',
            p.state.state_name if p.state else '',
            diag.primary_site.site if (diag and diag.primary_site) else '',
            diag.histology.histology_name if (diag and diag.histology) else '',
            diag.stage_text if diag else '',
            diag.t_status if diag else '', diag.n_status if diag else '', diag.m_status if diag else '',
            diag.p16_status if diag else '',
            orig_plan, curr_plan, actual_seq, intent_nm,
            'Yes' if nast_used else 'No', 'Yes' if conv_surg else 'No',
            dx_to_tx, nast_to_surg, surg_to_adj, mdt_to_tx,
            'Yes' if any(f.recurrence_detected for f in fus) else 'No',
            fus[0].vital_status if fus else 'Alive',
        ]
        if not deidentified:
            row.insert(1, p.pt_name)
        ws.append(row)
    _style(ws)

    # Sheet 2: Course-Level Export
    ws2 = wb.create_sheet("Course Level")
    ws2.append(['Study ID' if deidentified else 'MR No', 'Episode', 'Plan #', 'Phase #', 'Phase Name', 'Component', 'Status', 'Reason', 'Clinician Directed?', 'Planned Start', 'Actual Start', 'Completion', 'Outcome'])
    comps = TreatmentComponent.objects.filter(
        soft_deleted=False, phase__version__is_active=True, phase__version__plan__patient__in=pts,
    ).select_related('phase__version__plan__disease_episode', 'component_type', 'compliance_reason')
    for c in comps:
        plan = c.phase.version.plan
        sid = id_map[plan.patient_id] if deidentified else plan.patient_id
        ws2.append([
            sid, plan.disease_episode.display_title, plan.plan_id,
            c.phase.phase_order, c.phase.phase_name, c.display_name, c.effective_status,
            c.compliance_reason.reason_name if c.compliance_reason else '',
            ('Yes' if c.compliance_reason.is_clinician_directed else 'No') if c.compliance_reason else '',
            str(c.planned_start_date or ''), str(c.actual_start_date or ''), str(c.completion_date or ''),
            c.outcome_summary or '',
        ])
    _style(ws2)

    buf_main = io.BytesIO()
    wb.save(buf_main)

    # --- Workbook 2: CONFIDENTIAL Linkage Key (Study ID <-> Actual MR No) ---
    wb_key = Workbook()
    wsk = wb_key.active
    wsk.title = "Linkage Key"
    wsk.append(['Study ID', 'Actual MR No', 'Patient Name', 'Date of Registration', 'Phone'])
    for p in pts:
        wsk.append([id_map[p.mr_no], p.mr_no, p.pt_name, str(p.date_of_registration or ''), p.phone])
    _style(wsk)
    buf_key = io.BytesIO()
    wb_key.save(buf_key)

    return buf_main.getvalue(), buf_key.getvalue()


def export_deidentified_zip_response(date_from=None, date_to=None):
    data_bytes, key_bytes = generate_research_workbooks(deidentified=True, date_from=date_from, date_to=date_to)
    fn_data = build_export_filename('research_deidentified', 'xlsx')
    fn_key = build_export_filename('study_id_linkage_key', 'xlsx')
    fn_zip = build_export_filename('research_export_bundle', 'zip')
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(fn_data, data_bytes)
        zf.writestr(fn_key, key_bytes)
    resp = HttpResponse(zbuf.getvalue(), content_type='application/zip')
    resp['Content-Disposition'] = f'attachment; filename="{fn_zip}"'
    return resp, fn_zip
