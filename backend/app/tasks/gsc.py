from app.celery_app import celery_app


@celery_app.task(name="app.tasks.gsc.sync_property_job")
def sync_property_job(job_id: str) -> None:
    from app.services.dispatcher import execute_sync_job

    execute_sync_job(job_id)


@celery_app.task(name="app.tasks.gsc.enqueue_daily_syncs")
def enqueue_daily_syncs() -> int:
    from app.services.dispatcher import enqueue_daily_syncs as run

    return run()
