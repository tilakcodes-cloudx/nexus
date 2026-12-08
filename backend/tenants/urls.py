from django.urls import path
from rest_framework.routers import DefaultRouter
from .views import TenantViewSet, infra_status, build_start, build_status
from . import submissions as sb

router = DefaultRouter()
router.register(r'tenants', TenantViewSet, basename='tenant')

urlpatterns = router.urls + [
    path('infra/status', infra_status),
    path('builds/', build_start),
    path('builds/<str:job_id>/', build_status),
    path('submissions/', sb.submissions),
    path('submissions/showcase/', sb.showcase),
    path('submissions/status/<str:token>/', sb.submission_status),
    path('submissions/status/<str:token>/resubmit/', sb.submission_resubmit),
    path('submissions/<int:pk>/review/', sb.submission_review),
    path('submissions/<int:pk>/link/', sb.submission_link),
    path('submissions/<int:pk>/renew/', sb.submission_renew),
    path('submissions/report/', sb.report_site),
    path('audit/', sb.audit_log),
    path('submissions/reports/<int:pk>/resolve/', sb.report_resolve),
]
