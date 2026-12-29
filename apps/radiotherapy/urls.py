from django.urls import path
from radiotherapy import views

urlpatterns = [
    path('scheduler-settings/', views.scheduler_settings_view, name='scheduler_settings'),
    path('api/scheduler/<str:mr_no>/', views.scheduler_lookup_api, name='scheduler_lookup_api'),
    path('patient/<str:mr_no>/', views.radiotherapy_hub_view, name='radiotherapy_hub'),
    path('patient/<str:mr_no>/ebrt/new/', views.ebrt_form_view, name='ebrt_create'),
    path('patient/<str:mr_no>/ebrt/<int:ebrt_course_id>/edit/', views.ebrt_form_view, name='ebrt_edit'),
    path('patient/<str:mr_no>/brachy/new/', views.brachy_form_view, name='brachy_create'),
    path('patient/<str:mr_no>/brachy/<int:brachy_course_id>/edit/', views.brachy_form_view, name='brachy_edit'),
    path('patient/<str:mr_no>/weekly/new/', views.weekly_rt_form_view, name='weekly_rt_create'),
    path('patient/<str:mr_no>/weekly/<int:weekly_id>/edit/', views.weekly_rt_form_view, name='weekly_rt_edit'),
]
