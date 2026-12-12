from plugin import InvenTreePlugin
from plugin.mixins import AppMixin, EventMixin, ScheduleMixin, SettingsMixin


def _connect_part_log():
    """Log every new part in AP_PartLog.

    InvenTree 1.7.6 has no 'part saved' plugin event, so a receiver does the job.
    dispatch_uid stops a second connection when the registry reloads.
    """
    from django.db.models.signals import post_save
    from part.models import Part

    def log_new_part(sender, instance, created, **kwargs):
        if not created:
            return
        from .models import AP_PartLog

        AP_PartLog.objects.create(part=instance, action='RECEIVER (created)')

    # weak=False: a nested function has no other reference and would be
    # garbage collected, which silently removes the receiver.
    post_save.connect(
        log_new_part,
        sender=Part,
        dispatch_uid='arivien_ap_partlog',
        weak=False,
    )


_connect_part_log()

class AutopilotPlugin(AppMixin, EventMixin, ScheduleMixin, SettingsMixin, InvenTreePlugin):
    NAME = "ARIVIEN Autopilot"
    SLUG = "arivien-autopilot"
    TITLE = "ARIVIEN AI Inventory Autopilot"
    DESCRIPTION = "Demand forecasting, reorder proposals, and anomaly detection"
    VERSION = "0.1.0"
    SETTINGS = {"FORECAST_HORIZON_DAYS": {"name": "Forecast Horizon (Days)", "default": "14"}}
    SCHEDULED_TASKS = {"ap_daily_rollup": {"func": "arivien_autopilot.tasks.ap_daily_rollup", "schedule": "D"}}

    def wants_process_event(self, event):
        return "part" in event and "saved" in event

    def process_event(self, event, *args, **kwargs):
        from part.models import Part
        from .models import AP_PartLog
        obj_id = kwargs.get("id") or kwargs.get("pk")
        if obj_id and Part.objects.filter(pk=obj_id).exists():
            AP_PartLog.objects.create(part_id=obj_id, action=f"SAVED ({event})")
