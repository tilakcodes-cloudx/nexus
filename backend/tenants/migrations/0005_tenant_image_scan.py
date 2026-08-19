# B3 — image scan gate: the verdict of record for a tenant-supplied image.
# Additive only; SQL reviewed for DROP COLUMN/TABLE/TRUNCATE/DELETE FROM/type-change
# before applying. DROP DEFAULT appears and is NOT destructive — it removes the
# default CONSTRAINT, not the column (the 0003_tenant_logo precedent).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tenants', '0004_tenant_image'),
    ]

    operations = [
        migrations.AddField(
            model_name='tenant',
            name='image_resolved',
            field=models.CharField(blank=True, default='', max_length=512),
        ),
        migrations.AddField(
            model_name='tenant',
            name='image_scan_summary',
            field=models.CharField(blank=True, default='', max_length=512),
        ),
        migrations.AddField(
            model_name='tenant',
            name='image_scanned_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
