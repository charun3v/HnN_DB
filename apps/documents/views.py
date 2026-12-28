import mimetypes
import os
from datetime import date
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import FileResponse, Http404
from django.conf import settings

from patients.models import Patient
from documents.models import PatientDocument, ClinicalPhoto
from core.audit import log_action


def save_uploaded_photos(request, patient, module, object_id, default_category='clinical', field_name='photos'):
    """Reusable helper to attach multiple uploaded photos to any clinical/surgery/RT/FU record."""
    files = request.FILES.getlist(field_name)
    category = request.POST.get(f'{field_name}_category', default_category) or default_category
    caption = request.POST.get(f'{field_name}_caption', '').strip() or None
    taken_date = request.POST.get(f'{field_name}_date') or date.today()
    count = 0
    for f in files:
        ClinicalPhoto.objects.create(
            patient=patient,
            module=module,
            object_id=object_id,
            photo_category=category,
            caption=caption,
            taken_date=taken_date,
            file=f,
            uploaded_by=request.user.username if request.user.is_authenticated else 'system',
        )
        count += 1
    return count


@login_required
def document_list_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    if request.method == 'POST' and request.FILES.get('file'):
        f = request.FILES['file']
        doc = PatientDocument.objects.create(
            patient=patient,
            category=request.POST.get('category', 'other'),
            title=request.POST.get('title', '').strip() or f.name,
            file=f,
            file_type=f.content_type or mimetypes.guess_type(f.name)[0] or '',
            file_size_bytes=f.size,
            uploaded_by=request.user,
            notes=request.POST.get('notes', '').strip() or None,
        )
        log_action(request.user, 'UPLOAD', 'tblPatientDocuments', doc.document_id, f'Uploaded {doc.title} for {patient.mr_no}')
        messages.success(request, f'Document "{doc.title}" uploaded.')
        return redirect('document_list', mr_no=mr_no)

    docs = patient.documents.all()
    photos = patient.module_photos.filter(soft_deleted=False)
    return render(request, 'documents/document_list.html', {
        'patient': patient,
        'documents': docs,
        'photos': photos,
        'categories': PatientDocument.CATEGORY_CHOICES,
    })


@login_required
def document_download_view(request, doc_id):
    doc = get_object_or_404(PatientDocument, pk=doc_id)
    if not doc.file or not os.path.exists(doc.file.path):
        raise Http404
    inline = request.GET.get('inline') == '1'
    return FileResponse(open(doc.file.path, 'rb'), as_attachment=not inline, filename=doc.filename)


@login_required
def document_delete_view(request, doc_id):
    doc = get_object_or_404(PatientDocument, pk=doc_id)
    mr_no = doc.patient_id
    if request.method == 'POST':
        doc.delete()
        log_action(request.user, 'DELETE', 'tblPatientDocuments', doc_id, f'Deleted document {doc.title}')
        messages.success(request, 'Document deleted.')
    return redirect('document_list', mr_no=mr_no)


@login_required
def photo_view(request, photo_id):
    photo = get_object_or_404(ClinicalPhoto, pk=photo_id, soft_deleted=False)
    if not photo.file or not os.path.exists(photo.file.path):
        raise Http404
    ctype, _ = mimetypes.guess_type(photo.file.path)
    return FileResponse(open(photo.file.path, 'rb'), content_type=ctype or 'application/octet-stream')


@login_required
def photo_delete_view(request, photo_id):
    photo = get_object_or_404(ClinicalPhoto, pk=photo_id)
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or f'/documents/patient/{photo.patient_id}/'
    if request.method == 'POST':
        photo.soft_deleted = True
        photo.save(update_fields=['soft_deleted'])
        log_action(request.user, 'DELETE', 'tblClinicalPhotos', photo_id, f'Removed photo from {photo.module} #{photo.object_id}')
        messages.success(request, 'Photo removed.')
    return redirect(next_url)
