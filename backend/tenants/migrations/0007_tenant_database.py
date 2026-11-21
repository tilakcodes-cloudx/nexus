from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('tenants', '0006_tenant_app_settings')]
    operations = [migrations.AddField('tenant', 'database', models.BooleanField(default=False))]
