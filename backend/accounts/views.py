from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework.permissions import AllowAny
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .serializers import NexusTokenSerializer


class NexusLoginView(TokenObtainPairView):
    """
    POST username + password -> returns access + refresh tokens,
    with role/tenant embedded. This endpoint is public (you must be
    able to reach it before you have a token).
    """
    serializer_class = NexusTokenSerializer
    permission_classes = [AllowAny]


@api_view(['GET'])
@permission_classes([AllowAny])
def whoami(request):
    """
    Returns the current user's identity, or anonymous if no valid token.
    Handy for the frontend to check 'am I logged in, and as what?'
    """
    if request.user and request.user.is_authenticated:
        u = request.user
        return Response({
            'authenticated': True,
            'username': u.username,
            'role': u.role,
            'is_super_admin': u.is_super_admin,
            'tenant': u.tenant.schema_name if u.tenant else None,
        })
    return Response({'authenticated': False})
