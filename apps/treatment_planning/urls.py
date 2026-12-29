from django.urls import path
from treatment_planning import views

urlpatterns = [
    path('worklists/', views.worklists_hub_view, name='worklists_hub'),
    path('form-config/', views.form_config_view, name='form_config'),
    path('research-export/', views.research_export_view, name='research_export'),
    path('patient/<str:mr_no>/', views.treatment_journey_view, name='treatment_journey'),
    path('patient/<str:mr_no>/add-treatment/', views.add_treatment_dispatch_view, name='add_treatment_dispatch'),
    path('patient/<str:mr_no>/other-tx/new/', views.other_treatment_form_view, name='other_tx_create'),
    path('patient/<str:mr_no>/other-tx/<int:other_tx_id>/edit/', views.other_treatment_form_view, name='other_tx_edit'),
    path('patient/<str:mr_no>/episode/new/', views.episode_create_view, name='episode_create'),
    path('patient/<str:mr_no>/staging/new/', views.staging_create_view, name='staging_create'),
    path('patient/<str:mr_no>/plan/new/', views.plan_create_view, name='plan_create'),
    path('patient/<str:mr_no>/retro-link/', views.retrospective_link_view, name='retro_link'),
    path('plan/<int:plan_id>/approve/', views.plan_approve_view, name='plan_approve'),
    path('plan/<int:plan_id>/revise/', views.plan_revise_view, name='plan_revise'),
    path('version/<int:version_id>/phase/add/', views.phase_add_view, name='phase_add'),
    path('phase/<int:phase_id>/component/add/', views.component_add_to_phase_view, name='component_add'),
    path('phase/<int:phase_id>/checkpoint/', views.checkpoint_resolve_view, name='checkpoint_resolve'),
    path('component/<int:component_id>/status/', views.component_status_update_view, name='component_status_update'),
]
