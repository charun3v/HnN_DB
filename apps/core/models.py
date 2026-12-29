from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone


class Role(models.Model):
    """Granular RBAC permissions modeled after Gynae sbtblRole + MDT permissions."""
    role_id = models.IntegerField(primary_key=True)
    role_name = models.CharField(max_length=100, unique=True)
    role_description = models.CharField(max_length=255, blank=True, null=True)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    # Core capability flags
    cap_login = models.BooleanField(default=True)
    cap_view_patients = models.BooleanField(default=True)
    cap_register_patient = models.BooleanField(default=False)
    cap_edit_demographics = models.BooleanField(default=False)
    cap_enter_clinical = models.BooleanField(default=False)
    cap_enter_investigations = models.BooleanField(default=False)
    cap_enter_treatment = models.BooleanField(default=False)
    cap_enter_dosimetry = models.BooleanField(default=False)
    cap_enter_followup = models.BooleanField(default=False)
    cap_approve = models.BooleanField(default=False)
    cap_unlock_approved = models.BooleanField(default=False)
    cap_delete_records = models.BooleanField(default=False)
    cap_manage_users = models.BooleanField(default=False)
    cap_manage_roles = models.BooleanField(default=False)
    cap_view_reports = models.BooleanField(default=True)
    cap_export_data = models.BooleanField(default=False)
    # MDT capabilities
    cap_mdt_participate = models.BooleanField(default=True)
    cap_mdt_approve = models.BooleanField(default=False)
    cap_mdt_mark_not_done = models.BooleanField(default=False)
    cap_raise_mdt = models.BooleanField(default=True)
    cap_cancel_reschedule_mdt = models.BooleanField(default=False)
    # Treatment planning & research export capabilities
    cap_view_treatment_plans = models.BooleanField(default=True)
    cap_create_treatment_plans = models.BooleanField(default=False)
    cap_edit_draft_plans = models.BooleanField(default=False)
    cap_approve_treatment_plans = models.BooleanField(default=False)
    cap_revise_treatment_plans = models.BooleanField(default=False)
    cap_manage_templates = models.BooleanField(default=False)
    cap_export_research = models.BooleanField(default=False)

    class Meta:
        db_table = 'sbtblRole'
        ordering = ['display_order', 'role_name']

    def __str__(self):
        return self.role_name


class Department(models.Model):
    """Reference lookup for user departments and MDT specialty quorum tracking."""
    department_id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=150, unique=True)
    short_code = models.CharField(max_length=30, blank=True, null=True)
    counts_for_quorum = models.BooleanField(
        default=False,
        help_text="If checked, this department represents a core specialty for MDT quorum checks.",
    )
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblDepartment'
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name


PREFIX_CHOICES = [
    ('Dr.', 'Dr.'),
    ('Mr', 'Mr'),
    ('Mrs', 'Mrs'),
    ('Miss', 'Miss'),
    ('Ms', 'Ms'),
]


class UserProfile(models.Model):
    """Extends Django auth.User with clinical profile, department, role, and admin approval."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    prefix = models.CharField(max_length=20, choices=PREFIX_CHOICES, default='Dr.', blank=True, null=True)
    role = models.ForeignKey(Role, on_delete=models.SET_NULL, null=True, blank=True, related_name='users')
    department = models.ForeignKey(
        Department,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='users',
        verbose_name="Department",
    )
    designation = models.CharField(max_length=120, blank=True, null=True)
    failed_login_count = models.IntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    last_failed_login = models.DateTimeField(null=True, blank=True)
    is_approved = models.BooleanField(default=True, db_index=True, verbose_name="Approved by Admin")
    approved_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_user_profiles',
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'tblUsers'

    @property
    def display_name(self):
        prefix_str = f"{self.prefix} " if self.prefix else ""
        full = f"{self.user.first_name} {self.user.last_name}".strip()
        if full:
            return f"{prefix_str}{full}".strip()
        return f"{prefix_str}{self.user.username}".strip()

    def __str__(self):
        dept = f" | {self.department.name}" if self.department else ""
        role = self.role.role_name if self.role else 'No Role'
        return f"{self.user.username} ({role}{dept})"


class State(models.Model):
    state_id = models.IntegerField(primary_key=True)
    state_name = models.CharField(max_length=100)

    class Meta:
        db_table = 'tblStates'
        ordering = ['state_name']

    def __str__(self):
        return self.state_name


class District(models.Model):
    district_id = models.IntegerField(primary_key=True)
    district_name = models.CharField(max_length=150)
    state = models.ForeignKey(State, on_delete=models.CASCADE, related_name='districts')

    class Meta:
        db_table = 'tblDistricts'
        ordering = ['district_name']

    def __str__(self):
        return f"{self.district_name} ({self.state.state_name})"


class Consultant(models.Model):
    consultant_id = models.IntegerField(primary_key=True)
    consultant_name = models.CharField(max_length=150)
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'tblConsultant'
        ordering = ['display_order', 'consultant_name']

    def __str__(self):
        return self.consultant_name


class PhaseTag(models.Model):
    """Shared clinical pathway timepoint tag (Baseline, Post-NAST, Post-Op, Pre-RT, Follow-up, Recurrence)."""
    phase_id = models.AutoField(primary_key=True)
    phase_code = models.CharField(max_length=40, unique=True)
    phase_name = models.CharField(max_length=100)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblPhaseTag'
        ordering = ['display_order', 'phase_name']

    def __str__(self):
        return self.phase_name


class AuditLog(models.Model):
    log_id = models.BigAutoField(primary_key=True)
    log_datetime = models.DateTimeField(default=timezone.now)
    username = models.CharField(max_length=100)
    full_name = models.CharField(max_length=150, blank=True, null=True)
    action = models.CharField(max_length=50)
    table_affected = models.CharField(max_length=100, blank=True, null=True)
    record_ref = models.CharField(max_length=100, blank=True, null=True)
    notes = models.TextField(blank=True, null=True)
    field_name = models.CharField(max_length=100, blank=True, null=True)
    old_value = models.TextField(blank=True, null=True)
    new_value = models.TextField(blank=True, null=True)
    reason = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        db_table = 'tblAuditLog'
        ordering = ['-log_datetime']

    def __str__(self):
        return f"[{self.log_datetime.strftime('%Y-%m-%d %H:%M')}] {self.action} on {self.table_affected} by {self.username}"


class ApprovalAudit(models.Model):
    approval_audit_id = models.BigAutoField(primary_key=True)
    form_name = models.CharField(max_length=100)
    record_key = models.CharField(max_length=100)
    mr_no = models.CharField(max_length=64, blank=True, null=True)
    approval_action = models.CharField(max_length=50)
    approver_username = models.CharField(max_length=100)
    approver_full_name = models.CharField(max_length=150, blank=True, null=True)
    approver_role = models.CharField(max_length=100)
    action_on = models.DateTimeField(default=timezone.now)
    requested_by = models.CharField(max_length=100, blank=True, null=True)

    class Meta:
        db_table = 'tblApprovalAudit'
        ordering = ['-action_on']


class AppSetting(models.Model):
    setting_id = models.AutoField(primary_key=True)
    setting_key = models.CharField(max_length=100, unique=True)
    setting_value = models.TextField(blank=True, null=True)

    class Meta:
        db_table = 'tblAppSettings'

    def __str__(self):
        return f"{self.setting_key} = {self.setting_value}"


TREATMENT_STATUS_CHOICES = [
    ('PLANNED', 'Planned'),
    ('SCHEDULED', 'Scheduled'),
    ('ONGOING', 'Ongoing'),
    ('ON_HOLD', 'On Hold'),
    ('COMPLETED', 'Completed'),
    ('NOT_STARTED', 'Not Started'),
    ('DISCONTINUED', 'Discontinued'),
    ('CANCELLED', 'Cancelled'),
    ('SUPERSEDED', 'Superseded'),
]


class TreatmentStatusLookup(models.Model):
    """Configurable lookup table for standardized treatment statuses across all modalities."""
    status_id = models.AutoField(primary_key=True)
    status_code = models.CharField(max_length=40, unique=True)
    status_name = models.CharField(max_length=100)
    requires_reason = models.BooleanField(default=False)
    is_terminal = models.BooleanField(default=False)
    color_class = models.CharField(max_length=40, blank=True, default='badge-draft')
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblTreatmentStatus'
        ordering = ['display_order', 'status_name']

    def __str__(self):
        return self.status_name


class ComplianceReason(models.Model):
    reason_id = models.AutoField(primary_key=True)
    reason_code = models.CharField(max_length=50, unique=True)
    reason_name = models.CharField(max_length=150)
    applicable_to_not_started = models.BooleanField(default=True)
    applicable_to_on_hold = models.BooleanField(default=True)
    applicable_to_discontinued = models.BooleanField(default=True)
    applicable_to_cancelled = models.BooleanField(default=True)
    is_clinician_directed = models.BooleanField(
        default=False,
        help_text="If checked, classified as clinician-directed strategy change rather than patient non-compliance.",
    )
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblComplianceReason'
        ordering = ['display_order', 'reason_name']

    def __str__(self):
        return self.reason_name


class UserRecentPatient(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='recent_patients')
    patient = models.ForeignKey('patients.Patient', on_delete=models.CASCADE, related_name='recent_by_users')
    last_opened_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        db_table = 'tblUserRecentPatients'
        unique_together = ('user', 'patient')
        ordering = ['-last_opened_at']


class BackupConfig(models.Model):
    """Singleton configuration for daily automated dual-folder backups."""
    config_id = models.AutoField(primary_key=True)
    auto_backup_enabled = models.BooleanField(default=False)
    backup_time = models.TimeField(default='22:00', help_text="Daily auto-backup time (24h HH:MM, server local time)")
    folder_1 = models.CharField(max_length=500, blank=True, default='', verbose_name="Backup Folder 1")
    folder_2 = models.CharField(max_length=500, blank=True, default='', verbose_name="Backup Folder 2")
    include_main_data = models.BooleanField(default=True, verbose_name="Main Patient Data Excel")
    include_user_data = models.BooleanField(default=True, verbose_name="User Data Excel")
    include_database = models.BooleanField(default=True, verbose_name="SQLite Database Snapshot")
    include_media = models.BooleanField(default=False, verbose_name="Media / Clinical Photos ZIP")

    last_run_at = models.DateTimeField(null=True, blank=True)
    last_status = models.CharField(max_length=30, blank=True, default='')
    last_message = models.TextField(blank=True, default='')
    updated_by = models.CharField(max_length=100, blank=True, default='')
    updated_on = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'tblBackupConfig'

    @classmethod
    def get_active(cls):
        from django.conf import settings
        import datetime
        obj, created = cls.objects.get_or_create(
            pk=1,
            defaults={
                'backup_time': datetime.time(22, 0),
                'folder_1': str(settings.BACKUP_DIR),
                'folder_2': '',
            },
        )
        return obj

    def __str__(self):
        return f"BackupConfig (Auto={self.auto_backup_enabled} @ {self.backup_time})"


class PrintTemplateConfig(models.Model):
    """
    Admin-configurable printout settings for ALL PDF reports:
    Hospital name/address, fonts, per-section font sizes, line spacing, and page margins.
    """
    TEMPLATE_CHOICES = [
        ('OPERATIVE', 'Operative Details Printout'),
        ('PATIENT_SUMMARY', 'Patient Clinical Summary PDF'),
        ('EXAMINATION', 'Clinical Examination & SVG PDF'),
        ('MDT_REPORT', 'MDT Tumour Board PDF'),
    ]
    FONT_CHOICES = [
        ('Helvetica', 'Helvetica (Sans-serif)'),
        ('Times-Roman', 'Times New Roman (Serif)'),
        ('Courier', 'Courier (Monospace)'),
    ]

    config_id = models.AutoField(primary_key=True)
    template_key = models.CharField(max_length=40, unique=True, choices=TEMPLATE_CHOICES)
    hospital_name = models.CharField(max_length=200, default='Kidwai Memorial Institute of Oncology')
    hospital_address = models.TextField(default='Dr. M. H. Marigowda Road, Bengaluru - 560029, Karnataka, India')

    font_family = models.CharField(max_length=40, choices=FONT_CHOICES, default='Helvetica')
    hospital_font_size = models.FloatField(default=13.0)
    patient_header_font_size = models.FloatField(default=9.5)
    section_heading_font_size = models.FloatField(default=10.5)
    body_font_size = models.FloatField(default=9.0)
    line_spacing = models.FloatField(default=1.35, help_text="Line leading multiplier, e.g. 1.2, 1.35, 1.5")

    margin_top_mm = models.FloatField(default=15.0)
    margin_bottom_mm = models.FloatField(default=15.0)
    margin_left_mm = models.FloatField(default=15.0)
    margin_right_mm = models.FloatField(default=15.0)

    updated_by = models.CharField(max_length=100, blank=True, default='')
    updated_on = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'tblPrintTemplateConfig'
        ordering = ['template_key']

    @classmethod
    def get_for(cls, key):
        obj, _ = cls.objects.get_or_create(template_key=key)
        return obj

    def __str__(self):
        return f"PrintConfig: {self.get_template_key_display()}"
