from django.urls import path
from . import views

urlpatterns = [
    path('simulate-attack', views.simulate_attack, name='security-simulate-attack'),
    path('status', views.status, name='security-status'),
    path('posture', views.posture, name='security-posture'),
]
