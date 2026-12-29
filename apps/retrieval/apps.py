import logging
import os
import sys
import threading

from django.apps import AppConfig

logger = logging.getLogger(__name__)


def _should_warm_up() -> bool:
    """
    True only in a process that serves requests: `runserver` (the reloaded
    child, not the reloader parent) or a WSGI/ASGI server. Never in tests,
    migrations, shells, or other management commands.
    """
    from django.conf import settings

    if not getattr(settings, "RETRIEVAL_WARMUP", False):
        return False
    argv = sys.argv
    if len(argv) > 1 and argv[1] == "runserver":
        return os.environ.get("RUN_MAIN") == "true" or "--noreload" in argv
    prog = os.path.basename(argv[0]).lower() if argv else ""
    return any(name in prog for name in ("gunicorn", "uvicorn", "waitress"))


def _warm_up() -> None:
    from django.db import connections

    try:
        from apps.retrieval.services import warm_up_models
        warm_up_models()
    except Exception as exc:  # warm-up must never stop the server
        logger.warning("Retrieval warm-up failed: %s", exc)
    finally:
        connections.close_all()


class RetrievalConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.retrieval'
    verbose_name = 'Retrieval'

    def ready(self):
        if _should_warm_up():
            threading.Thread(target=_warm_up, name="retrieval-warmup", daemon=True).start()
