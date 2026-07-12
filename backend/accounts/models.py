from django.contrib.auth.models import AbstractUser
from django.db import models


class TenantUser(AbstractUser):
    """
    Lives inside each tenant's schema — completely separate user table
    per company. Acme's users and Globex's users can never collide,
    because they're not even in the same schema, let alone the same table.
    """
    ROLE_CHOICES = [
        ('admin', 'Admin'),
        ('member', 'Member'),
    ]
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='member')

    def __str__(self):
        return f"{self.username} ({self.role})"
