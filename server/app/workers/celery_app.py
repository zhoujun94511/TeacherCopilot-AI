import sys

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "teacher_copilot",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.workers.ai_tasks", "app.workers.maintenance_tasks"],
)

_conf: dict[str, object] = {
    "task_serializer": "json",
    "result_serializer": "json",
    "accept_content": ["json"],
    "timezone": "UTC",
    "enable_utc": True,
    "task_acks_late": True,
    "task_reject_on_worker_lost": True,
    "task_soft_time_limit": 180,
    "task_time_limit": 240,
    "beat_schedule": {
        "ai-maintenance-sweep": {
            "task": "ai.maintenance_sweep",
            "schedule": 300.0,
        },
    },
}
# Windows does not support POSIX os.fork(); force Celery solo pool automatically.
if sys.platform == "win32":
    _conf["worker_pool"] = "solo"

celery_app.conf.update(**_conf)
