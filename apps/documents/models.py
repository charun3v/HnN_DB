import os
from datetime import date
from django.db import models
from django.utils import timezone
from django.contrib.auth.models import User
from patients.models import Patient


def _safe_segment(val):
    return "".join(c if c.isalnum() or c in ('-', '_') else '_' for c in str(val))


def patient_document_upload_path(instance, filename):
    return os.path.join('private', _safe_segment(instance.patient.mr_no), _safe_segment(instance.category.lower()), filename)


def clinical_photo_upload_path(instance, filename):
    return os.path.join(
        'clinical_photos',
        _safe_segment(instance.patient.mr_no),
        _safe_segment(instance.module.lower()),
        _safe_segment(str(instance.object_id)),
        filename,
    )


class PatientDocument(models.Model):
    CATEGORY_CHOICES = [
        ('clinical_photo', 'Clinical Examination Photo'),
        ('radiology_scan', 'Radiology / MRI / CT / PET-CT'),
        ('pathology_report', 'Pathology / Cytology Report'),
        ('operative_video', 'Surgical / Endoscopy Video'),
        ('consent_form', 'Informed Consent Form'),
        ('mdt_summary', 'MDT Tumour Board Summary'),
        ('rt_plan', 'Radiotherapy / Brachy Plan'),
        ('discharge_summary', 'Discharge Summary'),
        ('other', 'Other Document'),
    ]

    document_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='documents')
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, default='other')
    title = models.CharField(max_length=200)
    file = models.FileField(upload_to=patient_document_upload_path)
    file_type = models.CharField(max_length=100, blank=True, null=True)
    file_size_bytes = models.BigIntegerField(default=0)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    uploaded_on = models.DateTimeField(default=timezone.now)
    notes = models.TextField(blank=True, null=True)
    is_confidential = models.BooleanField(default=True)

    class Meta:
        db_table = 'tblPatientDocuments'
        ordering = ['-uploaded_on']

    def __str__(self):
        return f"{self.get_category_display()} - {self.title} ({self.patient.mr_no})"

    @property
    def filename(self):
        return os.path.basename(self.file.name) if self.file else ""

    @property
    def file_extension(self):
        ext = os.path.splitext(self.filename)[1].lower()
        return ext[1:] if ext.startswith('.') else ext

    @property
    def is_image(self):
        return self.file_extension in ('jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp')

    @property
    def is_pdf(self):
        return self.file_extension == 'pdf'

    @property
    def file_size_formatted(self):
        b = self.file_size_bytes or 0
        if b < 1024:
            return f"{b} B"
        if b < 1024 * 1024:
            return f"{b / 1024:.1f} KB"
        return f"{b / (1024 * 1024):.1f} MB"


class ClinicalPhoto(models.Model):
    """
    Reusable protected photo attachments for:
    Clinical Findings, Surgery, EBRT, Brachytherapy (clinical & plan), Weekly RT FU, Follow-Up.
    """
    MODULE_CHOICES = [
        ('clinical', 'Clinical Findings'),
        ('surgery', 'Surgery'),
        ('ebrt', 'Radiotherapy - EBRT'),
        ('brachy', 'Radiotherapy - Brachytherapy'),
        ('weekly_rt', 'Weekly RT Follow-Up'),
        ('followup', 'Follow-Up'),
    ]
    PHOTO_CATEGORY_CHOICES = [
        ('clinical', 'Clinical Picture'),
        ('plan', 'Treatment / Brachy Plan Picture'),
        ('intraop', 'Intra-operative Picture'),
        ('toxicity', 'Toxicity / Reaction Picture'),
        ('other', 'Other'),
    ]

    photo_id = models.BigAutoField(primary_key=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='module_photos')
    module = models.CharField(max_length=30, choices=MODULE_CHOICES, db_index=True)
    object_id = models.BigIntegerField(db_index=True)
    photo_category = models.CharField(max_length=30, choices=PHOTO_CATEGORY_CHOICES, default='clinical')
    caption = models.CharField(max_length=255, blank=True, null=True)
    taken_date = models.DateField(default=date.today, null=True, blank=True)
    file = models.FileField(upload_to=clinical_photo_upload_path)
    uploaded_by = models.CharField(max_length=100, blank=True, null=True)
    uploaded_on = models.DateTimeField(default=timezone.now)
    soft_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = 'tblClinicalPhotos'
        ordering = ['-uploaded_on']
        indexes = [
            models.Index(fields=['module', 'object_id', 'soft_deleted']),
        ]

    def __str__(self):
        return f"{self.get_module_display()} #{self.object_id} [{self.get_photo_category_display()}]"

    @property
    def filename(self):
        return os.path.basename(self.file.name) if self.file else ""

    @property
    def is_image(self):
        ext = os.path.splitext(self.filename)[1].lower().lstrip('.')
        return ext in ('jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp')
