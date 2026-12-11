from InvenTree.tasks import ScheduledTask, scheduled_task

@scheduled_task(ScheduledTask.DAILY)
def ap_daily_rollup():
    from part.models import Part
    from .models import AP_Signal
    for p in Part.objects.filter(purchaseable=True):
        AP_Signal.objects.create(
            part=p,
            signal_type='DAILY_FORECAST',
            value=p.minimum_stock or 100,
            confidence=0.90,
            rationale='Lead-time safety stock proposal'
        )
