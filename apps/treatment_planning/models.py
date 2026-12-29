from datetime import date
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from patients.models import Patient
from core.models import Consultant, Department, PhaseTag, ComplianceReason, TreatmentStatusLookup


# =====================================================================
# 1. Lookup Tables (All managed via Reference Lookup Manager!)
# =====================================================================

class DiseaseEpisodeType(models.Model):
    episode_type_id = models.AutoField(primary_key=True)
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=120)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblDiseaseEpisodeType'
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name


class TreatmentIntent(models.Model):
    intent_id = models.AutoField(primary_key=True)
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=100)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblPlanTreatmentIntent'
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name


class TreatmentDecisionSource(models.Model):
    source_id = models.AutoField(primary_key=True)
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=120)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblTreatmentDecisionSource'
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name


class TreatmentComponentType(models.Model):
    """Configurable treatment modality/checkpoint types used in phases & templates."""
    MODALITY_GROUP_CHOICES = [
        ('nast', 'Neoadjuvant / Induction Systemic'),
        ('surgery', 'Surgery'),
        ('ebrt', 'External Beam Radiotherapy'),
        ('concurrent', 'Concurrent Systemic Therapy'),
        ('brachy', 'Brachytherapy'),
        ('adjuvant', 'Adjuvant / Palliative Systemic'),
        ('checkpoint', 'Reassessment / Decision Checkpoint'),
        ('mdt', 'MDT Discussion'),
        ('observation', 'Observation / Supportive Care'),
        ('other', 'Other'),
    ]
    component_type_id = models.AutoField(primary_key=True)
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=150)
    modality_group = models.CharField(max_length=30, choices=MODALITY_GROUP_CHOICES, default='other')
    is_checkpoint = models.BooleanField(default=False)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblTreatmentComponentType'
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name


class PlanRevisionReason(models.Model):
    reason_id = models.AutoField(primary_key=True)
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=150)
    is_clinician_directed = models.BooleanField(default=True)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblPlanRevisionReason'
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name


class TreatmentProtocolTemplate(models.Model):
    """
    Predefined configurable treatment pathway templates.
    Editing or deactivating a template never alters existing patient plans.
    """
    template_id = models.AutoField(primary_key=True)
    code = models.CharField(max_length=60, unique=True)
    name = models.CharField(max_length=200)
    default_intent = models.ForeignKey(TreatmentIntent, on_delete=models.SET_NULL, null=True, blank=True)
    description = models.CharField(max_length=255, blank=True, null=True)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblTreatmentProtocolTemplate'
        ordering = ['display_order', 'name']

    @property
    def summary_text(self):
        steps = list(self.steps.select_related('component_type').order_by('phase_order', 'component_order'))
        if not steps:
            return self.name
        phases = {}
        for s in steps:
            phases.setdefault(s.phase_order, []).append(s.title or (s.component_type.name if s.component_type else 'Step'))
        return " → ".join(" + ".join(phases[k]) for k in sorted(phases))

    def __str__(self):
        return self.name


class TreatmentProtocolTemplateStep(models.Model):
    """Template steps grouped by phase_order (same phase_order = concurrent/combined phase!)."""
    step_id = models.AutoField(primary_key=True)
    template = models.ForeignKey(TreatmentProtocolTemplate, on_delete=models.CASCADE, related_name='steps')
    phase_order = models.PositiveSmallIntegerField(default=1)
    phase_name = models.CharField(max_length=150)
    component_order = models.PositiveSmallIntegerField(default=1)
    component_type = models.ForeignKey(TreatmentComponentType, on_delete=models.PROTECT)
    title = models.CharField(max_length=150, blank=True, null=True)
    is_optional = models.BooleanField(default=False)
    is_conditional = models.BooleanField(default=False)
    is_decision_checkpoint = models.BooleanField(default=False)
    notes = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        db_table = 'sbtblTreatmentProtocolTemplateStep'
        ordering = ['phase_order', 'component_order', 'step_id']

    def __str__(self):
        return f"{self.template.name} | P{self.phase_order}: {self.title or self.component_type.name}"


# =====================================================================
# 2. Core Longitudinal Models
# =====================================================================

class DiseaseEpisode(models.Model):
    """Separate disease episodes under a patient + diagnosis (Primary, Persistent, Recurrent, Progressive, Metastatic)."""
    episode_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='disease_episodes')
    diagnosis = models.ForeignKey('clinical.Diagnosis', on_delete=models.CASCADE, related_name='disease_episodes')
    episode_type = models.ForeignKey(DiseaseEpisodeType, on_delete=models.SET_NULL, null=True, blank=True)
    episode_number = models.PositiveSmallIntegerField(default=1)
    label = models.CharField(max_length=200, blank=True, null=True)
    onset_date = models.DateField(default=date.today)
    is_active_episode = models.BooleanField(default=True)
    notes = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblDiseaseEpisode'
        ordering = ['-onset_date', '-episode_id']
        indexes = [
            models.Index(fields=['patient', 'soft_deleted']),
            models.Index(fields=['diagnosis', 'is_active_episode']),
        ]

    @property
    def display_title(self):
        et = self.episode_type.name if self.episode_type else "Disease Episode"
        return self.label or f"Episode #{self.episode_number}: {et}"

    def __str__(self):
        return f"{self.patient.mr_no} — {self.display_title} ({self.onset_date})"


class StagingAssessment(models.Model):
    """
    Preserves separate Baseline, Post-NAST, Post-Op pathological, and subsequent staging
    assessments WITHOUT overwriting the original baseline staging.
    """
    assessment_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='staging_assessments')
    diagnosis = models.ForeignKey('clinical.Diagnosis', on_delete=models.CASCADE, related_name='staging_assessments')
    disease_episode = models.ForeignKey(DiseaseEpisode, on_delete=models.SET_NULL, null=True, blank=True, related_name='staging_assessments')
    phase_tag = models.ForeignKey(PhaseTag, on_delete=models.SET_NULL, null=True, blank=True)
    assessment_date = models.DateField(default=date.today)
    staging_prefix = models.CharField(
        max_length=10,
        blank=True,
        default='c',
        help_text="c (clinical), y (post-neoadjuvant), p (pathological), r (recurrent)",
    )
    t_status = models.CharField(max_length=40, blank=True, null=True)
    n_status = models.CharField(max_length=40, blank=True, null=True)
    m_status = models.CharField(max_length=40, blank=True, null=True)
    stage_text = models.CharField(max_length=40, blank=True, null=True)
    p16_status = models.CharField(max_length=30, blank=True, null=True)
    ene_status = models.CharField(max_length=30, blank=True, null=True)
    linked_encounter = models.ForeignKey('clinical.Encounter', on_delete=models.SET_NULL, null=True, blank=True)
    linked_surgery = models.ForeignKey('clinical.SurgeryRecord', on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.TextField(blank=True, null=True)
    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblStagingAssessment'
        ordering = ['assessment_date', 'assessment_id']

    @property
    def tnm_display(self):
        parts = [p for p in [self.t_status, self.n_status, self.m_status] if p]
        txt = " ".join(parts)
        if self.stage_text:
            return f"{txt} (Stage {self.stage_text})".strip()
        return txt or "—"

    def __str__(self):
        return f"{self.patient.mr_no} [{self.phase_tag or 'Staging'}] {self.tnm_display}"


class TreatmentPlan(models.Model):
    """Master Treatment Plan header linked to Diagnosis + Disease Episode."""
    PLAN_STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('PROPOSED_MDT', 'Proposed from MDT (Awaiting Confirmation)'),
        ('ACTIVE', 'Active'),
        ('REVISED', 'Revised / Superseded'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
    ]

    plan_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='treatment_plans')
    diagnosis = models.ForeignKey('clinical.Diagnosis', on_delete=models.CASCADE, related_name='treatment_plans')
    disease_episode = models.ForeignKey(DiseaseEpisode, on_delete=models.CASCADE, related_name='treatment_plans')
    plan_title = models.CharField(max_length=200, blank=True, null=True)

    intent = models.ForeignKey(TreatmentIntent, on_delete=models.SET_NULL, null=True, blank=True)
    decision_date = models.DateField(default=date.today)
    decision_source = models.ForeignKey(TreatmentDecisionSource, on_delete=models.SET_NULL, null=True, blank=True)
    linked_mdt = models.ForeignKey('mdt.MDTConsensus', on_delete=models.SET_NULL, null=True, blank=True, related_name='generated_plans')
    source_template = models.ForeignKey(TreatmentProtocolTemplate, on_delete=models.SET_NULL, null=True, blank=True)

    responsible_consultant = models.ForeignKey(Consultant, on_delete=models.SET_NULL, null=True, blank=True)
    responsible_department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True)
    status = models.CharField(max_length=20, choices=PLAN_STATUS_CHOICES, default='DRAFT', db_index=True)
    status_lookup = models.ForeignKey(TreatmentStatusLookup, on_delete=models.SET_NULL, null=True, blank=True)
    is_retrospective = models.BooleanField(default=False, help_text="True if created retroactively from historical treatment records.")
    comments = models.TextField(blank=True, null=True)

    created_by = models.CharField(max_length=100, blank=True, null=True)
    created_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    approved_by = models.CharField(max_length=100, blank=True, null=True)
    approved_on = models.DateTimeField(null=True, blank=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblTreatmentPlan'
        ordering = ['-decision_date', '-plan_id']
        indexes = [
            models.Index(fields=['patient', 'status', 'soft_deleted']),
            models.Index(fields=['disease_episode', 'soft_deleted']),
        ]

    @property
    def active_version(self):
        return (
            self.versions.filter(is_active=True).order_by('-version_number').first()
            or self.versions.order_by('-version_number').first()
        )

    @property
    def original_version(self):
        return (
            self.versions.filter(is_original=True).order_by('version_number').first()
            or self.versions.order_by('version_number').first()
        )

    @property
    def pathway_summary(self):
        av = self.active_version
        return av.derived_pathway_summary if av else (self.plan_title or "No pathway defined")

    def __str__(self):
        return f"Plan #{self.plan_id} — {self.patient.mr_no} ({self.get_status_display()})"


class TreatmentPlanVersion(models.Model):
    """Immutable version history separating Original Plan vs Revised Plan(s)."""
    version_id = models.BigAutoField(primary_key=True)
    plan = models.ForeignKey(TreatmentPlan, on_delete=models.CASCADE, related_name='versions')
    version_number = models.PositiveIntegerField(default=1)
    is_original = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, db_index=True)
    effective_date = models.DateField(default=date.today)

    previous_version = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='revisions')
    revision_reason = models.ForeignKey(PlanRevisionReason, on_delete=models.SET_NULL, null=True, blank=True)
    revision_notes = models.TextField(blank=True, null=True)
    linked_encounter = models.ForeignKey('clinical.Encounter', on_delete=models.SET_NULL, null=True, blank=True)
    linked_mdt = models.ForeignKey('mdt.MDTConsensus', on_delete=models.SET_NULL, null=True, blank=True)

    pathway_snapshot = models.TextField(blank=True, null=True, help_text="Cached readable pathway summary generated from phases/components.")
    created_by = models.CharField(max_length=100, blank=True, null=True)
    created_on = models.DateTimeField(default=timezone.now)
    approved_by = models.CharField(max_length=100, blank=True, null=True)
    approved_on = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'tblTreatmentPlanVersion'
        unique_together = ('plan', 'version_number')
        ordering = ['-version_number']

    @property
    def derived_pathway_summary(self):
        phases = list(self.phases.prefetch_related('components__component_type').order_by('phase_order', 'phase_id'))
        if not phases:
            return self.pathway_snapshot or "Custom (no phases yet)"
        parts = []
        for ph in phases:
            comps = [c.display_name for c in ph.components.filter(soft_deleted=False).order_by('component_order', 'component_id')]
            if comps:
                parts.append(" + ".join(comps))
            else:
                parts.append(ph.phase_name)
        return " → ".join(parts)

    def refresh_snapshot(self):
        self.pathway_snapshot = self.derived_pathway_summary
        self.save(update_fields=['pathway_snapshot'])

    def __str__(self):
        tag = "Original" if self.is_original else f"v{self.version_number}"
        return f"Plan #{self.plan_id} [{tag}]"


class TreatmentPhase(models.Model):
    """Grouped treatment phase (supports simultaneous/concurrent modalities inside one phase!)."""
    phase_id = models.BigAutoField(primary_key=True)
    version = models.ForeignKey(TreatmentPlanVersion, on_delete=models.CASCADE, related_name='phases')
    phase_order = models.PositiveSmallIntegerField(default=1)
    phase_name = models.CharField(max_length=150)

    is_conditional = models.BooleanField(default=False)
    is_decision_checkpoint = models.BooleanField(default=False)
    checkpoint_resolved = models.BooleanField(default=False)
    checkpoint_date = models.DateField(null=True, blank=True)
    checkpoint_response = models.CharField(max_length=60, blank=True, null=True)
    checkpoint_outcome = models.TextField(blank=True, null=True)
    linked_encounter = models.ForeignKey('clinical.Encounter', on_delete=models.SET_NULL, null=True, blank=True)
    linked_mdt = models.ForeignKey('mdt.MDTConsensus', on_delete=models.SET_NULL, null=True, blank=True, related_name='treatment_phases')
    notes = models.TextField(blank=True, null=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblTreatmentPhase'
        ordering = ['phase_order', 'phase_id']

    @property
    def derived_status(self):
        comps = list(self.components.filter(soft_deleted=False))
        if not comps:
            if self.is_decision_checkpoint:
                return 'Completed' if self.checkpoint_resolved else 'Pending Decision'
            return 'Planned'
        statuses = {c.effective_status for c in comps}
        if statuses == {'COMPLETED'}:
            return 'Completed'
        if 'ONGOING' in statuses:
            return 'Ongoing'
        if 'ON_HOLD' in statuses:
            return 'On Hold'
        if 'DISCONTINUED' in statuses:
            return 'Discontinued'
        if 'SCHEDULED' in statuses:
            return 'Scheduled'
        if 'NOT_STARTED' in statuses:
            return 'Not Started'
        if 'CANCELLED' in statuses and len(statuses) == 1:
            return 'Cancelled'
        if 'COMPLETED' in statuses:
            return 'Ongoing'
        return 'Planned'

    def __str__(self):
        return f"P{self.phase_order}: {self.phase_name}"


class TreatmentComponent(models.Model):
    """
    Individual planned/conditional treatment component inside a phase.
    Links cleanly to existing clinical treatment records (zero duplicate forms!).
    """
    component_id = models.BigAutoField(primary_key=True)
    phase = models.ForeignKey(TreatmentPhase, on_delete=models.CASCADE, related_name='components')
    component_order = models.PositiveSmallIntegerField(default=1)
    component_type = models.ForeignKey(TreatmentComponentType, on_delete=models.PROTECT)
    title = models.CharField(max_length=200, blank=True, null=True)
    intent = models.ForeignKey(TreatmentIntent, on_delete=models.SET_NULL, null=True, blank=True)
    is_optional = models.BooleanField(default=False)

    status_code = models.CharField(max_length=30, default='PLANNED')
    status_lookup = models.ForeignKey(TreatmentStatusLookup, on_delete=models.SET_NULL, null=True, blank=True)
    compliance_reason = models.ForeignKey(ComplianceReason, on_delete=models.SET_NULL, null=True, blank=True)
    compliance_notes = models.TextField(blank=True, null=True)

    planned_start_date = models.DateField(null=True, blank=True)
    actual_start_date = models.DateField(null=True, blank=True)
    completion_date = models.DateField(null=True, blank=True)
    outcome_summary = models.CharField(max_length=255, blank=True, null=True)
    notes = models.TextField(blank=True, null=True)

    # Explicit relational links to EXISTING treatment/clinical records
    surgery = models.ForeignKey('clinical.SurgeryRecord', on_delete=models.SET_NULL, null=True, blank=True, related_name='plan_components')
    nast_course = models.ForeignKey('systemic.NASTCourse', on_delete=models.SET_NULL, null=True, blank=True, related_name='plan_components')
    ebrt_course = models.ForeignKey('radiotherapy.EBRTCourse', on_delete=models.SET_NULL, null=True, blank=True, related_name='plan_components')
    concurrent_course = models.ForeignKey('systemic.ConcurrentChemoCourse', on_delete=models.SET_NULL, null=True, blank=True, related_name='plan_components')
    brachy_course = models.ForeignKey('radiotherapy.BrachyCourse', on_delete=models.SET_NULL, null=True, blank=True, related_name='plan_components')
    adjuvant_course = models.ForeignKey('systemic.AdjuvantSASTCourse', on_delete=models.SET_NULL, null=True, blank=True, related_name='plan_components')
    encounter = models.ForeignKey('clinical.Encounter', on_delete=models.SET_NULL, null=True, blank=True, related_name='plan_components')
    mdt_case = models.ForeignKey('mdt.MDTConsensus', on_delete=models.SET_NULL, null=True, blank=True, related_name='plan_components')
    followup_record = models.ForeignKey('followup.FollowUpStatus', on_delete=models.SET_NULL, null=True, blank=True, related_name='plan_components')

    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblTreatmentComponent'
        ordering = ['component_order', 'component_id']

    @property
    def display_name(self):
        return self.title or self.component_type.name

    @property
    def linked_record(self):
        for attr in ('nast_course', 'surgery', 'ebrt_course', 'concurrent_course', 'brachy_course', 'adjuvant_course', 'encounter', 'mdt_case', 'followup_record'):
            val = getattr(self, attr, None)
            if val is not None:
                return val
        return None

    @property
    def effective_status(self):
        """Derives Treatment Journey status from linked actual record whenever possible."""
        if self.status_code in ('CANCELLED', 'SUPERSEDED'):
            return self.status_code
        if self.nast_course_id and self.nast_course:
            return self.nast_course.status
        if self.ebrt_course_id and self.ebrt_course:
            return self.ebrt_course.status
        if self.concurrent_course_id and self.concurrent_course:
            return self.concurrent_course.status
        if self.brachy_course_id and self.brachy_course:
            return self.brachy_course.status
        if self.adjuvant_course_id and self.adjuvant_course:
            return self.adjuvant_course.status
        if self.surgery_id and self.surgery:
            return 'COMPLETED' if self.surgery.surgery_date else 'SCHEDULED'
        if self.mdt_case_id and self.mdt_case:
            if self.mdt_case.status == 'Approved':
                return 'COMPLETED'
            if self.mdt_case.status in ('Cancelled', 'Not Done'):
                return 'CANCELLED'
            return 'SCHEDULED' if self.mdt_case.date_mdt_planned else 'PLANNED'
        if self.encounter_id and self.encounter:
            return 'COMPLETED'
        if self.followup_record_id and self.followup_record:
            return 'COMPLETED'
        return self.status_code or 'PLANNED'

    def clean(self):
        """Ensure any linked record belongs to the exact same patient."""
        pt_id = self.phase.version.plan.patient_id if self.phase_id else None
        if not pt_id:
            return
        for attr in ('surgery', 'nast_course', 'ebrt_course', 'concurrent_course', 'brachy_course', 'adjuvant_course', 'encounter', 'mdt_case', 'followup_record'):
            rec = getattr(self, attr, None)
            if rec is not None and getattr(rec, 'patient_id', None) != pt_id:
                raise ValidationError(f"Linked {attr} does not belong to patient {pt_id}.")

    def sync_dates_from_linked(self):
        """Pulls start/end dates and summary from the linked clinical record (read-through helper)."""
        if self.surgery:
            self.actual_start_date = self.surgery.surgery_date
            self.completion_date = self.surgery.surgery_date
            self.status_code = 'COMPLETED' if self.surgery.surgery_date else 'SCHEDULED'
            self.outcome_summary = f"{self.surgery.procedure_name} | Margin: {self.surgery.margin_status or '—'} | DOI: {self.surgery.doi_mm or '—'}mm"
        elif self.nast_course:
            self.actual_start_date = self.nast_course.start_date
            self.completion_date = self.nast_course.end_date
            self.status_code = self.nast_course.status
            self.outcome_summary = f"{self.nast_course.regimen or self.nast_course.regimen_other or 'NAST'} ({self.nast_course.cycles_delivered or 0}/{self.nast_course.cycles_planned or '—'} cyc) {self.nast_course.response_status or ''}".strip()
        elif self.ebrt_course:
            self.actual_start_date = self.ebrt_course.start_date
            self.completion_date = self.ebrt_course.end_date
            self.status_code = self.ebrt_course.status
            self.outcome_summary = f"{self.ebrt_course.technique or 'EBRT'} {self.ebrt_course.delivered_dose_gy or self.ebrt_course.planned_dose_gy or '—'} Gy / {self.ebrt_course.fractions_delivered or self.ebrt_course.fractions_planned or '—'} fx"
        elif self.concurrent_course:
            self.actual_start_date = self.concurrent_course.start_date
            self.completion_date = self.concurrent_course.end_date
            self.status_code = self.concurrent_course.status
            self.outcome_summary = f"{self.concurrent_course.regimen or self.concurrent_course.regimen_other or 'Concurrent'} ({self.concurrent_course.cycles_delivered or 0}/{self.concurrent_course.cycles_planned or '—'} cyc)"
        elif self.brachy_course:
            self.actual_start_date = self.brachy_course.start_date
            self.completion_date = self.brachy_course.end_date
            self.status_code = self.brachy_course.status
            self.outcome_summary = f"{self.brachy_course.number_of_planes} plane(s), {self.brachy_course.dose_prescribed_gy or '—'} Gy / {self.brachy_course.fractions_delivered or self.brachy_course.fractions_planned or '—'} fx ({self.brachy_course.get_timing_relative_to_ebrt_display()})"
        elif self.adjuvant_course:
            self.actual_start_date = self.adjuvant_course.start_date
            self.completion_date = self.adjuvant_course.end_date
            self.status_code = self.adjuvant_course.status
            self.outcome_summary = f"{self.adjuvant_course.regimen or self.adjuvant_course.regimen_other or 'Adj SAST'} ({self.adjuvant_course.cycles_delivered or 0}/{self.adjuvant_course.cycles_planned or '—'} cyc)"

    def __str__(self):
        return f"{self.display_name} [{self.effective_status}]"


class TreatmentModalityLookup(models.Model):
    """Configurable top-level '+ Add Treatment' options (Surgery, Systemic Therapy, Radiotherapy, Nuclear Medicine, Others)."""
    HANDLER_CHOICES = [
        ('surgery', 'Surgery Form'),
        ('systemic', 'Systemic Therapy Module (Gynae-style)'),
        ('radiotherapy', 'Radiotherapy Module (EBRT + Conc + Brachy)'),
        ('other', 'Nuclear Medicine / Other Treatment Form'),
    ]
    modality_id = models.AutoField(primary_key=True)
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=120)
    handler = models.CharField(max_length=30, choices=HANDLER_CHOICES, default='other')
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'sbtblTreatmentModality'
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name


class OtherTreatmentRecord(models.Model):
    """Records Nuclear Medicine (e.g. I-131 ablation, PRRT) & Other configurable treatment modalities."""
    other_tx_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='other_treatments')
    disease_episode = models.ForeignKey(DiseaseEpisode, on_delete=models.SET_NULL, null=True, blank=True, related_name='other_treatments')
    modality = models.ForeignKey(TreatmentModalityLookup, on_delete=models.SET_NULL, null=True, blank=True)
    treatment_date = models.DateField(default=date.today)
    end_date = models.DateField(null=True, blank=True)
    title = models.CharField(max_length=200, verbose_name="Procedure / Agent / Treatment Name")
    dose_details = models.CharField(max_length=150, blank=True, null=True, help_text="e.g. 100 mCi I-131")
    status = models.CharField(max_length=30, default='COMPLETED')
    notes = models.TextField(blank=True, null=True)
    special_notes = models.TextField(blank=True, null=True)
    complications_present = models.BooleanField(null=True, blank=True, default=None)
    complications_notes = models.TextField(blank=True, null=True)

    entered_by = models.CharField(max_length=100, blank=True, null=True)
    entered_on = models.DateTimeField(default=timezone.now)
    last_modified_by = models.CharField(max_length=100, blank=True, null=True)
    last_modified_on = models.DateTimeField(auto_now=True)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblOtherTreatmentRecord'
        ordering = ['treatment_date', 'other_tx_id']

    def __str__(self):
        mod = self.modality.name if self.modality else "Other Treatment"
        return f"{mod}: {self.title} ({self.treatment_date})"


class TreatmentFormFieldConfig(models.Model):
    """Admin-configurable visibility, requirement, label & ordering for treatment forms."""
    FORM_CHOICES = [
        ('surgery', 'Surgery Form'),
        ('other', 'Nuclear Medicine / Other Form'),
        ('ebrt', 'Radiotherapy EBRT Form'),
        ('brachy', 'Brachytherapy Form'),
        ('systemic', 'Systemic Therapy Form'),
    ]
    field_config_id = models.AutoField(primary_key=True)
    form_key = models.CharField(max_length=30, choices=FORM_CHOICES)
    field_name = models.CharField(max_length=80)
    label = models.CharField(max_length=150)
    is_visible = models.BooleanField(default=True)
    is_required = models.BooleanField(default=False)
    display_order = models.IntegerField(default=1)

    class Meta:
        db_table = 'tblTreatmentFormFieldConfig'
        unique_together = ('form_key', 'field_name')
        ordering = ['form_key', 'display_order']

    def __str__(self):
        return f"{self.form_key}.{self.field_name} ({self.label})"
