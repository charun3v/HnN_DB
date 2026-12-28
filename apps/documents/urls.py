from django.urls import path
from documents import views

urlpatterns = [
    path('patient/<str:mr_no>/', views.document_list_view, name='document_list'),
    path('doc/<int:doc_id>/download/', views.document_download_view, name='document_download'),
    path('doc/<int:doc_id>/delete/', views.document_delete_view, name='document_delete'),
    path('photo/<int:photo_id>/', views.photo_view, name='clinical_photo_view'),
    path('photo/<int:photo_id>/delete/', views.photo_delete_view, name='clinical_photo_delete'),
]
