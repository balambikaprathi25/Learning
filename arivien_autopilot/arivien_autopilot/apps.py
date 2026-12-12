from django.apps import AppConfig


class AutopilotConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'arivien_autopilot'

    def ready(self):
        """Write an AP_PartLog row when a part is created.

        On InvenTree 1.7.6 the part app defines no 'saved' event, so the
        EventMixin path in plugin.py cannot fire. A post_save receiver is the
        working equivalent; dispatch_uid keeps it from firing twice.
        """
        from django.db.models.signals import post_save

        from part.models import Part

        from .models import AP_PartLog

        def log_new_part(sender, instance, created, **kwargs):
            if not created:
                return
            try:
                AP_PartLog.objects.create(part=instance, action='RECEIVER (created)')
            except Exception:  # a log failure must not block a part save
                pass

        post_save.connect(
            log_new_part,
            sender=Part,
            dispatch_uid='arivien_ap_partlog',
            weak=False,
        )
