"""Tarefas longas (downloads, indexação) em threads, com progresso consultável."""
import logging
import threading
import time

log = logging.getLogger("ssd.tarefas")

_tasks: dict[str, dict] = {}
_lock = threading.Lock()


def start(task_id: str, fn, *args):
    """Roda fn(progress, *args) numa thread. progress(done, total, msg) atualiza o estado."""
    with _lock:
        t = _tasks.get(task_id)
        if t and t["state"] == "running":
            return False
        _tasks[task_id] = {"state": "running", "done": 0, "total": 0, "msg": "", "started": time.time()}

    def progress(done=None, total=None, msg=None):
        t = _tasks[task_id]
        if done is not None: t["done"] = done
        if total is not None: t["total"] = total
        if msg is not None: t["msg"] = msg

    def run():
        t0 = time.time()
        log.info("Tarefa iniciada: %s", task_id)
        try:
            fn(progress, *args)
            _tasks[task_id]["state"] = "done"
            log.info("Tarefa concluída: %s em %.0f s%s", task_id, time.time() - t0,
                     f" — {_tasks[task_id]['msg']}" if _tasks[task_id].get("msg") else "")
        except Exception as e:  # noqa
            _tasks[task_id].update(state="error", msg=str(e))
            log.error("Tarefa com erro: %s — %s", task_id, e)
            log.debug("Detalhes de %s", task_id, exc_info=True)

    threading.Thread(target=run, daemon=True, name=task_id).start()
    return True


def get(task_id: str) -> dict:
    return dict(_tasks.get(task_id, {"state": "idle"}))


def all_tasks() -> dict:
    return {k: dict(v) for k, v in _tasks.items()}
