from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('tenants', '0007_tenant_database')]
    operations = [migrations.AddField('tenant', 'secret_env_names', models.JSONField(default=list, blank=True))]
