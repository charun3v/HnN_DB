from datetime import date
from django.db import models
from django.utils import timezone
from patients.models import Patient
from core.models import ComplianceReason, TREATMENT_STATUS_CHOICES


# --- Lookups ---

class EBRTIntent(models.Model):
    intent_id = models.IntegerField(primary_key=True)
    intent_name = models.CharField(max_length=100)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblEBRTIntent'
        ordering = ['display_order']

    def __str__(self):
        return self.intent_name


class EBRTTechnique(models.Model):
    technique_id = models.IntegerField(primary_key=True)
    technique_name = models.CharField(max_length=100)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblEBRTTechnique'
        ordering = ['display_order']

    def __str__(self):
        return self.technique_name


class EBRTSite(models.Model):
    site_id = models.IntegerField(primary_key=True)
    site_name = models.CharField(max_length=150)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblEBRTSite'
        ordering = ['display_order', 'site_name']

    def __str__(self):
        return self.site_name


class TreatmentCentre(models.Model):
    centre_id = models.IntegerField(primary_key=True)
    centre_name = models.CharField(max_length=150)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblTreatmentCentre'
        ordering = ['display_order']

    def __str__(self):
        return self.centre_name


class RTMachine(models.Model):
    machine_id = models.IntegerField(primary_key=True)
    machine_name = models.CharField(max_length=150)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblRTMachine'
        ordering = ['display_order']

    def __str__(self):
        return self.machine_name


class InterruptionReason(models.Model):
    reason_id = models.IntegerField(primary_key=True)
    reason_name = models.CharField(max_length=150)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblInterruptionReason'
        ordering = ['display_order']

    def __str__(self):
        return self.reason_name


# --- EBRT Models ---

class EBRTCourse(models.Model):
    ebrt_course_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='ebrt_courses')
    disease_episode = models.ForeignKey('treatment_planning.DiseaseEpisode', on_delete=models.SET_NULL, null=True, blank=True, related_name='ebrt_courses')
    course_number = models.PositiveSmallIntegerField(default=1)
    intent = models.ForeignKey(EBRTIntent, on_delete=models.SET_NULL, null=True, blank=True)
    technique = models.ForeignKey(EBRTTechnique, on_delete=models.SET_NULL, null=True, blank=True)
    treatment_centre = models.ForeignKey(TreatmentCentre, on_delete=models.SET_NULL, null=True, blank=True)
    rt_machine = models.ForeignKey(RTMachine, on_delete=models.SET_NULL, null=True, blank=True)

    sim_date = models.DateField(null=True, blank=True, verbose_name="Simulation Date")
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)

    planned_dose_gy = models.FloatField(null=True, blank=True, verbose_name="Planned Total Dose (Gy)")
    delivered_dose_gy = models.FloatField(null=True, blank=True, verbose_name="Delivered Total Dose (Gy)")
    dose_per_fraction_gy = models.FloatField(null=True, blank=True, verbose_name="Dose/Fraction (Gy)")
    fractions_planned = models.PositiveSmallIntegerField(null=True, blank=True)
    fractions_delivered = models.PositiveSmallIntegerField(null=True, blank=True)

    concurrent_chemo_given = models.BooleanField(default=False)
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
        db_table = 'tblEBRTCourse'
        ordering = ['-start_date', '-ebrt_course_id']

    @property
    def overall_treatment_time_days(self):
        if self.start_date and self.end_date:
            return (self.end_date - self.start_date).days + 1
        return None

    def __str__(self):
        tech = self.technique.technique_name if self.technique else "EBRT"
        return f"EBRT #{self.course_number} ({tech}, {self.delivered_dose_gy or self.planned_dose_gy or '—'} Gy) - {self.patient.pt_name}"


class EBRTCourseSite(models.Model):
    course_site_id = models.BigAutoField(primary_key=True)
    ebrt_course = models.ForeignKey(EBRTCourse, on_delete=models.CASCADE, related_name='sites')
    site = models.ForeignKey(EBRTSite, on_delete=models.CASCADE)
    dose_gy = models.FloatField(null=True, blank=True)
    fractions = models.PositiveSmallIntegerField(null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        db_table = 'tblEBRTCourseSite'


class EBRTInterruption(models.Model):
    interruption_id = models.BigAutoField(primary_key=True)
    ebrt_course = models.ForeignKey(EBRTCourse, on_delete=models.CASCADE, related_name='interruptions')
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    gap_days = models.PositiveSmallIntegerField(null=True, blank=True)
    reason = models.ForeignKey(InterruptionReason, on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        db_table = 'tblEBRTInterruption'


# --- Simple Head & Neck Brachytherapy Module ---

class BrachyCourse(models.Model):
    """
    Simplified Head & Neck Brachytherapy module.
    Can be delivered standalone, BEFORE EBRT, or AFTER EBRT.
    Supports uploading Clinical and Plan pictures via ClinicalPhoto (module='brachy').
    """
    TIMING_CHOICES = [
        ('STANDALONE', 'Standalone'),
        ('BEFORE_EBRT', 'Before EBRT'),
        ('AFTER_EBRT', 'After EBRT / Boost'),
    ]

    brachy_course_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='brachy_courses')
    disease_episode = models.ForeignKey('treatment_planning.DiseaseEpisode', on_delete=models.SET_NULL, null=True, blank=True, related_name='brachy_courses')
    course_number = models.PositiveSmallIntegerField(default=1)
    linked_ebrt = models.ForeignKey(EBRTCourse, on_delete=models.SET_NULL, null=True, blank=True, related_name='linked_brachy_courses')
    timing_relative_to_ebrt = models.CharField(max_length=20, choices=TIMING_CHOICES, default='AFTER_EBRT')

    site = models.CharField(max_length=200, blank=True, null=True, help_text="e.g. Oral Tongue, Buccal Mucosa, FOM, Nasopharynx")
    technique = models.CharField(max_length=150, blank=True, null=True, help_text="e.g. Interstitial HDR, Surface Mould, Intracavitary")
    number_of_planes = models.PositiveSmallIntegerField(
        default=1,
        verbose_name="Number of Planes",
        help_text="1, 2, 3, ...",
    )
    dose_prescribed_gy = models.FloatField(null=True, blank=True, verbose_name="Total Dose Prescribed (Gy)")
    dose_per_fraction_gy = models.FloatField(null=True, blank=True, verbose_name="Dose per Fraction (Gy)")
    fractions_planned = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="Fractions Planned")
    fractions_delivered = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="Fractions Delivered")

    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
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
        db_table = 'tblBrachyCourse'
        ordering = ['-start_date', '-brachy_course_id']

    def __str__(self):
        return f"Brachy #{self.course_number} ({self.number_of_planes} plane(s), {self.dose_prescribed_gy or '—'} Gy) - {self.patient.pt_name}"


# --- Weekly Radiotherapy Follow-Up Module ---

TOXICITY_GRADE_CHOICES = [
    (None, 'Not Recorded'),
    (0, 'Grade 0 (None)'),
    (1, 'Grade 1 (Mild)'),
    (2, 'Grade 2 (Moderate)'),
    (3, 'Grade 3 (Severe)'),
    (4, 'Grade 4 (Life-threatening)'),
]

FEEDING_TUBE_CHOICES = [
    ('None', 'None (Oral)'),
    ('NG', 'NG Tube'),
    ('PEG', 'PEG Tube'),
    ('Jejunostomy', 'Feeding Jejunostomy'),
]


class WeeklyRTFollowUp(models.Model):
    """Weekly review during EBRT / Brachytherapy with CTCAE/RTOG toxicities, weight, feeding tube & photos."""
    weekly_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='weekly_rt_reviews')
    disease_episode = models.ForeignKey('treatment_planning.DiseaseEpisode', on_delete=models.SET_NULL, null=True, blank=True, related_name='weekly_rt_reviews')
    ebrt_course = models.ForeignKey(EBRTCourse, on_delete=models.SET_NULL, null=True, blank=True, related_name='weekly_reviews')
    brachy_course = models.ForeignKey(BrachyCourse, on_delete=models.SET_NULL, null=True, blank=True, related_name='weekly_reviews')

    week_number = models.PositiveSmallIntegerField(default=1)
    visit_date = models.DateField(default=date.today)
    fractions_delivered = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="Fractions Delivered to Date")
    dose_delivered_gy = models.FloatField(null=True, blank=True, verbose_name="Dose Delivered to Date (Gy)")
    weight_kg = models.FloatField(null=True, blank=True, verbose_name="Weight (kg)")

    # CTCAE / RTOG Toxicity Grades
    mucositis_grade = models.PositiveSmallIntegerField(null=True, blank=True, choices=[(i, f'Grade {i}') for i in range(5)])
    dermatitis_grade = models.PositiveSmallIntegerField(null=True, blank=True, choices=[(i, f'Grade {i}') for i in range(5)])
    dysphagia_grade = models.PositiveSmallIntegerField(null=True, blank=True, choices=[(i, f'Grade {i}') for i in range(5)])
    pain_grade = models.PositiveSmallIntegerField(null=True, blank=True, choices=[(i, f'Grade {i}') for i in range(5)])
    xerostomia_grade = models.PositiveSmallIntegerField(null=True, blank=True, choices=[(i, f'Grade {i}') for i in range(5)])
    voice_grade = models.PositiveSmallIntegerField(null=True, blank=True, choices=[(i, f'Grade {i}') for i in range(5)])

    feeding_tube = models.CharField(max_length=30, choices=FEEDING_TUBE_CHOICES, default='None')
    treatment_interruption = models.BooleanField(default=False)
    gap_days = models.PositiveSmallIntegerField(null=True, blank=True)
    interruption_reason = models.CharField(max_length=255, blank=True, null=True)
    notes = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblWeeklyRTFollowUp'
        ordering = ['week_number', 'visit_date', 'weekly_id']

    def __str__(self):
        return f"Week {self.week_number} RT FU ({self.visit_date}) - {self.patient.pt_name}"
