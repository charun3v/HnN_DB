from django.urls import path
from systemic import views

urlpatterns = [
    path('patient/<str:mr_no>/', views.systemic_hub_view, name='systemic_hub'),
    path('patient/<str:mr_no>/<str:therapy_type>/new/', views.systemic_course_form_view, name='systemic_course_create'),
    path('patient/<str:mr_no>/<str:therapy_type>/<int:course_id>/edit/', views.systemic_course_form_view, name='systemic_course_edit'),
]
