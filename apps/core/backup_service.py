"""
Automated Daily Dual-Folder Backup Service.
- Saves Main Data Excel (dd_mm_yyyy_mm_hh_main_data.xlsx), User Data Excel
  (dd_mm_yyyy_mm_hh_user_data.xlsx), SQLite DB snapshot, and optional Media ZIP.
- Writes copies to BOTH Backup Folder 1 and Backup Folder 2 configured by Admin.
- Background daemon thread runs daily at BackupConfig.backup_time.
"""
import os
import sqlite3
import sys
import tempfile
import threading
import time
import zipfile
from datetime import datetime
from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from core.exports import build_export_filename, generate_main_data_excel_bytes, generate_user_data_excel_bytes

_BACKUP_LOCK = threading.Lock()
_SCHEDULER_STARTED = False
_SCHEDULER_LOCK = threading.Lock()


def get_backup_dir():
    bdir = str(settings.BACKUP_DIR)
    os.makedirs(bdir, exist_ok=True)
    return bdir


def _build_sqlite_snapshot_bytes():
    db_path = str(settings.DATABASES['default'].get('NAME', ''))
    if not db_path or not os.path.exists(db_path):
        return None
    fd, tmp_path = tempfile.mkstemp(suffix='.sqlite3')
    os.close(fd)
    try:
        src = sqlite3.connect(db_path)
        dst = sqlite3.connect(tmp_path)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        with open(tmp_path, 'rb') as fh:
            return fh.read()
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _build_media_zip_bytes():
    if not os.path.exists(settings.MEDIA_ROOT):
        return None
    fd, tmp_path = tempfile.mkstemp(suffix='.zip')
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            for root, _, files in os.walk(settings.MEDIA_ROOT):
                for file in files:
                    full = os.path.join(root, file)
                    rel = os.path.relpath(full, settings.BASE_DIR)
                    zf.write(full, arcname=rel)
        with open(tmp_path, 'rb') as fh:
            return fh.read()
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def execute_dual_backup(cfg=None, is_auto=False, user=None):
    from core.models import BackupConfig
    from core.audit import log_action

    with _BACKUP_LOCK:
        cfg = cfg or BackupConfig.get_active()
        ts = timezone.now()
        folders = []
        for raw in [cfg.folder_1, cfg.folder_2]:
            cleaned = (raw or '').strip()
            if cleaned and cleaned not in folders:
                folders.append(cleaned)
        if not folders:
            folders = [get_backup_dir()]

        payloads = []
        if cfg.include_main_data:
            payloads.append((build_export_filename('main_data', 'xlsx', ts), generate_main_data_excel_bytes()))
        if cfg.include_user_data:
            payloads.append((build_export_filename('user_data', 'xlsx', ts), generate_user_data_excel_bytes()))
        if cfg.include_database:
            snap = _build_sqlite_snapshot_bytes()
            if snap:
                payloads.append((build_export_filename('database', 'sqlite3', ts), snap))
        if cfg.include_media:
            mzip = _build_media_zip_bytes()
            if mzip:
                payloads.append((build_export_filename('media', 'zip', ts), mzip))

        written = []
        errors = []
        for folder in folders:
            try:
                os.makedirs(folder, exist_ok=True)
                for fname, content in payloads:
                    full = os.path.join(folder, fname)
                    with open(full, 'wb') as out:
                        out.write(content)
                    written.append(full)
            except Exception as exc:
                errors.append(f"{folder}: {exc}")

        cfg.last_run_at = ts
        if errors and not written:
            cfg.last_status = 'Failed'
            cfg.last_message = '; '.join(errors)
        elif errors:
            cfg.last_status = 'Partial'
            cfg.last_message = f"Saved {len(written)} file(s). Errors: {'; '.join(errors)}"
        else:
            cfg.last_status = 'Success'
            cfg.last_message = f"Saved {len(payloads)} file(s) to {len(folders)} folder(s)."
        cfg.save(update_fields=['last_run_at', 'last_status', 'last_message', 'updated_on'])

        log_action(
            user,
            'AUTO_BACKUP' if is_auto else 'BACKUP',
            'tblBackupConfig',
            cfg.last_status,
            cfg.last_message,
        )
        return cfg.last_status, cfg.last_message, [os.path.basename(p) for p in written]


def list_backups():
    from core.models import BackupConfig
    cfg = BackupConfig.get_active()
    seen = set()
    items = []
    for folder in [get_backup_dir(), (cfg.folder_1 or '').strip(), (cfg.folder_2 or '').strip()]:
        if not folder or folder in seen or not os.path.isdir(folder):
            continue
        seen.add(folder)
        try:
            for name in sorted(os.listdir(folder), reverse=True):
                if name.endswith(('.xlsx', '.sqlite3', '.zip')):
                    full = os.path.join(folder, name)
                    if os.path.isfile(full):
                        st = os.stat(full)
                        items.append({
                            'filename': name,
                            'folder': folder,
                            'size_mb': round(st.st_size / (1024 * 1024), 2),
                            'created_at': datetime.fromtimestamp(st.st_mtime),
                        })
        except OSError:
            pass
    items.sort(key=lambda x: x['created_at'], reverse=True)
    return items[:60]


def _auto_backup_loop():
    from core.models import BackupConfig
    while True:
        try:
            time.sleep(30)
            close_old_connections()
            cfg = BackupConfig.get_active()
            if not cfg.auto_backup_enabled or not cfg.backup_time:
                continue
            now = timezone.localtime()
            target_h, target_m = cfg.backup_time.hour, cfg.backup_time.minute
            already_ran_today = cfg.last_run_at and timezone.localtime(cfg.last_run_at).date() == now.date()
            if not already_ran_today and (now.hour, now.minute) >= (target_h, target_m):
                execute_dual_backup(cfg=cfg, is_auto=True)
        except Exception:
            pass


def start_auto_backup_scheduler():
    global _SCHEDULER_STARTED
    if any(cmd in sys.argv for cmd in ('makemigrations', 'migrate', 'collectstatic', 'check', 'sync_reference_lookups')):
        return
    if os.environ.get('RUN_MAIN') == 'false':
        return
    with _SCHEDULER_LOCK:
        if _SCHEDULER_STARTED:
            return
        _SCHEDULER_STARTED = True
        t = threading.Thread(target=_auto_backup_loop, daemon=True, name='HnNAutoBackupScheduler')
        t.start()
