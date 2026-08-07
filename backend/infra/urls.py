from django.urls import path
from . import views

urlpatterns = [
    path('metrics', views.metrics, name='infra-metrics'),
    path('tenants', views.tenants_list, name='infra-tenants'),
    path('kill-pod', views.kill_pod, name='infra-kill-pod'),
    path('scale', views.scale, name='infra-scale'),
    path('reset-scale', views.reset_scale, name='infra-reset-scale'),
    path('surge', views.surge, name='infra-surge'),
    path('drain', views.drain, name='infra-drain'),
    path('cordon', views.cordon, name='infra-cordon'),
    path('nodes', views.nodes, name='infra-nodes'),
    path('cost', views.cost_report, name='infra-cost'),
    path('drift', views.drift_report, name='infra-drift'),
    path('security-posture', views.security_posture, name='infra-security-posture'),
]
