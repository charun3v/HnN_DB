from django.urls import path
from investigations import views

urlpatterns = [
    path('patient/<str:mr_no>/', views.investigations_hub_view, name='investigations_hub'),
    path('patient/<str:mr_no>/procedure/new/', views.procedure_form_view, name='procedure_create'),
    path('patient/<str:mr_no>/procedure/<int:procedure_id>/edit/', views.procedure_form_view, name='procedure_edit'),
    path('patient/<str:mr_no>/blood/new/', views.blood_form_view, name='blood_create'),
    path('patient/<str:mr_no>/blood/<int:blood_id>/edit/', views.blood_form_view, name='blood_edit'),
    path('patient/<str:mr_no>/imaging/new/', views.imaging_form_view, name='imaging_create'),
    path('patient/<str:mr_no>/imaging/<int:imaging_id>/edit/', views.imaging_form_view, name='imaging_edit'),
    path('patient/<str:mr_no>/pathology/new/', views.pathology_form_view, name='pathology_create'),
    path('patient/<str:mr_no>/pathology/<int:path_id>/edit/', views.pathology_form_view, name='pathology_edit'),
    path('patient/<str:mr_no>/molecular/new/', views.molecular_form_view, name='molecular_create'),
    path('patient/<str:mr_no>/molecular/<int:molecular_id>/edit/', views.molecular_form_view, name='molecular_edit'),
    path('patient/<str:mr_no>/echo/new/', views.echo_form_view, name='echo_create'),
    path('patient/<str:mr_no>/echo/<int:echo_id>/edit/', views.echo_form_view, name='echo_edit'),
]
