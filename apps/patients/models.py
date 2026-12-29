from django.db import models
from django.utils import timezone
from datetime import date
from core.models import State, District, Consultant

SEX_CHOICES = [
    ('Male', 'Male'),
    ('Female', 'Female'),
    ('Other', 'Other'),
]


class Patient(models.Model):
    """Central Patient Master Record for Head & Neck Oncology."""
    mr_no = models.CharField(
        max_length=64,
        primary_key=True,
        verbose_name="MR No.",
        help_text="Unique Medical Record Identifier",
    )
    pt_name = models.CharField(max_length=200, verbose_name="Patient Name")
    sex = models.CharField(max_length=20, choices=SEX_CHOICES, default='Male')
    date_of_birth = models.DateField(null=True, blank=True, verbose_name="Date of Birth")
    dob_is_estimated = models.BooleanField(default=False, verbose_name="DOB Estimated?")
    date_of_registration = models.DateField(default=date.today, verbose_name="Registration Date")

    phone = models.CharField(max_length=30, verbose_name="Primary Phone")
    phone_alternate = models.CharField(max_length=30, blank=True, null=True, verbose_name="Alternate Phone")

    address = models.TextField(blank=True, null=True)
    state = models.ForeignKey(State, on_delete=models.SET_NULL, null=True, blank=True)
    district = models.ForeignKey(District, on_delete=models.SET_NULL, null=True, blank=True)
    pincode = models.CharField(max_length=20, blank=True, null=True)
    digipin = models.CharField(max_length=50, blank=True, null=True)
    country = models.CharField(max_length=100, default='India')

    primary_consultant = models.ForeignKey(
        Consultant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='primary_patients',
        verbose_name="Primary Consultant",
    )
    consultants = models.ManyToManyField(
        Consultant,
        blank=True,
        related_name='assigned_patients',
        verbose_name="Assigned Consultants (Multiple / Cross-Department)",
    )
    notes = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblPtDetails'
        ordering = ['-date_of_registration', 'pt_name']

    def __str__(self):
        return f"{self.pt_name} [{self.mr_no}]"

    @property
    def age(self):
        if not self.date_of_birth:
            return None
        today = date.today()
        return today.year - self.date_of_birth.year - (
            (today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day)
        )

    @property
    def current_diagnosis(self):
        return (
            self.diagnoses.filter(is_current=True, soft_deleted=False).first()
            or self.diagnoses.filter(soft_deleted=False).first()
        )

    @property
    def diagnosis_display(self):
        diag = self.current_diagnosis
        if not diag:
            return "Not Staged / Unspecified"
        parts = []
        if diag.primary_site:
            parts.append(str(diag.primary_site))
        if diag.histology:
            parts.append(str(diag.histology))
        elif diag.histology_other:
            parts.append(str(diag.histology_other))
        if diag.stage_text:
            parts.append(f"Stage {diag.stage_text}")
        base = " - ".join(parts) if parts else (diag.diagnosis_description or "Diagnosed")
        other_count = self.diagnoses.filter(soft_deleted=False).exclude(pk=diag.pk).count()
        if other_count > 0:
            return f"{base} (+{other_count} more)"
        return base

    @property
    def open_mdt(self):
        return self.mdt_cases.filter(
            status__in=['Draft', 'Scheduled', 'Discussed / Awaiting Approval', 'Deferred', 'Rescheduled'],
            soft_deleted=False,
        ).order_by('-mdt_id_pk').first()

    @property
    def active_episode(self):
        return (
            self.disease_episodes.filter(soft_deleted=False, is_active_episode=True).order_by('-onset_date', '-episode_id').first()
            or self.disease_episodes.filter(soft_deleted=False).order_by('-onset_date', '-episode_id').first()
        )

    @property
    def all_consultants_display(self):
        items = []
        seen = set()
        if self.primary_consultant:
            dept = f" ({self.primary_consultant.department.short_code or self.primary_consultant.department.name})" if self.primary_consultant.department else ""
            items.append(f"{self.primary_consultant.consultant_name}{dept}")
            seen.add(self.primary_consultant_id)
        for c in self.consultants.select_related('department').all():
            if c.consultant_id not in seen:
                dept = f" ({c.department.short_code or c.department.name})" if c.department else ""
                items.append(f"{c.consultant_name}{dept}")
                seen.add(c.consultant_id)
        return ", ".join(items) if items else "Unassigned"

    @property
    def display_label(self):
        age_str = f", {self.age}y" if self.age is not None else ""
        return f"{self.pt_name} [{self.mr_no}]{age_str}"
