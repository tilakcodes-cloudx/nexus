from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('tenants', '0011_submission')]
    operations = [migrations.AddField(model_name='submission', name='expires_at', field=models.DateTimeField(blank=True, null=True))]
