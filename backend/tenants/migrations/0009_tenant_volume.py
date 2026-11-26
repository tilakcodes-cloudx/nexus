from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('tenants', '0008_tenant_secret_env_names')]
    operations = [
        migrations.AddField('tenant', 'volume_gb', models.PositiveIntegerField(default=0)),
        migrations.AddField('tenant', 'volume_path', models.CharField(max_length=200, default='/data')),
    ]
