from django.utils import timezone
from core.models import AuditLog


def log_action(user, action, table_affected='', record_ref='', notes='',
               field_name=None, old_value=None, new_value=None, reason=None):
    username = 'system'
    full_name = 'System'
    if user and getattr(user, 'is_authenticated', False):
        username = user.username
        profile = getattr(user, 'profile', None)
        full_name = profile.display_name if profile else (user.get_full_name() or user.username)
    return AuditLog.objects.create(
        log_datetime=timezone.now(),
        username=username,
        full_name=full_name,
        action=action,
        table_affected=table_affected,
        record_ref=str(record_ref) if record_ref is not None else '',
        notes=notes,
        field_name=field_name,
        old_value=str(old_value) if old_value is not None else None,
        new_value=str(new_value) if new_value is not None else None,
        reason=reason,
    )
