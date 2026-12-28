"""ReportLab A4 PDF generators for Patient Summary, Examination (with 3 marked SVGs), and Full MDT Report."""
import io
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.contrib.auth.decorators import login_required

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

from patients.models import Patient
from clinical.models import Encounter
from clinical.svg_service import SVG_SPECS, render_marked_svg_png_bytes
from mdt.models import MDTConsensus


NAVY = colors.HexColor('#003366')
LIGHT_BLUE = colors.HexColor('#e8eef4')
BORDER = colors.HexColor('#b8c4d2')


def _styles():
    ss = getSampleStyleSheet()
    ss.add(ParagraphStyle(name='Inst', fontSize=9, textColor=colors.HexColor('#555555'), spaceAfter=2, alignment=1))
    ss.add(ParagraphStyle(name='DocTitle', fontSize=14, textColor=NAVY, fontName='Helvetica-Bold', spaceAfter=6, alignment=1))
    ss.add(ParagraphStyle(name='SecHead', fontSize=10.5, textColor=colors.white, fontName='Helvetica-Bold', backColor=NAVY, borderPadding=4, spaceBefore=8, spaceAfter=4))
    ss.add(ParagraphStyle(name='Small', fontSize=8.5, leading=11))
    return ss


def _kv_table(rows, col_widths=(5*cm, 13*cm)):
    t = Table(rows, colWidths=col_widths)
    t.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.4, BORDER),
        ('BACKGROUND', (0, 0), (0, -1), LIGHT_BLUE),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('PADDING', (0, 0), (-1, -1), 4),
    ]))
    return t


@login_required
def patient_summary_pdf_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.5*cm, rightMargin=1.5*cm, topMargin=1.5*cm, bottomMargin=1.5*cm)
    ss = _styles()
    story = [
        Paragraph("KIDWAI MEMORIAL INSTITUTE OF ONCOLOGY", ss['Inst']),
        Paragraph("Head & Neck Oncology Clinical Summary", ss['DocTitle']),
        Spacer(1, 4),
        _kv_table([
            ['Patient Name / MR No', f"{patient.pt_name} [{patient.mr_no}]"],
            ['Age / Sex / Reg Date', f"{patient.age or '-'} yrs / {patient.sex} / {patient.date_of_registration}"],
            ['Phone / Consultant', f"{patient.phone} | {patient.primary_consultant or 'Unassigned'}"],
            ['Current Diagnosis', patient.diagnosis_display],
        ]),
    ]

    # Encounters & Lesions
    encs = list(patient.encounters.filter(soft_deleted=False).prefetch_related('lesions', 'svg_findings__region'))
    if encs:
        story.append(Paragraph("Clinical Encounters & Lesions", ss['SecHead']))
        rows = [['Date', 'Type / Phase', 'Lesions (AP × LL × Thickness mm)', 'Response', 'SVG Regions']]
        for e in encs:
            les_str = "; ".join(f"#{l.lesion_number} {l.site}: {l.dimensions_display}" for l in e.active_lesions) or "—"
            svg_cnt = e.active_svg_findings.count()
            rows.append([str(e.encounter_date), f"{e.encounter_type or '-'} / {e.phase_tag or '-'}", les_str, e.overall_response or '—', f"{svg_cnt} marked"])
        t = Table(rows, colWidths=[2.2*cm, 3.6*cm, 7.6*cm, 2.2*cm, 2.4*cm])
        t.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.4, BORDER),
            ('BACKGROUND', (0, 0), (-1, 0), LIGHT_BLUE),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 7.5),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('PADDING', (0, 0), (-1, -1), 3),
        ]))
        story.append(t)

    # Surgeries
    surgeries = list(patient.surgeries.filter(soft_deleted=False))
    if surgeries:
        story.append(Paragraph("Surgeries", ss['SecHead']))
        rows = [['Date', 'Procedure', 'Intent', 'Margin / DOI', 'PNI / LVI / ENE', 'Nodes']]
        for s in surgeries:
            rows.append([
                str(s.surgery_date or '-'), s.procedure_name, s.surgical_intent or '-',
                f"{s.margin_status or '-'} / {s.doi_mm or '-'} mm",
                f"{s.pni}/{s.lvi}/{s.ene}", f"{s.nodes_positive or 0}/{s.nodes_examined or 0}",
            ])
        t = Table(rows, colWidths=[2.2*cm, 5.2*cm, 2.5*cm, 3.3*cm, 2.8*cm, 2.0*cm])
        t.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.4, BORDER),
            ('BACKGROUND', (0, 0), (-1, 0), LIGHT_BLUE),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 7.5),
            ('PADDING', (0, 0), (-1, -1), 3),
        ]))
        story.append(t)

    # RT (EBRT + Brachy)
    ebrt = list(patient.ebrt_courses.filter(soft_deleted=False))
    brachy = list(patient.brachy_courses.filter(soft_deleted=False))
    if ebrt or brachy:
        story.append(Paragraph("Radiotherapy (EBRT & Brachytherapy)", ss['SecHead']))
        rows = [['Modality', 'Dates', 'Technique / Planes', 'Dose / Fx', 'Timing / Status']]
        for r in ebrt:
            rows.append([
                f"EBRT #{r.course_number}", f"{r.start_date or '-'} to {r.end_date or '-'}",
                str(r.technique or '-'), f"{r.delivered_dose_gy or r.planned_dose_gy or '-'} Gy / {r.fractions_delivered or r.fractions_planned or '-'} fx",
                f"{'Conc ' if r.concurrent_chemo_given else ''}{r.status}",
            ])
        for b in brachy:
            rows.append([
                f"Brachy #{b.course_number}", f"{b.start_date or '-'} to {b.end_date or '-'}",
                f"{b.number_of_planes} plane(s) | {b.technique or '-'}",
                f"{b.dose_prescribed_gy or '-'} Gy / {b.fractions_delivered or b.fractions_planned or '-'} fx",
                f"{b.get_timing_relative_to_ebrt_display()} | {b.status}",
            ])
        t = Table(rows, colWidths=[2.5*cm, 3.8*cm, 4.0*cm, 3.7*cm, 4.0*cm])
        t.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.4, BORDER),
            ('BACKGROUND', (0, 0), (-1, 0), LIGHT_BLUE),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 7.5),
            ('PADDING', (0, 0), (-1, -1), 3),
        ]))
        story.append(t)

    # MDT Consensus
    mdts = list(patient.mdt_cases.filter(soft_deleted=False))
    if mdts:
        story.append(Paragraph("MDT Tumour Board History", ss['SecHead']))
        rows = [['MDT ID', 'Date', 'Purpose / Phase', 'Status', 'Consensus / Not Done Reason']]
        for m in mdts:
            txt = m.not_done_reason if m.status == 'Not Done' else (m.consensus or '—')
            rows.append([m.mdt_id, str(m.date_mdt_conducted or m.date_mdt_planned or '-'), f"{m.purpose or '-'} / {m.phase_tag or '-'}", m.status, (txt or '')[:220]])
        t = Table(rows, colWidths=[3.0*cm, 2.2*cm, 3.6*cm, 2.0*cm, 7.2*cm])
        t.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.4, BORDER),
            ('BACKGROUND', (0, 0), (-1, 0), LIGHT_BLUE),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 7.5),
            ('PADDING', (0, 0), (-1, -1), 3),
        ]))
        story.append(t)

    doc.build(story)
    buf.seek(0)
    return HttpResponse(buf.getvalue(), content_type='application/pdf', headers={'Content-Disposition': f'inline; filename="HnN_Summary_{patient.mr_no}.pdf"'})


@login_required
def examination_pdf_view(request, clinical_id):
    enc = get_object_or_404(Encounter, clinical_id=clinical_id, soft_deleted=False)
    patient = enc.patient
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.5*cm, rightMargin=1.5*cm, topMargin=1.5*cm, bottomMargin=1.5*cm)
    ss = _styles()
    story = [
        Paragraph("KIDWAI MEMORIAL INSTITUTE OF ONCOLOGY", ss['Inst']),
        Paragraph("Head & Neck Clinical Examination & Anatomical Diagrams", ss['DocTitle']),
        Spacer(1, 4),
        _kv_table([
            ['Patient / MR No', f"{patient.pt_name} [{patient.mr_no}] ({patient.age or '-'}y / {patient.sex})"],
            ['Encounter Date / Type', f"{enc.encounter_date} | {enc.encounter_type or '-'} ({enc.phase_tag or '-'})"],
            ['Diagnosis', patient.diagnosis_display],
            ['ECOG / Mouth Opening', f"ECOG {enc.ecog.score if enc.ecog else '-'} | {enc.mouth_opening_mm or '-'} mm"],
            ['Clinical Notes', enc.examination_findings or '—'],
        ]),
        Paragraph("Lesions Recorded", ss['SecHead']),
    ]
    l_rows = [['#', 'Site', 'Laterality', 'AP × LL × Thickness (mm)', 'Notes']]
    for l in enc.active_lesions:
        l_rows.append([str(l.lesion_number), l.site or '-', l.laterality or '-', l.dimensions_display, l.lesion_notes or '-'])
    lt = Table(l_rows, colWidths=[1*cm, 5.5*cm, 2.5*cm, 4.5*cm, 4.5*cm])
    lt.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), 0.4, BORDER), ('BACKGROUND', (0, 0), (-1, 0), LIGHT_BLUE), ('FONTSIZE', (0, 0), (-1, -1), 8), ('PADDING', (0, 0), (-1, -1), 3)]))
    story.append(lt)

    marked_by_diag = {'oral_cavity': [], 'oc_fom': [], 'idl': []}
    for f in enc.active_svg_findings:
        if f.region:
            marked_by_diag.setdefault(f.region.diagram_key, []).append(f.region)

    story.append(Paragraph("Interactive Anatomical SVG Maps (Red = Involved)", ss['SecHead']))
    for dkey, spec in SVG_SPECS.items():
        regions = marked_by_diag.get(dkey, [])
        codes = [r.region_code for r in regions]
        png_buf = render_marked_svg_png_bytes(dkey, codes, max_width=560)
        story.append(Paragraph(f"<b>{spec['label']}</b> — {len(regions)} region(s) marked", ss['Small']))
        if png_buf:
            rl_img = RLImage(png_buf, width=11*cm, height=8*cm, kind='proportional')
            story.append(rl_img)
        if regions:
            labels = ", ".join(f"{r.display_label} ({r.side})" if r.side else r.display_label for r in regions)
            story.append(Paragraph(f"<i>Marked:</i> {labels}", ss['Small']))
        story.append(Spacer(1, 6))

    doc.build(story)
    buf.seek(0)
    return HttpResponse(buf.getvalue(), content_type='application/pdf', headers={'Content-Disposition': f'inline; filename="HnN_Exam_{patient.mr_no}_{enc.clinical_id}.pdf"'})


@login_required
def mdt_full_pdf_view(request, mdt_pk):
    case = get_object_or_404(MDTConsensus, mdt_id_pk=mdt_pk, soft_deleted=False)
    patient = case.patient
    quorum = case.get_quorum_analysis()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.5*cm, rightMargin=1.5*cm, topMargin=1.5*cm, bottomMargin=1.5*cm)
    ss = _styles()
    story = [
        Paragraph("KIDWAI MEMORIAL INSTITUTE OF ONCOLOGY", ss['Inst']),
        Paragraph(f"Head & Neck MDT Tumour Board Report — {case.mdt_id}", ss['DocTitle']),
        Spacer(1, 4),
        _kv_table([
            ['Patient / MR No', f"{patient.pt_name} [{patient.mr_no}] ({patient.age or '-'}y / {patient.sex})"],
            ['Current Diagnosis', patient.diagnosis_display],
            ['MDT Status', case.status],
            ['Planned / Conducted Date', f"{case.date_mdt_planned or '-'} / {case.date_mdt_conducted or '-'}"],
            ['Purpose / Phase', f"{case.purpose or '-'} | {case.phase_tag or '-'}"],
            ['Quorum Analysis', quorum['status_label']],
        ]),
        Paragraph("Case Summary", ss['SecHead']),
        Paragraph((case.clinical_summary or '—').replace('\n', '<br/>'), ss['Small']),
        Paragraph("MDT Discussion", ss['SecHead']),
        Paragraph((case.mdt_discussion or '—').replace('\n', '<br/>'), ss['Small']),
        Paragraph("MDT Consensus & Recommendation", ss['SecHead']),
        Paragraph((case.consensus or '—').replace('\n', '<br/>'), ss['Small']),
        Paragraph("Follow-Up Actions", ss['SecHead']),
        Paragraph((case.followup_actions or '—').replace('\n', '<br/>'), ss['Small']),
    ]
    if case.status == 'Not Done':
        story.append(Paragraph("Marked Not Done", ss['SecHead']))
        story.append(Paragraph(f"Reason: {case.not_done_reason or '-'} (By {case.not_done_by or '-'} on {case.not_done_on or '-'})", ss['Small']))
    attendees = [u.get_full_name() or u.username for u in case.attendee_users.all()] + [p.name for p in case.panel_members.all()]
    if case.attendees_text:
        attendees.append(case.attendees_text)
    story.append(Paragraph("Attendees", ss['SecHead']))
    story.append(Paragraph(", ".join(attendees) if attendees else '—', ss['Small']))
    if case.approved_by:
        story.append(Spacer(1, 8))
        story.append(Paragraph(f"Approved by: <b>{case.approved_by}</b> on {case.approved_on}", ss['Small']))
    doc.build(story)
    buf.seek(0)
    return HttpResponse(buf.getvalue(), content_type='application/pdf', headers={'Content-Disposition': f'inline; filename="{case.mdt_id}.pdf"'})
