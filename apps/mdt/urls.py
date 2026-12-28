from django.urls import path
from mdt import views
from patients import pdf_reports

urlpatterns = [
    path('by-date/', views.mdt_by_date_view, name='mdt_by_date'),
    path('schedule-settings/', views.mdt_schedule_settings_view, name='mdt_schedule_settings'),
    path('launch/<str:mr_no>/', views.mdt_launch_view, name='mdt_launch'),
    path('patient/<str:mr_no>/', views.mdt_patient_history_view, name='mdt_patient_history'),
    path('patient/<str:mr_no>/new/', views.mdt_create_view, name='mdt_create'),
    path('case/<int:mdt_pk>/', views.mdt_detail_view, name='mdt_detail'),
    path('case/<int:mdt_pk>/live/', views.live_presentation_view, name='mdt_live'),
    path('case/<int:mdt_pk>/pdf/', pdf_reports.mdt_full_pdf_view, name='mdt_pdf'),
]
