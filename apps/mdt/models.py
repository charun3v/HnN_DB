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


class MDTPriority(models.Model):
    """Configurable lookup for MDT priority (Routine, Urgent)."""
    priority_id = models.AutoField(primary_key=True)
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=80)
    color_class = models.CharField(max_length=40, blank=True, default='badge-draft')
    display_order = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblMDTPriority'
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name


class MDTStatusLookup(models.Model):
    """Configurable lookup for MDT statuses (Draft, Scheduled, Discussed / Awaiting Approval, Approved, Deferred, Rescheduled, Not Done, Cancelled)."""
    status_id = models.AutoField(primary_key=True)
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=100)
    is_open = models.BooleanField(default=True)
    requires_reason = models.BooleanField(default=False)
    color_class = models.CharField(max_length=40, blank=True, default='badge-draft')
    display_order = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblMDTStatus'
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name


class MDTCloseReason(models.Model):
    """Configurable lookup for MDT Not Done / Deferred / Rescheduled / Cancelled reasons."""
    reason_id = models.AutoField(primary_key=True)
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=150)
    display_order = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblMDTCloseReason'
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
    """Singleton configuration for weekly MDT suggestion, same-day cut-off time (default 12:00 noon), and quorum minimum."""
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
    meeting_weekday = models.PositiveSmallIntegerField(choices=WEEKDAY_CHOICES, default=2)
    lock_time = models.TimeField(
        default=time(12, 0),
        help_text="Same-day cut-off time managed by Admin/SubAdmin (default 12:00 noon).",
    )
    quorum_min_specialties = models.PositiveSmallIntegerField(default=3)
    notes = models.CharField(max_length=255, blank=True, null=True)
    updated_by = models.CharField(max_length=100, blank=True, null=True)
    updated_on = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'tblMDTDefaultSchedule'

    @classmethod
    def get_settings(cls):
        obj, _ = cls.objects.get_or_create(pk=1, defaults={'lock_time': time(12, 0)})
        return obj

    def __str__(self):
        return f"MDT Schedule: Suggested {self.get_meeting_weekday_display()} (Cut-off {self.lock_time.strftime('%H:%M')}, Quorum ≥{self.quorum_min_specialties})"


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


OPEN_MDT_STATUSES = ('Draft', 'Scheduled', 'Discussed / Awaiting Approval', 'Deferred', 'Rescheduled')
CLOSED_MDT_STATUSES = ('Approved', 'Not Done', 'Cancelled')


class MDTConsensus(models.Model):
    """
    Enhanced Head & Neck MDT case & consensus record.
    - If an open MDT exists for the patient, it must be closed (Approved / Not Done / Cancelled)
      by a Consultant, Admin, or SubAdmin before opening another one.
    - Incomplete MDT NEVER blocks unrelated clinical/treatment documentation.
    - Same-day & future MDT dates allowed; cut-off default 12:00 noon (Admin/SubAdmin configurable).
    """
    STATUS_CHOICES = [
        ('Draft', 'Draft'),
        ('Scheduled', 'Scheduled'),
        ('Discussed / Awaiting Approval', 'Discussed / Awaiting Approval'),
        ('Approved', 'Approved'),
        ('Deferred', 'Deferred'),
        ('Rescheduled', 'Rescheduled'),
        ('Not Done', 'Not Done'),
        ('Cancelled', 'Cancelled'),
    ]

    mdt_id_pk = models.BigAutoField(primary_key=True)
    mdt_id = models.CharField(max_length=50, unique=True, blank=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='mdt_cases')
    diagnosis = models.ForeignKey('clinical.Diagnosis', on_delete=models.SET_NULL, null=True, blank=True, related_name='mdt_cases')
    disease_episode = models.ForeignKey('treatment_planning.DiseaseEpisode', on_delete=models.SET_NULL, null=True, blank=True, related_name='mdt_cases')
    treatment_plan = models.ForeignKey('treatment_planning.TreatmentPlan', on_delete=models.SET_NULL, null=True, blank=True, related_name='mdt_cases')
    treatment_phase = models.ForeignKey('treatment_planning.TreatmentPhase', on_delete=models.SET_NULL, null=True, blank=True, related_name='mdt_cases')
    encounter = models.ForeignKey(Encounter, on_delete=models.SET_NULL, null=True, blank=True, related_name='mdt_cases')
    phase_tag = models.ForeignKey(PhaseTag, on_delete=models.SET_NULL, null=True, blank=True)
    purpose = models.ForeignKey(DiscussionPurpose, on_delete=models.SET_NULL, null=True, blank=True)
    priority = models.ForeignKey(MDTPriority, on_delete=models.SET_NULL, null=True, blank=True)

    date_mdt_planned = models.DateField(null=True, blank=True, verbose_name="Planned MDT Date", db_index=True)
    date_mdt_conducted = models.DateField(null=True, blank=True, verbose_name="Date MDT Conducted")

    clinical_question = models.TextField(blank=True, null=True, verbose_name="Specific Clinical Question")
    clinical_summary = models.TextField(blank=True, null=True, verbose_name="Case Summary for MDT")
    mdt_discussion = models.TextField(blank=True, null=True, verbose_name="MDT Discussion")
    consensus = models.TextField(blank=True, null=True, verbose_name="MDT Consensus / Recommendation")
    followup_actions = models.TextField(blank=True, null=True, verbose_name="Follow-up Actions")
    recommendation_action = models.CharField(
        max_length=50,
        blank=True,
        default='',
        help_text="NEW_PLAN, REVISE_PLAN, CHECKPOINT, INVESTIGATIONS, OBSERVATION",
    )

    attendee_users = models.ManyToManyField(User, blank=True, related_name='attended_hnn_mdts')
    panel_members = models.ManyToManyField(MDTPanelMember, blank=True, related_name='attended_hnn_mdts')
    attendees_text = models.TextField(blank=True, null=True, verbose_name="Additional Attendees")

    status = models.CharField(max_length=40, choices=STATUS_CHOICES, default='Draft', db_index=True)
    status_lookup = models.ForeignKey(MDTStatusLookup, on_delete=models.SET_NULL, null=True, blank=True)

    # Urgent same-day addition after cut-off
    urgent_override = models.BooleanField(default=False)
    urgent_reason = models.CharField(max_length=255, blank=True, null=True)

    # Close / Defer / Reschedule / Cancel reasons
    close_reason_lookup = models.ForeignKey(MDTCloseReason, on_delete=models.SET_NULL, null=True, blank=True)
    not_done_reason = models.TextField(blank=True, null=True)
    not_done_by = models.CharField(max_length=100, blank=True, null=True)
    not_done_on = models.DateTimeField(null=True, blank=True)
    status_change_reason = models.TextField(blank=True, null=True)

    # Immutable raising metadata
    raised_by = models.CharField(max_length=100, blank=True, null=True)
    raised_by_role = models.CharField(max_length=100, blank=True, null=True)
    raised_by_dept = models.CharField(max_length=150, blank=True, null=True)
    raised_at = models.DateTimeField(default=timezone.now, db_index=True)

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
        indexes = [
            models.Index(fields=['patient', 'status', 'soft_deleted']),
            models.Index(fields=['date_mdt_planned', 'status']),
        ]

    def save(self, *args, **kwargs):
        if not self.mdt_id:
            self.mdt_id = MDTYearSequence.next_mdt_id(self.date_mdt_planned or date.today())
        if not self.raised_by and self.entered_by:
            self.raised_by = self.entered_by
        super().save(*args, **kwargs)

    @property
    def is_open(self):
        return self.status in OPEN_MDT_STATUSES

    @property
    def is_approved(self):
        return self.status == 'Approved'

    @property
    def is_not_done(self):
        return self.status == 'Not Done'

    @property
    def is_overdue(self):
        return self.is_open and bool(self.date_mdt_planned) and self.date_mdt_planned < timezone.localdate()

    @property
    def is_urgent(self):
        return bool(self.priority and 'urgent' in self.priority.name.lower())

    def get_lock_status(self, user=None):
        from core.permissions import is_admin_or_subadmin, can_mdt_approve
        cfg = MDTDefaultSchedule.get_settings()
        lock_t = cfg.lock_time or time(12, 0)
        lock_str = lock_t.strftime('%I:%M %p')
        is_priv = is_admin_or_subadmin(user) if user else False
        is_cons = can_mdt_approve(user) if user else False

        if self.status == 'Approved':
            return {
                'is_locked': not is_priv,
                'is_finalized': True,
                'can_edit': is_priv,
                'badge_text': 'Approved (Finalized)',
                'badge_class': 'badge-approved',
                'lock_time_str': lock_str,
            }
        if self.status in ('Not Done', 'Cancelled'):
            return {
                'is_locked': not is_priv,
                'is_finalized': True,
                'can_edit': is_priv,
                'badge_text': f'Closed ({self.status})',
                'badge_class': 'badge-not-done',
                'lock_time_str': lock_str,
            }
        if self.status == 'Draft' or not self.date_mdt_planned:
            return {
                'is_locked': False,
                'is_finalized': False,
                'can_edit': True,
                'badge_text': f'{self.status} (Open)',
                'badge_class': 'badge-draft',
                'lock_time_str': lock_str,
            }

        tz = timezone.get_current_timezone()
        deadline = timezone.make_aware(datetime.combine(self.date_mdt_planned, lock_t), tz)
        deadline_passed = timezone.localtime() > deadline
        return {
            'is_locked': False,  # Consultants/Admin/SubAdmin can always close an open MDT!
            'is_finalized': False,
            'can_edit': True if (not deadline_passed or is_cons or is_priv) else False,
            'deadline_passed': deadline_passed,
            'badge_text': (
                f"{self.status} (Cut-off {lock_str} passed)"
                if deadline_passed
                else f"{self.status} (Cut-off {self.date_mdt_planned.strftime('%d-%b')} {lock_str})"
            ),
            'badge_class': 'badge-locked' if deadline_passed else 'badge-scheduled',
            'lock_time_str': lock_str,
        }

    def get_quorum_analysis(self):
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

        specialties, present_names, missing_names = [], [], []
        for d in quorum_depts:
            present = d.department_id in present_dept_ids
            specialties.append({'department_id': d.department_id, 'name': d.name, 'short': d.short_code or d.name, 'present': present})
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
