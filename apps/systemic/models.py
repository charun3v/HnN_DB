from datetime import date
from django.db import models
from django.utils import timezone
from patients.models import Patient
from core.models import ComplianceReason, TREATMENT_STATUS_CHOICES
from radiotherapy.models import EBRTCourse


# --- Lookups ---

class ChemoAgent(models.Model):
    AGENT_CLASS_CHOICES = [
        ('Chemotherapy', 'Chemotherapy'),
        ('Targeted', 'Targeted Therapy'),
        ('Immunotherapy', 'Immunotherapy'),
        ('Other', 'Other'),
    ]
    agent_id = models.IntegerField(primary_key=True)
    agent_name = models.CharField(max_length=150)
    agent_class = models.CharField(max_length=50, choices=AGENT_CLASS_CHOICES, default='Chemotherapy')
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblChemoAgent'
        ordering = ['display_order', 'agent_name']

    def __str__(self):
        return f"{self.agent_name} ({self.agent_class})"


class ChemoRegimen(models.Model):
    regimen_id = models.IntegerField(primary_key=True)
    regimen_name = models.CharField(max_length=150)
    regimen_category = models.CharField(max_length=80, blank=True, null=True, help_text="NAST / Concurrent / Adjuvant SAST")
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblChemoRegimen'
        ordering = ['display_order', 'regimen_name']

    def __str__(self):
        return self.regimen_name


class ChemoRoute(models.Model):
    route_id = models.IntegerField(primary_key=True)
    route_name = models.CharField(max_length=80)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblChemoRoute'
        ordering = ['display_order']

    def __str__(self):
        return self.route_name


class DoseUnit(models.Model):
    unit_id = models.IntegerField(primary_key=True)
    unit_name = models.CharField(max_length=50)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblDoseUnit'
        ordering = ['display_order']

    def __str__(self):
        return self.unit_name


class ResponseStatus(models.Model):
    response_id = models.IntegerField(primary_key=True)
    response_name = models.CharField(max_length=100)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblResponseStatus'
        ordering = ['display_order']

    def __str__(self):
        return self.response_name


# --- 1. NAST (Neoadjuvant Systemic Therapy) ---

class NASTCourse(models.Model):
    nast_course_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='nast_courses')
    disease_episode = models.ForeignKey('treatment_planning.DiseaseEpisode', on_delete=models.SET_NULL, null=True, blank=True, related_name='nast_courses')
    course_number = models.PositiveSmallIntegerField(default=1)
    regimen = models.ForeignKey(ChemoRegimen, on_delete=models.SET_NULL, null=True, blank=True)
    regimen_other = models.CharField(max_length=150, blank=True, null=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    cycles_planned = models.PositiveSmallIntegerField(null=True, blank=True)
    cycles_delivered = models.PositiveSmallIntegerField(null=True, blank=True)
    status = models.CharField(max_length=25, choices=TREATMENT_STATUS_CHOICES, default='PLANNED')
    response_status = models.ForeignKey(ResponseStatus, on_delete=models.SET_NULL, null=True, blank=True)
    response_notes = models.TextField(blank=True, null=True)
    compliance_reason = models.ForeignKey(ComplianceReason, on_delete=models.SET_NULL, null=True, blank=True)
    compliance_notes = models.TextField(blank=True, null=True)
    notes = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblNASTCourse'
        ordering = ['-start_date', '-nast_course_id']

    def __str__(self):
        reg = self.regimen.regimen_name if self.regimen else (self.regimen_other or "NAST")
        return f"NAST #{self.course_number} ({reg}) - {self.patient.pt_name}"


class NASTCycle(models.Model):
    cycle_id = models.BigAutoField(primary_key=True)
    course = models.ForeignKey(NASTCourse, on_delete=models.CASCADE, related_name='cycles')
    cycle_number = models.PositiveSmallIntegerField(default=1)
    cycle_date = models.DateField(default=date.today)
    toxicity_notes = models.CharField(max_length=255, blank=True, null=True)
    dose_reduced = models.BooleanField(default=False)
    delayed = models.BooleanField(default=False)
    delay_reason = models.CharField(max_length=200, blank=True, null=True)
    notes = models.TextField(blank=True, null=True)

    class Meta:
        db_table = 'tblNASTCycle'
        ordering = ['cycle_number', 'cycle_date']


class NASTDrug(models.Model):
    drug_id = models.BigAutoField(primary_key=True)
    cycle = models.ForeignKey(NASTCycle, on_delete=models.CASCADE, related_name='drugs')
    agent = models.ForeignKey(ChemoAgent, on_delete=models.SET_NULL, null=True, blank=True)
    agent_other = models.CharField(max_length=120, blank=True, null=True)
    dose = models.FloatField(null=True, blank=True)
    dose_unit = models.ForeignKey(DoseUnit, on_delete=models.SET_NULL, null=True, blank=True)
    route = models.ForeignKey(ChemoRoute, on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.CharField(max_length=200, blank=True, null=True)

    class Meta:
        db_table = 'tblNASTDrug'


# --- 2. Concurrent Systemic Therapy (linked to EBRT, like Gynae) ---

class ConcurrentChemoCourse(models.Model):
    conc_course_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='concurrent_chemo_courses')
    disease_episode = models.ForeignKey('treatment_planning.DiseaseEpisode', on_delete=models.SET_NULL, null=True, blank=True, related_name='concurrent_courses')
    ebrt_course = models.ForeignKey(EBRTCourse, on_delete=models.SET_NULL, null=True, blank=True, related_name='concurrent_courses')
    regimen = models.ForeignKey(ChemoRegimen, on_delete=models.SET_NULL, null=True, blank=True)
    regimen_other = models.CharField(max_length=150, blank=True, null=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    cycles_planned = models.PositiveSmallIntegerField(null=True, blank=True)
    cycles_delivered = models.PositiveSmallIntegerField(null=True, blank=True)
    status = models.CharField(max_length=25, choices=TREATMENT_STATUS_CHOICES, default='PLANNED')
    compliance_reason = models.ForeignKey(ComplianceReason, on_delete=models.SET_NULL, null=True, blank=True)
    compliance_notes = models.TextField(blank=True, null=True)
    notes = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblConcurrentChemoCourse'
        ordering = ['-start_date', '-conc_course_id']

    def __str__(self):
        reg = self.regimen.regimen_name if self.regimen else (self.regimen_other or "Concurrent SAST")
        return f"Concurrent ({reg}) - {self.patient.pt_name}"


class ConcurrentChemoCycle(models.Model):
    cycle_id = models.BigAutoField(primary_key=True)
    course = models.ForeignKey(ConcurrentChemoCourse, on_delete=models.CASCADE, related_name='cycles')
    cycle_number = models.PositiveSmallIntegerField(default=1)
    cycle_date = models.DateField(default=date.today)
    toxicity_notes = models.CharField(max_length=255, blank=True, null=True)
    dose_reduced = models.BooleanField(default=False)
    delayed = models.BooleanField(default=False)
    delay_reason = models.CharField(max_length=200, blank=True, null=True)
    notes = models.TextField(blank=True, null=True)

    class Meta:
        db_table = 'tblConcurrentChemoCycle'
        ordering = ['cycle_number', 'cycle_date']


class ConcurrentChemoDrug(models.Model):
    drug_id = models.BigAutoField(primary_key=True)
    cycle = models.ForeignKey(ConcurrentChemoCycle, on_delete=models.CASCADE, related_name='drugs')
    agent = models.ForeignKey(ChemoAgent, on_delete=models.SET_NULL, null=True, blank=True)
    agent_other = models.CharField(max_length=120, blank=True, null=True)
    dose = models.FloatField(null=True, blank=True)
    dose_unit = models.ForeignKey(DoseUnit, on_delete=models.SET_NULL, null=True, blank=True)
    route = models.ForeignKey(ChemoRoute, on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.CharField(max_length=200, blank=True, null=True)

    class Meta:
        db_table = 'tblConcurrentChemoDrug'


# --- 3. Adjuvant SAST (Adjuvant Systemic Therapy) ---

class AdjuvantSASTCourse(models.Model):
    adj_course_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='adjuvant_sast_courses')
    disease_episode = models.ForeignKey('treatment_planning.DiseaseEpisode', on_delete=models.SET_NULL, null=True, blank=True, related_name='adjuvant_courses')
    course_number = models.PositiveSmallIntegerField(default=1)
    regimen = models.ForeignKey(ChemoRegimen, on_delete=models.SET_NULL, null=True, blank=True)
    regimen_other = models.CharField(max_length=150, blank=True, null=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    cycles_planned = models.PositiveSmallIntegerField(null=True, blank=True)
    cycles_delivered = models.PositiveSmallIntegerField(null=True, blank=True)
    status = models.CharField(max_length=25, choices=TREATMENT_STATUS_CHOICES, default='PLANNED')
    response_status = models.ForeignKey(ResponseStatus, on_delete=models.SET_NULL, null=True, blank=True)
    compliance_reason = models.ForeignKey(ComplianceReason, on_delete=models.SET_NULL, null=True, blank=True)
    compliance_notes = models.TextField(blank=True, null=True)
    notes = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblAdjuvantSASTCourse'
        ordering = ['-start_date', '-adj_course_id']

    def __str__(self):
        reg = self.regimen.regimen_name if self.regimen else (self.regimen_other or "Adjuvant SAST")
        return f"Adjuvant SAST #{self.course_number} ({reg}) - {self.patient.pt_name}"


class AdjuvantSASTCycle(models.Model):
    cycle_id = models.BigAutoField(primary_key=True)
    course = models.ForeignKey(AdjuvantSASTCourse, on_delete=models.CASCADE, related_name='cycles')
    cycle_number = models.PositiveSmallIntegerField(default=1)
    cycle_date = models.DateField(default=date.today)
    toxicity_notes = models.CharField(max_length=255, blank=True, null=True)
    dose_reduced = models.BooleanField(default=False)
    delayed = models.BooleanField(default=False)
    delay_reason = models.CharField(max_length=200, blank=True, null=True)
    notes = models.TextField(blank=True, null=True)

    class Meta:
        db_table = 'tblAdjuvantSASTCycle'
        ordering = ['cycle_number', 'cycle_date']


class AdjuvantSASTDrug(models.Model):
    drug_id = models.BigAutoField(primary_key=True)
    cycle = models.ForeignKey(AdjuvantSASTCycle, on_delete=models.CASCADE, related_name='drugs')
    agent = models.ForeignKey(ChemoAgent, on_delete=models.SET_NULL, null=True, blank=True)
    agent_other = models.CharField(max_length=120, blank=True, null=True)
    dose = models.FloatField(null=True, blank=True)
    dose_unit = models.ForeignKey(DoseUnit, on_delete=models.SET_NULL, null=True, blank=True)
    route = models.ForeignKey(ChemoRoute, on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.CharField(max_length=200, blank=True, null=True)

    class Meta:
        db_table = 'tblAdjuvantSASTDrug'
