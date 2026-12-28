import os
import shutil
import zipfile
from datetime import datetime
from django.conf import settings


def get_backup_dir():
    bdir = str(settings.BACKUP_DIR)
    os.makedirs(bdir, exist_ok=True)
    return bdir


def create_backup(include_media=True):
    bdir = get_backup_dir()
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    fname = f"HnN_Backup_{ts}.zip"
    fpath = os.path.join(bdir, fname)
    db_path = str(settings.DATABASES['default']['NAME'])
    with zipfile.ZipFile(fpath, 'w', zipfile.ZIP_DEFLATED) as zf:
        if os.path.exists(db_path):
            zf.write(db_path, arcname='db.sqlite3')
        if include_media and os.path.exists(settings.MEDIA_ROOT):
            for root, _, files in os.walk(settings.MEDIA_ROOT):
                for file in files:
                    full = os.path.join(root, file)
                    rel = os.path.relpath(full, settings.BASE_DIR)
                    zf.write(full, arcname=rel)
    return fname, fpath, os.path.getsize(fpath)


def list_backups():
    bdir = get_backup_dir()
    items = []
    for name in sorted(os.listdir(bdir), reverse=True):
        if name.endswith('.zip'):
            full = os.path.join(bdir, name)
            st = os.stat(full)
            items.append({
                'filename': name,
                'size_mb': round(st.st_size / (1024 * 1024), 2),
                'created_at': datetime.fromtimestamp(st.st_mtime),
            })
    return items
