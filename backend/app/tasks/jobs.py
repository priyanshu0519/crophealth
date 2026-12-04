from __future__ import annotations

from fastapi import BackgroundTasks

from app.core.config import get_settings
from app.services.processing_pipeline import execute_processing_job
from app.tasks.celery_app import celery_app


@celery_app.task(name="crop_health.run_processing_job", bind=True)
def run_processing_job_celery(self, job_id: str) -> str:
    execute_processing_job(job_id)
    return job_id


def dispatch_processing_job(job_id: str, background_tasks: BackgroundTasks | None = None) -> str | None:
    """Dispatch job via Celery+Redis in production or FastAPI BackgroundTasks locally."""
    settings = get_settings()
    if settings.task_backend == "celery":
        async_res = run_processing_job_celery.delay(job_id)
        return str(async_res.id)
    if background_tasks is not None:
        background_tasks.add_task(execute_processing_job, job_id)
        return f"bg-{job_id[:8]}"
    execute_processing_job(job_id)
    return f"sync-{job_id[:8]}"
