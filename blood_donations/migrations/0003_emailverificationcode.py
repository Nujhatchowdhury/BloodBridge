from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("blood_donations", "0002_donorprofile")]
    operations = [
        migrations.AddField(model_name="donorprofile", name="verification_code_hash", field=models.CharField(blank=True, max_length=128)),
        migrations.AddField(model_name="donorprofile", name="verification_code_expires_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="donorprofile", name="verification_attempts", field=models.PositiveSmallIntegerField(default=0)),
        migrations.AddField(model_name="donorprofile", name="verification_last_sent_at", field=models.DateTimeField(blank=True, null=True)),
    ]
