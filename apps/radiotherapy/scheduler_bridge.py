"""
Read-only integration bridge to the PT Radiotherapy Scheduler Database.
Allows H&N Oncology Database to look up patients by MR No. or Name and
auto-populate EBRT course details from Scheduler's Teletherapy records.
"""
import os
import sqlite3
from urllib.parse import quote
from core.models import AppSetting

DEFAULT_SCHEDULER_DB = r"D:\n3v\My projects\Databases\Scheduler\AG project - Scheduler\db.sqlite3"


def get_scheduler_db_path():
    s = AppSetting.objects.filter(setting_key='scheduler_db_path').first()
    if s and (s.setting_value or '').strip():
        return s.setting_value.strip()
    return DEFAULT_SCHEDULER_DB


def set_scheduler_db_path(path):
    AppSetting.objects.update_or_create(
        setting_key='scheduler_db_path',
        defaults={'setting_value': (path or '').strip()},
    )


def test_scheduler_connection(db_path=None):
    path = db_path or get_scheduler_db_path()
    if not path or not os.path.exists(path):
        return False, f"File not found: {path}", 0, 0
    try:
        uri = f"file:{quote(path.replace(os.sep, '/'))}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5)
        try:
            cur = conn.cursor()
            pt_cnt = cur.execute("SELECT COUNT(*) FROM patients_patient").fetchone()[0]
            rt_cnt = cur.execute("SELECT COUNT(*) FROM scheduler_treatmentschedule").fetchone()[0]
            return True, "Connected successfully (read-only)", pt_cnt, rt_cnt
        finally:
            conn.close()
    except Exception as exc:
        return False, str(exc), 0, 0


def fetch_ebrt_schedules_for_mr(mr_no, name_query=None):
    """
    Searches Scheduler DB (read-only) for Teletherapy / EBRT schedules matching mr_no
    (stripping non-digits if needed since Scheduler stores numeric mr_no) or name_query.
    """
    path = get_scheduler_db_path()
    if not path or not os.path.exists(path):
        return [], f"Scheduler database not found at: {path}"

    raw_mr = str(mr_no or '').strip()
    digits_mr = ''.join(ch for ch in raw_mr if ch.isdigit())

    sql = """
        SELECT
            s.id,
            p.mr_no,
            p.pt_name,
            p.rt_no,
            p.diagnosis,
            s.treatment_type,
            s.site_of_treatment,
            s.date_of_sim,
            s.date_of_start,
            s.actual_start_date,
            s.date_of_end,
            s.actual_end_date,
            s.dose_planned,
            s.no_of_fractions,
            s.status,
            s.course_tag,
            s.notes,
            m.name AS machine_name,
            t.name AS technique_name,
            i.name AS intent_name,
            st.name AS special_technique_name
        FROM scheduler_treatmentschedule s
        JOIN patients_patient p ON p.id = s.patient_id
        LEFT JOIN scheduler_machine m ON m.id = s.machine_id
        LEFT JOIN scheduler_technique t ON t.id = s.technique_id
        LEFT JOIN scheduler_treatmentintent i ON i.id = s.intent_id
        LEFT JOIN scheduler_specialtechnique st ON st.id = s.special_technique_id
        WHERE {where}
        ORDER BY COALESCE(s.date_of_sim, s.date_of_start, s.created_at) DESC
        LIMIT 25
    """
    results = []
    try:
        uri = f"file:{quote(path.replace(os.sep, '/'))}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5)
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.cursor()
            rows = []
            if digits_mr:
                rows = cur.execute(sql.format(where="CAST(p.mr_no AS TEXT) = ?"), (digits_mr,)).fetchall()
            if not rows and raw_mr:
                rows = cur.execute(sql.format(where="CAST(p.mr_no AS TEXT) LIKE ?"), (f"%{raw_mr}%",)).fetchall()
            if not rows and name_query and len(name_query.strip()) >= 3:
                rows = cur.execute(sql.format(where="LOWER(p.pt_name) LIKE ?"), (f"%{name_query.strip().lower()}%",)).fetchall()
            for r in rows:
                d = dict(r)
                # Normalize best start/end dates
                d['best_start_date'] = d.get('actual_start_date') or d.get('date_of_start') or ''
                d['best_end_date'] = d.get('actual_end_date') or d.get('date_of_end') or ''
                results.append(d)
            return results, None
        finally:
            conn.close()
    except Exception as exc:
        return [], f"Scheduler query error: {exc}"
