from django.urls import path
from . import views


urlpatterns = [
    path('', views.home_view, name='home'),
    path('attention/', views.attention_all_view, name='home_attention'),
    path('activity/', views.activity_all_view, name='home_activity'),
]
