from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('tenants', '0009_tenant_volume')]
    operations = [
        migrations.AddField('tenant', 'services', models.JSONField(blank=True, default=list)),
    ]
