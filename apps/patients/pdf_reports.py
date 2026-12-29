"""
Admin-configurable ReportLab A4 PDF generators for:
- Operative Details Printout (OPERATIVE)
- Patient Clinical Summary (PATIENT_SUMMARY) — shows Special Notes & clubbed Procedure + Pathology!
- Clinical Examination & 3 Marked SVG Diagrams (EXAMINATION)
- MDT Tumour Board Report (MDT_REPORT)

All fonts, per-section font sizes, line spacing, page margins, hospital name & address
are loaded live from PrintTemplateConfig!
"""
import io
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.contrib.auth.decorators import login_required

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm, cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

from core.models import PrintTemplateConfig
from patients.models import Patient
from clinical.models import Encounter, SurgeryRecord
from clinical.svg_service import SVG_SPECS, render_marked_svg_png_bytes
from mdt.models import MDTConsensus


NAVY = colors.HexColor('#003366')
LIGHT_BLUE = colors.HexColor('#e8eef4')
BORDER = colors.HexColor('#b8c4d2')


def _bold_font(fam):
    if fam == 'Times-Roman':
        return 'Times-Bold'
    if fam == 'Courier':
        return 'Courier-Bold'
    return 'Helvetica-Bold'


def _make_doc_and_styles(buf, template_key):
    cfg = PrintTemplateConfig.get_for(template_key)
    fam = cfg.font_family or 'Helvetica'
    bfam = _bold_font(fam)
    lead = max(1.0, float(cfg.line_spacing or 1.35))
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=cfg.margin_left_mm * mm,
        rightMargin=cfg.margin_right_mm * mm,
        topMargin=cfg.margin_top_mm * mm,
        bottomMargin=cfg.margin_bottom_mm * mm,
    )
    ss = getSampleStyleSheet()
    ss.add(ParagraphStyle(name='HospName', fontName=bfam, fontSize=cfg.hospital_font_size, leading=cfg.hospital_font_size * lead, textColor=NAVY, alignment=1, spaceAfter=2))
    ss.add(ParagraphStyle(name='HospAddr', fontName=fam, fontSize=max(7, cfg.hospital_font_size - 4), leading=max(9, (cfg.hospital_font_size - 4) * lead), textColor=colors.HexColor('#444444'), alignment=1, spaceAfter=4))
    ss.add(ParagraphStyle(name='DocTitle', fontName=bfam, fontSize=cfg.section_heading_font_size + 2, leading=(cfg.section_heading_font_size + 2) * lead, textColor=NAVY, alignment=1, spaceAfter=6))
    ss.add(ParagraphStyle(name='SecHead', fontName=bfam, fontSize=cfg.section_heading_font_size, leading=cfg.section_heading_font_size * lead, textColor=colors.white, backColor=NAVY, borderPadding=4, spaceBefore=8, spaceAfter=4))
    ss.add(ParagraphStyle(name='BodyCfg', fontName=fam, fontSize=cfg.body_font_size, leading=cfg.body_font_size * lead, spaceAfter=4))
    ss.add(ParagraphStyle(name='PtHdr', fontName=fam, fontSize=cfg.patient_header_font_size, leading=cfg.patient_header_font_size * lead))
    return doc, ss, cfg, fam, bfam


def _header_block(ss, cfg, title, patient, fam, bfam):
    diag = patient.current_diagnosis
    diag_str = str(diag.primary_site) if (diag and diag.primary_site) else patient.diagnosis_display
    stage_str = f"Stage {diag.stage_text}" if (diag and diag.stage_text) else "Unstaged"
    if diag and (diag.t_status or diag.n_status or diag.m_status):
        stage_str += f" ({diag.t_status or ''} {diag.n_status or ''} {diag.m_status or ''})".strip()
    rows = [
        ['Patient Name', patient.pt_name, 'MR No.', patient.mr_no],
        ['Age / Sex', f"{patient.age or '-'} yrs / {patient.sex}", 'Stage', stage_str],
        ['Diagnosis', diag_str, 'Consultants', patient.all_consultants_display],
    ]
    t = Table(rows, colWidths=[2.7 * cm, 6.3 * cm, 2.5 * cm, 6.0 * cm])
    t.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, BORDER),
        ('BACKGROUND', (0, 0), (0, -1), LIGHT_BLUE),
        ('BACKGROUND', (2, 0), (2, -1), LIGHT_BLUE),
        ('FONTNAME', (0, 0), (0, -1), bfam),
        ('FONTNAME', (2, 0), (2, -1), bfam),
        ('FONTNAME', (1, 0), (1, -1), fam),
        ('FONTNAME', (3, 0), (3, -1), fam),
        ('FONTSIZE', (0, 0), (-1, -1), cfg.patient_header_font_size),
        ('PADDING', (0, 0), (-1, -1), 4),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    return [
        Paragraph(cfg.hospital_name, ss['HospName']),
        Paragraph(cfg.hospital_address.replace('\n', '<br/>'), ss['HospAddr']),
        Paragraph(title, ss['DocTitle']),
        t,
        Spacer(1, 6),
    ]


@login_required
def operative_pdf_view(request, mr_no, surgery_id):
    """Printable Operative Details PDF: Hospital Header + Patient Details -> Surgical Procedure -> Operative Notes."""
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    sg = get_object_or_404(SurgeryRecord, surgery_id=surgery_id, patient=patient, soft_deleted=False)
    buf = io.BytesIO()
    doc, ss, cfg, fam, bfam = _make_doc_and_styles(buf, 'OPERATIVE')
    story = _header_block(ss, cfg, "OPERATIVE DETAILS RECORD", patient, fam, bfam)

    story.append(Paragraph("Surgical Procedure", ss['SecHead']))
    story.append(Paragraph(f"<b>Date of Surgery:</b> {sg.surgery_date or '—'}<br/><b>Procedure Done:</b> {sg.procedure_name}", ss['BodyCfg']))
    if sg.surgical_intent or sg.reconstruction:
        story.append(Paragraph(f"<b>Intent:</b> {sg.surgical_intent or '—'} &nbsp;&nbsp; <b>Reconstruction:</b> {sg.reconstruction or '—'}", ss['BodyCfg']))

    story.append(Paragraph("Operative Notes", ss['SecHead']))
    op_txt = (sg.operative_notes or 'No operative notes recorded.').replace('\n', '<br/>')
    story.append(Paragraph(op_txt, ss['BodyCfg']))

    if sg.special_notes:
        story.append(Paragraph("Special Notes", ss['SecHead']))
        story.append(Paragraph(sg.special_notes.replace('\n', '<br/>'), ss['BodyCfg']))

    if sg.post_op_complications is True:
        story.append(Paragraph("Post-Operative Complications", ss['SecHead']))
        story.append(Paragraph((sg.complications or 'Yes (details not specified)').replace('\n', '<br/>'), ss['BodyCfg']))
    elif sg.post_op_complications is False:
        story.append(Paragraph("Post-Operative Complications", ss['SecHead']))
        story.append(Paragraph("None reported.", ss['BodyCfg']))

    doc.build(story)
    buf.seek(0)
    return HttpResponse(buf.getvalue(), content_type='application/pdf', headers={'Content-Disposition': f'inline; filename="Operative_{patient.mr_no}_{sg.surgery_id}.pdf"'})


@login_required
def patient_summary_pdf_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    buf = io.BytesIO()
    doc, ss, cfg, fam, bfam = _make_doc_and_styles(buf, 'PATIENT_SUMMARY')
    story = _header_block(ss, cfg, "Head & Neck Oncology Clinical Summary", patient, fam, bfam)

    # Surgeries (including Special Notes!)
    surgeries = list(patient.surgeries.filter(soft_deleted=False).prefetch_related('pathology_reports'))
    if surgeries:
        story.append(Paragraph("Surgeries & Special Notes", ss['SecHead']))
        for s in surgeries:
            comp_str = f"Yes ({s.complications or 'details not specified'})" if s.post_op_complications is True else ("No" if s.post_op_complications is False else "—")
            txt = f"<b>{s.surgery_date or '—'} — {s.procedure_name}</b><br/>Post-op Complications: {comp_str}"
            if s.special_notes:
                txt += f"<br/><b>Special Notes:</b> {s.special_notes}"
            for pr in s.pathology_reports.filter(soft_deleted=False):
                txt += f"<br/><i>Tagged Pathology ({pr.path_date}):</i> {pr.histology or ''} {pr.impression or pr.details or ''}"
            story.append(Paragraph(txt, ss['BodyCfg']))

    # Procedures clubbed with tagged Pathology reports!
    procs = list(patient.procedures.filter(soft_deleted=False).select_related('procedure_type').prefetch_related('pathology_reports'))
    if procs:
        story.append(Paragraph("Diagnostic Procedures & Tagged Pathology", ss['SecHead']))
        for pr in procs:
            txt = f"<b>{pr.procedure_date} — {pr.procedure_type or 'Procedure'}</b>: {pr.impression or pr.findings or '—'}"
            for path in pr.pathology_reports.filter(soft_deleted=False):
                txt += f"<br/>&nbsp;&nbsp;↳ <b>Pathology ({path.path_date}):</b> {path.histology or ''} {path.grade or ''} — {path.impression or path.details or '—'}"
            story.append(Paragraph(txt, ss['BodyCfg']))

    # Nuclear Medicine / Other treatments
    others = list(patient.other_treatments.filter(soft_deleted=False).select_related('modality'))
    if others:
        story.append(Paragraph("Nuclear Medicine & Other Treatments", ss['SecHead']))
        for ot in others:
            txt = f"<b>{ot.treatment_date} — {ot.modality or 'Other'}: {ot.title}</b> {ot.dose_details or ''}"
            if ot.special_notes:
                txt += f"<br/><b>Special Notes:</b> {ot.special_notes}"
            story.append(Paragraph(txt, ss['BodyCfg']))

    # RT (EBRT + Brachy)
    ebrt = list(patient.ebrt_courses.filter(soft_deleted=False))
    brachy = list(patient.brachy_courses.filter(soft_deleted=False))
    if ebrt or brachy:
        story.append(Paragraph("Radiotherapy (EBRT & Brachytherapy)", ss['SecHead']))
        for r in ebrt:
            story.append(Paragraph(f"<b>EBRT #{r.course_number}</b> ({r.start_date or '-'} to {r.end_date or '-'}): {r.technique or '-'} {r.delivered_dose_gy or r.planned_dose_gy or '-'} Gy / {r.fractions_delivered or r.fractions_planned or '-'} fx ({r.status})", ss['BodyCfg']))
        for b in brachy:
            story.append(Paragraph(f"<b>Brachy #{b.course_number}</b> ({b.start_date or '-'}): {b.number_of_planes} plane(s), {b.dose_prescribed_gy or '-'} Gy ({b.get_timing_relative_to_ebrt_display()})", ss['BodyCfg']))

    # MDT
    mdts = list(patient.mdt_cases.filter(soft_deleted=False))
    if mdts:
        story.append(Paragraph("MDT Tumour Board History", ss['SecHead']))
        for m in mdts:
            body = m.not_done_reason if m.status == 'Not Done' else (m.consensus or '—')
            story.append(Paragraph(f"<b>{m.mdt_id}</b> [{m.status}] ({m.date_mdt_conducted or m.date_mdt_planned or '-'}): {body}", ss['BodyCfg']))

    doc.build(story)
    buf.seek(0)
    return HttpResponse(buf.getvalue(), content_type='application/pdf', headers={'Content-Disposition': f'inline; filename="HnN_Summary_{patient.mr_no}.pdf"'})


@login_required
def examination_pdf_view(request, clinical_id):
    enc = get_object_or_404(Encounter, clinical_id=clinical_id, soft_deleted=False)
    patient = enc.patient
    buf = io.BytesIO()
    doc, ss, cfg, fam, bfam = _make_doc_and_styles(buf, 'EXAMINATION')
    story = _header_block(ss, cfg, "Clinical Examination & Anatomical SVG Diagrams", patient, fam, bfam)
    story.append(Paragraph(f"<b>Encounter:</b> {enc.encounter_date} | {enc.encounter_type or '-'} ({enc.phase_tag or '-'}) | Mouth Opening: {enc.mouth_opening_mm or '-'} mm", ss['BodyCfg']))
    if enc.examination_findings:
        story.append(Paragraph(enc.examination_findings.replace('\n', '<br/>'), ss['BodyCfg']))

    story.append(Paragraph("Lesions Recorded", ss['SecHead']))
    for l in enc.active_lesions:
        story.append(Paragraph(f"• Lesion #{l.lesion_number}: <b>{l.site or '-'}</b> ({l.laterality or '-'}) — {l.dimensions_display}", ss['BodyCfg']))

    marked_by_diag = {'oral_cavity': [], 'oc_fom': [], 'idl': []}
    for f in enc.active_svg_findings:
        if f.region:
            marked_by_diag.setdefault(f.region.diagram_key, []).append(f.region)
    story.append(Paragraph("Anatomical SVG Maps (Red = Involved)", ss['SecHead']))
    for dkey, spec in SVG_SPECS.items():
        regions = marked_by_diag.get(dkey, [])
        png_buf = render_marked_svg_png_bytes(dkey, [r.region_code for r in regions], max_width=560)
        story.append(Paragraph(f"<b>{spec['label']}</b> — {len(regions)} region(s) marked", ss['BodyCfg']))
        if png_buf:
            story.append(RLImage(png_buf, width=11 * cm, height=8 * cm, kind='proportional'))
        if regions:
            story.append(Paragraph("<i>Marked:</i> " + ", ".join(f"{r.display_label} ({r.side})" if r.side else r.display_label for r in regions), ss['BodyCfg']))
        story.append(Spacer(1, 5))

    doc.build(story)
    buf.seek(0)
    return HttpResponse(buf.getvalue(), content_type='application/pdf', headers={'Content-Disposition': f'inline; filename="HnN_Exam_{patient.mr_no}_{enc.clinical_id}.pdf"'})


@login_required
def mdt_full_pdf_view(request, mdt_pk):
    case = get_object_or_404(MDTConsensus, mdt_id_pk=mdt_pk, soft_deleted=False)
    patient = case.patient
    quorum = case.get_quorum_analysis()
    buf = io.BytesIO()
    doc, ss, cfg, fam, bfam = _make_doc_and_styles(buf, 'MDT_REPORT')
    story = _header_block(ss, cfg, f"MDT Tumour Board Report — {case.mdt_id}", patient, fam, bfam)
    story.append(Paragraph(f"<b>Status:</b> {case.status} | <b>Date:</b> {case.date_mdt_conducted or case.date_mdt_planned or '-'} | <b>Purpose:</b> {case.purpose or '-'} | <b>Quorum:</b> {quorum['status_label']}", ss['BodyCfg']))
    story.append(Paragraph("Case Summary", ss['SecHead']))
    story.append(Paragraph((case.clinical_summary or '—').replace('\n', '<br/>'), ss['BodyCfg']))
    story.append(Paragraph("MDT Discussion", ss['SecHead']))
    story.append(Paragraph((case.mdt_discussion or '—').replace('\n', '<br/>'), ss['BodyCfg']))
    story.append(Paragraph("MDT Consensus & Recommendation", ss['SecHead']))
    story.append(Paragraph((case.consensus or '—').replace('\n', '<br/>'), ss['BodyCfg']))
    if case.status == 'Not Done':
        story.append(Paragraph("Closed as Not Done", ss['SecHead']))
        story.append(Paragraph(f"Reason: {case.not_done_reason or '-'}", ss['BodyCfg']))
    doc.build(story)
    buf.seek(0)
    return HttpResponse(buf.getvalue(), content_type='application/pdf', headers={'Content-Disposition': f'inline; filename="{case.mdt_id}.pdf"'})
