from django.urls import path
from . import views

urlpatterns = [
    path('', views.settings_view, name='settings'),
    path('notifications/', views.save_notifications_view, name='settings_save_notifications'),
    path('sessions/<int:pk>/sign-out/', views.sign_out_session_view, name='settings_sign_out_session'),
    path('sessions/sign-out-all/', views.sign_out_all_sessions_view, name='settings_sign_out_all'),
    path('export/', views.export_request_view, name='settings_export'),
    path('export/download/', views.export_download_view, name='settings_export_download'),
]
