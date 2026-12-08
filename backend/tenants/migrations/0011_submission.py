from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tenants", "0010_tenant_services")]
    operations = [
        migrations.CreateModel(
            name="Submission",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("token", models.CharField(max_length=64, unique=True)),
                ("title", models.CharField(max_length=120)),
                ("description", models.TextField()),
                ("student_name", models.CharField(max_length=100)),
                ("email", models.EmailField(max_length=254)),
                ("roll_no", models.CharField(max_length=30)),
                ("department", models.CharField(max_length=80)),
                ("guide", models.CharField(blank=True, default="", max_length=100)),
                ("git_url", models.CharField(max_length=300)),
                ("git_ref", models.CharField(blank=True, default="", max_length=100)),
                ("stack", models.CharField(blank=True, default="", max_length=40)),
                ("requested_subdomain", models.CharField(blank=True, default="", max_length=40)),
                ("status", models.CharField(default="submitted", max_length=20)),
                ("review_note", models.TextField(blank=True, default="")),
                ("reviewed_by", models.CharField(blank=True, default="", max_length=150)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("dockerfile_found", models.BooleanField(blank=True, null=True)),
                ("expose_port", models.PositiveIntegerField(blank=True, null=True)),
                ("check_note", models.CharField(blank=True, default="", max_length=300)),
                ("tenant_schema", models.CharField(blank=True, default="", max_length=63)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
