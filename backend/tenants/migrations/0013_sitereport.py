import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('tenants', '0012_submission_expires_at')]
    operations = [
        migrations.CreateModel(
            name='SiteReport',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('site', models.CharField(max_length=63)),
                ('reason', models.TextField()),
                ('contact', models.CharField(blank=True, default='', max_length=200)),
                ('ip_hash', models.CharField(blank=True, default='', max_length=64)),
                ('status', models.CharField(default='open', max_length=12)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('handled_by', models.CharField(blank=True, default='', max_length=150)),
                ('handled_at', models.DateTimeField(blank=True, null=True)),
                ('submission', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='reports', to='tenants.submission')),
            ],
        ),
    ]
