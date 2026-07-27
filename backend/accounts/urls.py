from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from .views import NexusLoginView, whoami

urlpatterns = [
    path('login/', NexusLoginView.as_view(), name='login'),
    path('refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('whoami/', whoami, name='whoami'),
]
