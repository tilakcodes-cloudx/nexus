from django.urls import path
from . import views

urlpatterns = [
    path('list', views.list_containers, name='containers-list'),
    path('exec', views.exec_command, name='containers-exec'),
]
