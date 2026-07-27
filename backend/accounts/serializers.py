from rest_framework_simplejwt.serializers import TokenObtainPairSerializer


class NexusTokenSerializer(TokenObtainPairSerializer):
    """
    Extends the standard JWT login to embed identity + authorization
    claims directly in the token: role, tenant, and a display flag.
    The frontend reads these to decide what to show; the backend reads
    them to decide what to allow.
    """

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token['username'] = user.username
        token['role'] = user.role
        token['is_super_admin'] = user.is_super_admin
        token['tenant'] = user.tenant.schema_name if user.tenant else None
        token['tenant_name'] = user.tenant.name if user.tenant else None
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        # Also return the identity in the login response body, so the
        # frontend gets it immediately without decoding the token.
        data['username'] = self.user.username
        data['role'] = self.user.role
        data['is_super_admin'] = self.user.is_super_admin
        data['tenant'] = self.user.tenant.schema_name if self.user.tenant else None
        return data
