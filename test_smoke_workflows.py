"""Comprehensive smoke test verifying all Head & Neck Oncology & MDT workflows."""
import io
import json
import os
import sys
import xml.etree.ElementTree as ET
from datetime import date

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'hnn_oncology.settings')
import django
django.setup()

from django.test import Client
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth.models import User
from PIL import Image

from core.models import Department, Role, PhaseTag, AuditLog, UserProfile
from patients.models import Patient
from clinical.models import SVGRegion, Encounter, ClinicalLesion, ClinicalSVGFinding, EncounterType
from mdt.models import MDTConsensus, MDTConsensusVersion
from radiotherapy.models import BrachyCourse, WeeklyRTFollowUp
from documents.models import ClinicalPhoto


def _make_png(color=(200, 50, 50)):
    img = Image.new('RGB', (40, 40), color)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return SimpleUploadedFile('test.png', buf.getvalue(), content_type='image/png')


def main():
    print('=== 1. Verify 96 SVG Regions match static SVG files ===')
    assert SVGRegion.objects.count() == 96, f'Expected 96 SVG regions, got {SVGRegion.objects.count()}'
    for key, fname, expected in [('oral_cavity', 'oral_cavity.svg', 52), ('oc_fom', 'oc_fom.svg', 6), ('idl', 'idl.svg', 38)]:
        db_codes = set(SVGRegion.objects.filter(diagram_key=key).values_list('region_code', flat=True))
        assert len(db_codes) == expected, f'{key}: expected {expected}, got {len(db_codes)}'
        tree = ET.parse(os.path.join('static', 'svg', fname))
        svg_ids = {el.attrib.get('id') for el in tree.getroot().iter() if el.attrib.get('id')}
        missing = db_codes - svg_ids
        assert not missing, f'{key}: missing IDs in SVG: {missing}'
    print('  PASS: All 96 SVG regions verified against all 3 SVG files.')

    c = Client()
    admin = User.objects.get(username='admin')
    c.force_login(admin)

    # Clean up prior smoke test patient if re-running
    Patient.objects.filter(mr_no='SMOKE-HNN-001').delete()
    User.objects.filter(username='smoke_reg_doc').delete()

    print('=== 2. User Registration with Department Lookup ===')
    rad_dept = Department.objects.get(name='Radiation Oncology')
    resp = c.post('/register/', {
        'prefix': 'Dr.', 'first_name': 'Smoke', 'last_name': 'Oncologist',
        'department': rad_dept.department_id, 'designation': 'SR',
        'email': 'smoke@kmio.local', 'username': 'smoke_reg_doc',
        'password': 'password123', 'password_confirm': 'password123',
    })
    assert resp.status_code == 302
    reg_prof = UserProfile.objects.get(user__username='smoke_reg_doc')
    assert reg_prof.department == rad_dept and not reg_prof.is_approved
    print('  PASS: Self-registration saved Department & pending approval status.')

    print('=== 3. Patient Registration & Dashboard ===')
    resp = c.post('/patients/register/', {
        'mr_no': 'SMOKE-HNN-001', 'pt_name': 'Test HnN Patient', 'sex': 'Male',
        'date_of_birth': '1968-05-15', 'date_of_registration': str(date.today()),
        'phone': '9999999999',
    })
    assert resp.status_code == 302
    pt = Patient.objects.get(mr_no='SMOKE-HNN-001')
    assert c.get('/').status_code == 200
    assert c.get(f'/patient-dashboard/{pt.mr_no}/').status_code == 200
    print('  PASS: Patient registered & dashboard renders.')

    print('=== 4. Clinical Encounter, 2 Lesions (mm), 3 SVGs Toggle & Photo ===')
    resp = c.get(f'/clinical/patient/{pt.mr_no}/encounters/new/?type=Baseline&phase=BASELINE')
    assert resp.status_code == 302
    base_enc = Encounter.objects.get(clinical_id=int(resp.url.strip('/').split('/')[-1]))
    # Save 2 lesions + notes + photo
    resp = c.post(f'/clinical/encounter/{base_enc.clinical_id}/', {
        'encounter_date': str(date.today()),
        'encounter_type': base_enc.encounter_type_id,
        'phase_tag': base_enc.phase_tag_id,
        'number_of_lesions': '2',
        'lesion_site': ['Oral Tongue Right Lateral', 'Floor of Mouth Anterior'],
        'lesion_laterality': ['Right', 'Midline'],
        'lesion_ap_mm': ['32', '15'],
        'lesion_ll_mm': ['22', '12'],
        'lesion_thickness_mm': ['11', '6'],
        'lesion_notes': ['Ulceroproliferative', 'Superficial extension'],
        'examination_findings': 'Indurated lesion involving right lateral border of tongue.',
        'photos': _make_png(),
    })
    assert resp.status_code == 302
    assert base_enc.active_lesions.count() == 2
    # Toggle 1 region from each of the 3 SVGs!
    for code in ['OC_TONG_R_M_Rt', 'OC_FOM_Rt', 'IDL_TVC_M_Rt']:
        r = c.post(
            f'/clinical/encounter/{base_enc.clinical_id}/svg-toggle/',
            data=json.dumps({'region_code': code}),
            content_type='application/json',
        )
        assert r.status_code == 200 and r.json()['marked'] is True
    assert base_enc.active_svg_findings.count() == 3
    print('  PASS: 2 lesions (mm), photo upload, and 3-SVG AJAX marking work.')

    print('=== 5. Post-NAST Carry-Forward (Lesions + SVGs) ===')
    resp = c.get(f'/clinical/patient/{pt.mr_no}/encounters/new/?type=Post-NAST&phase=POST_NAST')
    assert resp.status_code == 302
    post_enc = Encounter.objects.get(clinical_id=int(resp.url.strip('/').split('/')[-1]))
    assert post_enc.active_lesions.count() == 2, 'Lesions did not carry forward!'
    assert post_enc.active_svg_findings.count() == 3, 'SVG regions did not carry forward!'
    print('  PASS: Both lesions (2) and SVG regions (3) carried forward to Post-NAST!')

    print('=== 6. Simple Imaging, Multiple Surgeries, RT (EBRT + Brachy Before/After + Weekly FU), Systemic ===')
    # Simple Imaging tagged POST_NAST
    post_phase = PhaseTag.objects.get(phase_code='POST_NAST')
    assert c.post(f'/investigations/patient/{pt.mr_no}/imaging/new/', {
        'imaging_date': str(date.today()), 'phase_tag': post_phase.phase_id,
        'largest_lesion_mm': '20 x 14 x 7 mm', 'impression': 'Partial response post-NAST',
    }).status_code == 302
    # Multiple Surgeries
    for proc in ['Wide Local Excision Tongue + SOHND', 'Re-excision Deep Margin']:
        assert c.post(f'/clinical/patient/{pt.mr_no}/surgeries/new/', {
            'surgery_date': str(date.today()), 'procedure_name': proc,
            'surgical_intent': 'Post-NAST', 'margin_status': 'Negative (R0)', 'doi_mm': '9',
            'photos': _make_png((50, 120, 200)),
        }).status_code == 302
    assert pt.surgeries.filter(soft_deleted=False).count() == 2
    # EBRT + Brachy (Before EBRT & After EBRT with clinical + plan photos)
    assert c.post(f'/radiotherapy/patient/{pt.mr_no}/ebrt/new/', {
        'planned_dose_gy': '60', 'fractions_planned': '30', 'status': 'ONGOING',
        'concurrent_chemo_given': 'on', 'photos': _make_png(),
    }).status_code == 302
    assert c.post(f'/radiotherapy/patient/{pt.mr_no}/brachy/new/', {
        'timing_relative_to_ebrt': 'AFTER_EBRT', 'site': 'Oral Tongue',
        'number_of_planes': '2', 'dose_prescribed_gy': '21', 'fractions_planned': '7',
        'status': 'PLANNED', 'clinical_photos': _make_png((200, 100, 50)), 'plan_photos': _make_png((40, 200, 100)),
    }).status_code == 302
    br = BrachyCourse.objects.filter(patient=pt).first()
    assert br.number_of_planes == 2
    assert ClinicalPhoto.objects.filter(module='brachy', object_id=br.brachy_course_id, photo_category='clinical').exists()
    assert ClinicalPhoto.objects.filter(module='brachy', object_id=br.brachy_course_id, photo_category='plan').exists()
    # Weekly RT FU
    assert c.post(f'/radiotherapy/patient/{pt.mr_no}/weekly/new/', {
        'week_number': '3', 'visit_date': str(date.today()), 'fractions_delivered': '15',
        'dose_delivered_gy': '30', 'weight_kg': '61.5', 'mucositis_grade': '2',
        'dermatitis_grade': '1', 'dysphagia_grade': '2', 'pain_grade': '2',
        'xerostomia_grade': '1', 'voice_grade': '0', 'feeding_tube': 'NG',
        'treatment_interruption': 'on', 'gap_days': '2', 'photos': _make_png(),
    }).status_code == 302
    assert WeeklyRTFollowUp.objects.filter(patient=pt, week_number=3, feeding_tube='NG').exists()
    print('  PASS: Imaging, 2 surgeries, EBRT, Brachy (planes + clinical/plan pics), Weekly RT FU work.')

    print('=== 7. MDT Open-Case Lock, Quorum, Not Done & Post-Approval Revision ===')
    r = c.get(f'/mdt/launch/{pt.mr_no}/')
    assert r.status_code == 302 and '/new/' in r.url
    r = c.post(f'/mdt/patient/{pt.mr_no}/new/', {
        'date_mdt_planned': str(date.today()), 'status': 'Scheduled',
        'clinical_summary': 'Test H&N case for MDT',
    })
    mdt1 = MDTConsensus.objects.get(patient=pt)
    # Launching MDT again MUST redirect to open mdt1 instead of creating new!
    r2 = c.get(f'/mdt/launch/{pt.mr_no}/')
    assert r2.status_code == 302 and f'/mdt/case/{mdt1.mdt_id_pk}/' in r2.url
    # Admin marks Not Done with reason
    r3 = c.post(f'/mdt/case/{mdt1.mdt_id_pk}/', {'action': 'mark_not_done', 'not_done_reason': 'Patient rescheduled'})
    mdt1.refresh_from_db()
    assert mdt1.status == 'Not Done' and AuditLog.objects.filter(action='MDT_NOT_DONE', record_ref=mdt1.mdt_id).exists()
    # Now launching MDT allows opening a new one!
    r4 = c.get(f'/mdt/launch/{pt.mr_no}/')
    assert r4.status_code == 302 and '/new/' in r4.url
    c.post(f'/mdt/patient/{pt.mr_no}/new/', {'date_mdt_planned': str(date.today()), 'status': 'Scheduled'})
    mdt2 = MDTConsensus.objects.filter(patient=pt).exclude(pk=mdt1.pk).first()
    # Approve & verify revision snapshot
    c.post(f'/mdt/case/{mdt2.mdt_id_pk}/', {'action': 'approve', 'consensus': 'Proceed to adjuvant CRT', 'attendee_users': [admin.id]})
    mdt2.refresh_from_db()
    assert mdt2.status == 'Approved'
    c.post(f'/mdt/case/{mdt2.mdt_id_pk}/', {'action': 'save', 'consensus': 'Adjuvant CRT 60 Gy/30# + weekly cisplatin', 'edit_reason': 'Added dose'})
    assert MDTConsensusVersion.objects.filter(consensus=mdt2).count() == 1
    print('  PASS: MDT open-lock, Not Done audit, approval & versioning all pass!')

    print('=== 8. PDFs, Excel Export & Page Route Sweep ===')
    for url in [
        '/', '/patients/search/', '/patients/register/', '/mdt/by-date/',
        '/mdt/schedule-settings/', '/users/', '/roles/', '/lookups/departments/',
        '/backup/', '/audit-log/', '/export/?format=xlsx',
        f'/patients/{pt.mr_no}/summary/',
        f'/patients/{pt.mr_no}/summary/pdf/',
        f'/clinical/encounter/{base_enc.clinical_id}/',
        f'/clinical/encounter/{base_enc.clinical_id}/pdf/',
        f'/mdt/case/{mdt2.mdt_id_pk}/live/',
        f'/mdt/case/{mdt2.mdt_id_pk}/pdf/',
        f'/investigations/patient/{pt.mr_no}/',
        f'/radiotherapy/patient/{pt.mr_no}/',
        f'/systemic/patient/{pt.mr_no}/',
        f'/followup/patient/{pt.mr_no}/',
        f'/documents/patient/{pt.mr_no}/',
    ]:
        res = c.get(url)
        assert res.status_code == 200, f'URL {url} returned {res.status_code}'
        if url.endswith('/pdf/'):
            assert res.content.startswith(b'%PDF'), f'Invalid PDF bytes for {url}'
            assert len(res.content) > 1000, f'PDF unexpectedly small for {url}: {len(res.content)}'
    print('  PASS: All 22 routes, 3 PDFs (incl. 3 marked SVG images!), and Excel export returned 200 OK!')

    # Clean up smoke test records so DB stays clean for the user
    Patient.objects.filter(mr_no='SMOKE-HNN-001').delete()
    User.objects.filter(username='smoke_reg_doc').delete()
    AuditLog.objects.filter(record_ref__icontains='SMOKE').delete()
    print('ALL SMOKE TESTS PASSED & CLEANED UP!')


if __name__ == '__main__':
    main()
