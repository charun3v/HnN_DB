from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'
    verbose_name = 'Core Platform, RBAC & Lookups'

    def ready(self):
        try:
            from core.backup_service import start_auto_backup_scheduler
            start_auto_backup_scheduler()
        except Exception:
            pass
