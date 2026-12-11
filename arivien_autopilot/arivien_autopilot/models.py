from django.db import models
from part.models import Part

class AP_PartLog(models.Model):
    part = models.ForeignKey(Part, on_delete=models.CASCADE, related_name='ap_part_logs')
    action = models.CharField(max_length=50, default='SAVED')
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'arivien_autopilot'
        db_table = 'autopilot_appartlog'

class AP_Signal(models.Model):
    part = models.ForeignKey(Part, on_delete=models.CASCADE, related_name='ap_signals')
    signal_type = models.CharField(max_length=50, default='FORECAST_REORDER')
    value = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    confidence = models.FloatField(default=0.85)
    rationale = models.TextField(blank=True, default='')
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'arivien_autopilot'
        db_table = 'autopilot_apsignal'
        indexes = [models.Index(fields=['part', 'created'])]
