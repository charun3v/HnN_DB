from django.urls import path
from clinical import views
from patients import pdf_reports

urlpatterns = [
    path('patient/<str:mr_no>/history/', views.history_detail_view, name='history_detail'),
    path('patient/<str:mr_no>/encounters/', views.encounter_list_view, name='encounter_list'),
    path('patient/<str:mr_no>/encounters/new/', views.encounter_create_view, name='encounter_create'),
    path('encounter/<int:clinical_id>/', views.encounter_edit_view, name='encounter_edit'),
    path('encounter/<int:clinical_id>/pdf/', pdf_reports.examination_pdf_view, name='examination_pdf'),
    path('encounter/<int:clinical_id>/svg-toggle/', views.encounter_svg_toggle_api, name='encounter_svg_toggle'),
    path('encounter/<int:clinical_id>/carry-forward/', views.encounter_carry_forward_view, name='encounter_carry_forward'),

    path('patient/<str:mr_no>/diagnosis/', views.diagnosis_view, name='diagnosis_list'),
    path('patient/<str:mr_no>/diagnosis/<int:diagnosis_id>/', views.diagnosis_view, name='diagnosis_edit'),

    path('patient/<str:mr_no>/surgeries/', views.surgery_list_view, name='surgery_list'),
    path('patient/<str:mr_no>/surgeries/new/', views.surgery_form_view, name='surgery_create'),
    path('patient/<str:mr_no>/surgeries/<int:surgery_id>/edit/', views.surgery_form_view, name='surgery_edit'),
    path('patient/<str:mr_no>/surgeries/<int:surgery_id>/pdf/', pdf_reports.operative_pdf_view, name='operative_pdf'),
]
