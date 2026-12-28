from django.urls import path
from followup import views

urlpatterns = [
    path('patient/<str:mr_no>/', views.followup_list_view, name='followup_list'),
    path('patient/<str:mr_no>/new/', views.followup_form_view, name='followup_create'),
    path('patient/<str:mr_no>/<int:followup_id>/edit/', views.followup_form_view, name='followup_edit'),
]
