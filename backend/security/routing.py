from django.urls import re_path
from .consumers import ThreatFeedConsumer

websocket_urlpatterns = [
    re_path(r'ws/threat-feed/$', ThreatFeedConsumer.as_asgi()),
]
