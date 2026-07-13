from celery import Celery

from app.core.config import get_settings

settings = get_settings()
celery_app = Celery(
    "forecastos",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.jobs.tasks"],
)
celery_app.conf.update(task_serializer="json", result_serializer="json", accept_content=["json"])
