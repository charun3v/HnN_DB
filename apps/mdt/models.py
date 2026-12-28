from datetime import date, datetime, time
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from patients.models import Patient
from core.models import Department, PhaseTag
from clinical.models import Encounter


class DiscussionPurpose(models.Model):
    purpose_id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=200, unique=True)
    display_order = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblMDTDiscussionPurpose'
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name


class MDTPanelMember(models.Model):
    member_id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=200, unique=True)
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True)
    specialty = models.CharField(max_length=150, blank=True, null=True)
    display_order = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblMDTPanelMember'
        ordering = ['display_order', 'name']

    def __str__(self):
        if self.department:
            return f"{self.name} ({self.department.name})"
        if self.specialty:
            return f"{self.name} ({self.specialty})"
        return self.name


class MDTDefaultSchedule(models.Model):
    """Singleton configuration for weekly MDT meeting day, lock deadline, and quorum minimum."""
    WEEKDAY_CHOICES = [
        (0, 'Monday'),
        (1, 'Tuesday'),
        (2, 'Wednesday'),
        (3, 'Thursday'),
        (4, 'Friday'),
        (5, 'Saturday'),
        (6, 'Sunday'),
    ]
    schedule_id = models.AutoField(primary_key=True)
    meeting_weekday = models.PositiveSmallIntegerField(choices=WEEKDAY_CHOICES, default=2)  # Wednesday
    lock_time = models.TimeField(default=time(9, 0), help_text="Cutoff time on MDT date after which non-admin editing locks")
    quorum_min_specialties = models.PositiveSmallIntegerField(default=3)
    notes = models.CharField(max_length=255, blank=True, null=True)
    updated_by = models.CharField(max_length=100, blank=True, null=True)
    updated_on = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'tblMDTDefaultSchedule'

    @classmethod
    def get_settings(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return f"MDT Schedule: {self.get_meeting_weekday_display()} (Lock {self.lock_time.strftime('%H:%M')}, Quorum ≥{self.quorum_min_specialties})"


class MDTYearSequence(models.Model):
    year = models.PositiveIntegerField(primary_key=True)
    last_seq = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = 'tblMDTYearSequence'

    @classmethod
    def next_mdt_id(cls, for_date=None):
        if isinstance(for_date, str) and for_date.strip():
            try:
                for_date = date.fromisoformat(for_date.strip()[:10])
            except ValueError:
                for_date = date.today()
        yr = (for_date or date.today()).year
        obj, _ = cls.objects.get_or_create(year=yr, defaults={'last_seq': 0})
        obj.last_seq += 1
        obj.save(update_fields=['last_seq'])
        return f"HNN-MDT-{yr}-{obj.last_seq:03d}"


class MDTConsensus(models.Model):
    """
    Head & Neck MDT case & consensus record.
    Multiple discussions per patient allowed (Baseline, Post-NAST, Post-Op, Recurrence, etc.).
    Business rule: if an open MDT ('Draft' or 'Scheduled') exists for a patient, it must be
    completed ('Approved') or marked 'Not Done' (Admin/SubAdmin with reason) before starting a new one.
    """
    STATUS_CHOICES = [
        ('Draft', 'Draft'),
        ('Scheduled', 'Scheduled'),
        ('Approved', 'Approved'),
        ('Not Done', 'Not Done'),
    ]

    mdt_id_pk = models.BigAutoField(primary_key=True)
    mdt_id = models.CharField(max_length=50, unique=True, blank=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='mdt_cases')
    encounter = models.ForeignKey(Encounter, on_delete=models.SET_NULL, null=True, blank=True, related_name='mdt_cases')
    phase_tag = models.ForeignKey(PhaseTag, on_delete=models.SET_NULL, null=True, blank=True)
    purpose = models.ForeignKey(DiscussionPurpose, on_delete=models.SET_NULL, null=True, blank=True)

    date_mdt_planned = models.DateField(null=True, blank=True, verbose_name="Planned MDT Date")
    date_mdt_conducted = models.DateField(null=True, blank=True, verbose_name="Date MDT Conducted")

    clinical_summary = models.TextField(blank=True, null=True, verbose_name="Case Summary for MDT")
    mdt_discussion = models.TextField(blank=True, null=True, verbose_name="MDT Discussion")
    consensus = models.TextField(blank=True, null=True, verbose_name="MDT Consensus / Recommendation")
    followup_actions = models.TextField(blank=True, null=True, verbose_name="Follow-up Actions")

    attendee_users = models.ManyToManyField(User, blank=True, related_name='attended_hnn_mdts')
    panel_members = models.ManyToManyField(MDTPanelMember, blank=True, related_name='attended_hnn_mdts')
    attendees_text = models.TextField(blank=True, null=True, verbose_name="Additional Attendees")

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Draft', db_index=True)

    # Not Done tracking (Admin / SubAdmin only with required reason)
    not_done_reason = models.TextField(blank=True, null=True)
    not_done_by = models.CharField(max_length=100, blank=True, null=True)
    not_done_on = models.DateTimeField(null=True, blank=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    approved_by = models.CharField(max_length=100, blank=True, null=True)
    approved_on = models.DateTimeField(null=True, blank=True)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblMDTConsensus'
        ordering = ['-date_mdt_planned', '-mdt_id_pk']

    def save(self, *args, **kwargs):
        if not self.mdt_id:
            self.mdt_id = MDTYearSequence.next_mdt_id(self.date_mdt_planned or date.today())
        super().save(*args, **kwargs)

    @property
    def is_open(self):
        return self.status in ('Draft', 'Scheduled')

    @property
    def is_approved(self):
        return self.status == 'Approved'

    @property
    def is_not_done(self):
        return self.status == 'Not Done'

    def get_lock_status(self, user=None):
        from core.permissions import is_admin_or_subadmin
        cfg = MDTDefaultSchedule.get_settings()
        lock_t = cfg.lock_time or time(9, 0)
        lock_str = lock_t.strftime('%I:%M %p')
        is_priv = is_admin_or_subadmin(user) if user else False

        if self.status == 'Approved':
            return {
                'is_locked': not is_priv,
                'is_finalized': True,
                'can_edit': is_priv,
                'badge_text': 'Approved (Finalized)',
                'badge_class': 'badge-approved',
                'lock_time_str': lock_str,
            }
        if self.status == 'Not Done':
            return {
                'is_locked': True,
                'is_finalized': True,
                'can_edit': is_priv,
                'badge_text': 'Marked Not Done',
                'badge_class': 'badge-not-done',
                'lock_time_str': lock_str,
            }
        if self.status == 'Draft' or not self.date_mdt_planned:
            return {
                'is_locked': False,
                'is_finalized': False,
                'can_edit': True,
                'badge_text': 'Draft (Open)',
                'badge_class': 'badge-draft',
                'lock_time_str': lock_str,
            }

        tz = timezone.get_current_timezone()
        deadline = timezone.make_aware(datetime.combine(self.date_mdt_planned, lock_t), tz)
        deadline_passed = timezone.localtime() > deadline
        return {
            'is_locked': deadline_passed and not is_priv,
            'is_finalized': False,
            'can_edit': (not deadline_passed) or is_priv,
            'deadline_passed': deadline_passed,
            'badge_text': (
                f"Scheduled (Lock {lock_str} passed)"
                if deadline_passed
                else f"Scheduled (Editable till {self.date_mdt_planned.strftime('%d-%b')} {lock_str})"
            ),
            'badge_class': 'badge-locked' if deadline_passed else 'badge-scheduled',
            'lock_time_str': lock_str,
        }

    def get_quorum_analysis(self):
        """
        Evaluates multidisciplinary quorum strictly from Department reference lookups
        marked counts_for_quorum=True using selected attendee_users and panel_members.
        """
        cfg = MDTDefaultSchedule.get_settings()
        min_req = cfg.quorum_min_specialties or 3
        quorum_depts = list(
            Department.objects.filter(is_active=True, counts_for_quorum=True).order_by('display_order', 'name')
        )
        present_dept_ids = set()
        if self.pk:
            for u in self.attendee_users.select_related('profile__department').all():
                prof = getattr(u, 'profile', None)
                if prof and prof.department_id:
                    present_dept_ids.add(prof.department_id)
            for pm in self.panel_members.select_related('department').all():
                if pm.department_id:
                    present_dept_ids.add(pm.department_id)

        specialties = []
        present_names = []
        missing_names = []
        for d in quorum_depts:
            present = d.department_id in present_dept_ids
            specialties.append({
                'department_id': d.department_id,
                'name': d.name,
                'short': d.short_code or d.name,
                'present': present,
            })
            if present:
                present_names.append(d.short_code or d.name)
            else:
                missing_names.append(d.short_code or d.name)

        present_count = len(present_names)
        total_count = len(quorum_depts)
        quorum_met = present_count >= min_req
        return {
            'specialties': specialties,
            'present_count': present_count,
            'total_count': total_count,
            'min_required': min_req,
            'quorum_met': quorum_met,
            'present_names': present_names,
            'missing_names': missing_names,
            'status_label': (
                f"Quorum Met ({present_count}/{total_count}, min {min_req})"
                if quorum_met
                else f"Quorum Incomplete ({present_count}/{total_count}, min {min_req})"
            ),
        }

    def __str__(self):
        return f"{self.mdt_id} - {self.patient.pt_name} ({self.status})"


class MDTConsensusVersion(models.Model):
    """Immutable revision snapshot for post-approval edits to MDTConsensus."""
    version_id = models.BigAutoField(primary_key=True)
    consensus = models.ForeignKey(MDTConsensus, on_delete=models.CASCADE, related_name='versions')
    version_number = models.PositiveIntegerField(default=1)
    edited_by = models.CharField(max_length=100)
    edited_on = models.DateTimeField(default=timezone.now)
    edit_reason = models.TextField(blank=True, null=True)
    previous_data = models.JSONField(default=dict)
    new_data = models.JSONField(default=dict)
    changed_fields = models.JSONField(default=list)

    class Meta:
        db_table = 'tblMDTConsensusVersion'
        ordering = ['-version_number', '-edited_on']

    def __str__(self):
        return f"{self.consensus.mdt_id} v{self.version_number} by {self.edited_by}"
