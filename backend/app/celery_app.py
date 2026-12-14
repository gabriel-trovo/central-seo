from celery import Celery
from celery.schedules import crontab

from app.config import get_settings

settings = get_settings()

celery_app = Celery("central_seo", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    broker_connection_retry_on_startup=True,
    include=["app.tasks.gsc"],
    beat_schedule={
        "gsc-daily-sync": {
            "task": "app.tasks.gsc.enqueue_daily_syncs",
            "schedule": crontab(hour=6, minute=15),
        }
    },
)
