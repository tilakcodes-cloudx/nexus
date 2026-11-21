from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('tenants', '0005_tenant_image_scan')]
    operations = [
        migrations.AddField('tenant', 'container_port', models.PositiveIntegerField(default=8080)),
        migrations.AddField('tenant', 'health_path', models.CharField(max_length=200, default='/')),
        migrations.AddField('tenant', 'env', models.JSONField(default=dict, blank=True)),
    ]
