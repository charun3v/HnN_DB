from django.urls import path
from core import views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('patient-dashboard/<str:mr_no>/', views.patient_dashboard, name='patient_dashboard'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('register/', views.register_account_view, name='register_account'),
    path('api/districts/', views.api_districts, name='api_districts'),

    path('users/', views.user_list_view, name='user_list'),
    path('users/new/', views.user_form_view, name='user_create'),
    path('users/<int:user_id>/edit/', views.user_form_view, name='user_edit'),
    path('users/<int:user_id>/approve/', views.user_approve_view, name='user_approve'),

    path('roles/', views.role_dashboard_view, name='role_dashboard'),
    path('roles/<int:role_id>/edit/', views.role_edit_view, name='role_edit'),

    path('lookups/', views.lookup_manager_view, name='lookup_manager_default'),
    path('lookups/<str:category>/', views.lookup_manager_view, name='lookup_manager'),

    path('export/', views.export_data_view, name='export_data'),
    path('backup/', views.backup_manager_view, name='backup_manager'),
    path('backup/download/<str:filename>/', views.backup_download_view, name='backup_download'),
    path('audit-log/', views.audit_log_view, name='audit_log'),
]
