from django.urls import path
from patients import views, pdf_reports

urlpatterns = [
    path('search/', views.patient_search_view, name='patient_search'),
    path('register/', views.patient_register_view, name='patient_register'),
    path('<str:mr_no>/edit/', views.patient_register_view, name='patient_edit'),
    path('<str:mr_no>/summary/', views.patient_summary_view, name='patient_summary'),
    path('<str:mr_no>/summary/pdf/', pdf_reports.patient_summary_pdf_view, name='patient_summary_pdf'),
    path('<str:mr_no>/delete/', views.patient_delete_view, name='patient_delete'),
]
