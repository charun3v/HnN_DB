from datetime import date
from django.db import models
from django.utils import timezone
from patients.models import Patient
from clinical.models import Encounter
from systemic.models import ResponseStatus


class DiseaseStatus(models.Model):
    disease_status_id = models.IntegerField(primary_key=True)
    status_name = models.CharField(max_length=100)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblDiseaseStatus'
        ordering = ['display_order']

    def __str__(self):
        return self.status_name


class FollowUpContactType(models.Model):
    contact_type_id = models.IntegerField(primary_key=True)
    contact_type = models.CharField(max_length=100)
    is_proxy = models.BooleanField(default=False)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblFollowUpContactType'
        ordering = ['display_order']

    def __str__(self):
        return self.contact_type


class ProxyStatus(models.Model):
    proxy_status_id = models.IntegerField(primary_key=True)
    status_name = models.CharField(max_length=100)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblProxyStatus'
        ordering = ['display_order']

    def __str__(self):
        return self.status_name


class RecurrenceSite(models.Model):
    recurrence_site_id = models.IntegerField(primary_key=True)
    site_name = models.CharField(max_length=100)
    site_category = models.CharField(max_length=100, blank=True, null=True)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblRecurrenceSite'
        ordering = ['display_order']

    def __str__(self):
        return self.site_name


class CauseOfDeath(models.Model):
    cause_of_death_id = models.IntegerField(primary_key=True)
    cause_name = models.CharField(max_length=150)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblCauseOfDeath'
        ordering = ['display_order']

    def __str__(self):
        return self.cause_name


class FollowUpStatus(models.Model):
    VITAL_CHOICES = [
        ('Alive', 'Alive'),
        ('Dead', 'Deceased'),
        ('LTFU', 'Lost to Follow-Up'),
    ]

    follow_up_status_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='follow_up_records')
    disease_episode = models.ForeignKey('treatment_planning.DiseaseEpisode', on_delete=models.SET_NULL, null=True, blank=True, related_name='followup_records')
    encounter = models.ForeignKey(Encounter, on_delete=models.SET_NULL, null=True, blank=True, related_name='followup_records')
    follow_up_date = models.DateField(default=date.today)
    next_follow_up_date = models.DateField(null=True, blank=True)

    contact_type = models.ForeignKey(FollowUpContactType, on_delete=models.SET_NULL, null=True, blank=True)
    proxy_status = models.ForeignKey(ProxyStatus, on_delete=models.SET_NULL, null=True, blank=True)
    vital_status = models.CharField(max_length=20, choices=VITAL_CHOICES, default='Alive')
    date_of_death = models.DateField(null=True, blank=True)
    cause_of_death = models.ForeignKey(CauseOfDeath, on_delete=models.SET_NULL, null=True, blank=True)

    disease_status = models.ForeignKey(DiseaseStatus, on_delete=models.SET_NULL, null=True, blank=True)
    response_status = models.ForeignKey(ResponseStatus, on_delete=models.SET_NULL, null=True, blank=True)

    recurrence_detected = models.BooleanField(default=False)
    date_of_recurrence = models.DateField(null=True, blank=True)
    recurrence_confirmed_by = models.CharField(max_length=150, blank=True, null=True)
    recurrence_local = models.BooleanField(default=False)
    recurrence_nodal = models.BooleanField(default=False)
    recurrence_distant = models.BooleanField(default=False)
    second_primary = models.BooleanField(default=False)
    recurrence_sites = models.ManyToManyField(RecurrenceSite, blank=True, related_name='followup_records')
    recurrence_treatment_plan = models.TextField(blank=True, null=True)

    # H&N Late Toxicity / Functional Status
    swallowing_status = models.CharField(max_length=120, blank=True, null=True)
    speech_voice_status = models.CharField(max_length=120, blank=True, null=True)
    late_toxicity_notes = models.TextField(blank=True, null=True)
    notes = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblFollowUpStatus'
        ordering = ['-follow_up_date', '-follow_up_status_id']

    def __str__(self):
        ds = self.disease_status.status_name if self.disease_status else self.vital_status
        return f"FU ({self.follow_up_date}) - {self.patient.pt_name} [{ds}]"


class FollowUpInvestigationLink(models.Model):
    link_id = models.BigAutoField(primary_key=True)
    follow_up = models.ForeignKey(FollowUpStatus, on_delete=models.CASCADE, related_name='investigation_links')
    investigation_type = models.CharField(max_length=40)  # blood, imaging, pathology, molecular, echo
    investigation_id = models.BigIntegerField()
    notes = models.CharField(max_length=200, blank=True, null=True)

    class Meta:
        db_table = 'tblFollowUpInvestigationLink'
