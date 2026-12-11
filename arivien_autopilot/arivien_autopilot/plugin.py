from plugin import InvenTreePlugin
from plugin.mixins import AppMixin, EventMixin, ScheduleMixin, SettingsMixin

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
