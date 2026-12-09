"""Монітор процесів, стану моделей та фонових задач генерації."""

import asyncio
import time
import uuid
from datetime import datetime
from typing import Any

EventDict = dict[str, Any]
TaskDict = dict[str, Any]
StatusDict = dict[str, Any]
ModelStatusDict = dict[str, Any]
JobDict = dict[str, Any]

JOB_TTL_SECONDS = 600
RUNNING_JOB_MAX_AGE_SECONDS = 1800


class ProcessMonitor:
    """Відстежує стан генерації, статуси моделей і фонові задачі для UI."""

    def __init__(self, model_chain: list[str]):
        self._monitor: StatusDict = {
            "status": "idle",
            "brain_mode": "universal",
            "active_model": model_chain[0] if model_chain else "gemini-3.1-flash-lite",
            "model_chain": list(model_chain),
            "model_statuses": [
                {
                    "name": m,
                    "state": "ready",
                    "reason": None,
                    "latency_ms": None,
                    "started_at": None,
                }
                for m in model_chain
            ],
            "step_description": "Система готова до роботи",
            "last_model": model_chain[0] if model_chain else "gemini-3.1-flash-lite",
            "last_latency_ms": 0,
            "last_thoughts": "",
            "last_finish_reason": "",
            "is_generating": False,
            "active_task": None,
            "events": [
                {
                    "timestamp": int(time.time() * 1000),
                    "time": datetime.now().strftime("%H:%M:%S"),
                    "text": "Монітор процесів активовано. Черга моделей готова.",
                    "level": "info",
                    "model": None,
                }
            ],
        }
        self._active_generations: dict[str, asyncio.Task[Any]] = {}
        self._jobs: dict[str, JobDict] = {}
        self._active_job_by_user: dict[str, str] = {}
        self._user_run_state: dict[str, dict[str, Any]] = {}
        self._last_cancel_event_by_user: dict[str, asyncio.Event] = {}

    @property
    def status(self) -> str:
        return str(self._monitor["status"])

    @status.setter
    def status(self, value: str) -> None:
        self._monitor["status"] = value

    @property
    def active_model(self) -> str:
        return str(self._monitor["active_model"])

    @active_model.setter
    def active_model(self, value: str) -> None:
        self._monitor["active_model"] = value

    @property
    def model_chain(self) -> list[str]:
        return list(self._monitor["model_chain"])

    @property
    def step_description(self) -> str:
        return str(self._monitor["step_description"])

    @step_description.setter
    def step_description(self, value: str) -> None:
        self._monitor["step_description"] = value

    @property
    def last_model(self) -> str:
        return str(self._monitor["last_model"])

    @last_model.setter
    def last_model(self, value: str) -> None:
        self._monitor["last_model"] = value

    @property
    def last_latency_ms(self) -> int:
        return int(self._monitor["last_latency_ms"])

    @last_latency_ms.setter
    def last_latency_ms(self, value: int) -> None:
        self._monitor["last_latency_ms"] = value

    @property
    def last_thoughts(self) -> str:
        return str(self._monitor.get("last_thoughts") or "")

    @last_thoughts.setter
    def last_thoughts(self, value: str) -> None:
        self._monitor["last_thoughts"] = value or ""

    @property
    def last_finish_reason(self) -> str:
        return str(self._monitor.get("last_finish_reason") or "")

    @last_finish_reason.setter
    def last_finish_reason(self, value: str) -> None:
        self._monitor["last_finish_reason"] = value

    def set_user_finish_reason(self, user_id: str | None, reason: str) -> None:
        """Зберігає finish_reason окремо для користувача та в глобальному стані."""
        self._monitor["last_finish_reason"] = reason
        if user_id:
            self._user_run_state.setdefault(user_id, {})["finish_reason"] = reason

    def get_user_finish_reason(self, user_id: str | None) -> str:
        """Повертає finish_reason поточного користувача без перезапису іншими."""
        if user_id and user_id in self._user_run_state:
            return str(self._user_run_state[user_id].get("finish_reason") or "")
        return self.last_finish_reason

    def set_user_thoughts(self, user_id: str | None, thoughts: str) -> None:
        """Зберігає thoughts окремо для користувача та в глобальному стані."""
        self._monitor["last_thoughts"] = thoughts
        if user_id:
            self._user_run_state.setdefault(user_id, {})["thoughts"] = thoughts

    def get_user_thoughts(self, user_id: str | None) -> str:
        """Повертає thoughts поточного користувача."""
        if user_id and user_id in self._user_run_state:
            return str(self._user_run_state[user_id].get("thoughts") or "")
        return self.last_thoughts

    def set_user_model_result(self, user_id: str | None, model: str, latency_ms: int) -> None:
        """Зберігає модель та затримку останньої відповіді для користувача."""
        if user_id:
            state = self._user_run_state.setdefault(user_id, {})
            state["model"] = model
            state["latency_ms"] = latency_ms

    def get_user_model(self, user_id: str | None) -> str:
        """Повертає останню успішну модель користувача."""
        if user_id and user_id in self._user_run_state:
            val = self._user_run_state[user_id].get("model")
            if val:
                return str(val)
        return self.last_model

    def get_user_latency_ms(self, user_id: str | None) -> int:
        """Повертає затримку останньої успішної відповіді користувача."""
        if user_id and user_id in self._user_run_state and "latency_ms" in self._user_run_state[user_id]:
            return int(self._user_run_state[user_id]["latency_ms"])
        return self.last_latency_ms

    @property
    def is_generating(self) -> bool:
        return bool(self._monitor["is_generating"])

    @is_generating.setter
    def is_generating(self, value: bool) -> None:
        self._monitor["is_generating"] = value

    @property
    def active_task(self) -> TaskDict | None:
        return self._monitor["active_task"]  # type: ignore[no-any-return]

    @active_task.setter
    def active_task(self, value: TaskDict | None) -> None:
        self._monitor["active_task"] = value

    @property
    def events(self) -> list[EventDict]:
        return list(self._monitor["events"])

    @property
    def active_generations(self) -> dict[str, asyncio.Task[Any]]:
        return self._active_generations

    def log_event(
        self,
        text: str,
        level: str = "info",
        model: str | None = None,
        user_id: str | None = None,
    ) -> None:
        """Додати подію до журналу (із прив'язкою до user_id для ізоляції приватних логів)."""
        now_ms = int(time.time() * 1000)
        event: EventDict = {
            "timestamp": now_ms,
            "time": datetime.now().strftime("%H:%M:%S"),
            "text": text,
            "level": level,
            "model": model,
            "user_id": user_id,
        }
        self._monitor["events"].insert(0, event)
        if len(self._monitor["events"]) > 100:
            self._monitor["events"].pop()

    # --- СТАТУСИ МОДЕЛЕЙ ---
    def init_model_run(self, chain: list[str], brain_mode: str = "universal") -> None:
        """Скинути статуси ланцюга моделей для нового запуску."""
        self._monitor["brain_mode"] = brain_mode
        self._monitor["model_chain"] = list(chain)
        self._monitor["model_statuses"] = [
            {
                "name": m,
                "state": "ready",
                "reason": None,
                "latency_ms": None,
                "started_at": None,
            }
            for m in chain
        ]
        if chain:
            self._monitor["active_model"] = chain[0]

    def _find_model_status(self, model: str) -> ModelStatusDict | None:
        for entry in self._monitor.get("model_statuses", []):
            if isinstance(entry, dict) and entry.get("name") == model:
                return entry
        return None

    def _finalize_active_models(
        self,
        final_state: str = "ready",
        reason: str | None = None,
        record_latency: bool = False,
    ) -> None:
        """Знімає завислий стан 'active' і обнуляє started_at у model_statuses."""
        now_ms = int(time.time() * 1000)
        for entry in self._monitor.get("model_statuses", []):
            if not isinstance(entry, dict) or entry.get("state") != "active":
                continue
            started_at = entry.get("started_at")
            entry["state"] = final_state
            if reason is not None:
                entry["reason"] = reason
            if record_latency and started_at:
                entry["latency_ms"] = max(1, now_ms - int(started_at))
            entry["started_at"] = None

    def mark_model_active(self, model: str) -> None:
        """Позначити модель активною в поточному запиті."""
        now_ms = int(time.time() * 1000)
        self._monitor["active_model"] = model
        self._monitor["status"] = "generating"
        self._monitor["step_description"] = f"Запит до {model}…"
        entry = self._find_model_status(model)
        if entry is not None:
            entry["state"] = "active"
            entry["reason"] = None
            entry["started_at"] = now_ms

    def mark_model_failed(
        self,
        model: str,
        reason: str,
        latency_ms: int,
        state: str = "failed",
    ) -> None:
        """Позначити модель як невдалу або пропущену із зазначенням причини."""
        entry = self._find_model_status(model)
        if entry is not None:
            entry["state"] = state
            entry["reason"] = reason
            entry["latency_ms"] = max(1, int(latency_ms))
            entry["started_at"] = None

    def mark_model_success(self, model: str, latency_ms: int) -> None:
        """Позначити успішну відповідь моделі з чесним часом виконання."""
        safe_ms = max(1, int(latency_ms))
        self._monitor["last_model"] = model
        self._monitor["last_latency_ms"] = safe_ms
        self._monitor["active_model"] = model
        entry = self._find_model_status(model)
        if entry is not None:
            entry["state"] = "success"
            entry["reason"] = None
            entry["latency_ms"] = safe_ms
            entry["started_at"] = None

    # --- ФОНОВІ ЗАДАЧІ (JOBS) ---
    def _cleanup_expired_jobs(self) -> None:
        now = time.time()
        expired: list[str] = []
        for jid, j in self._jobs.items():
            if j.get("status") != "running":
                finished_at = j.get("finished_at")
                if finished_at and (now - (finished_at / 1000.0)) > JOB_TTL_SECONDS:
                    expired.append(jid)
            else:
                started_at = j.get("started_at") or 0
                task = j.get("task")
                task_dead = task is None or (isinstance(task, asyncio.Task) and task.done())
                if started_at and (now - (started_at / 1000.0)) > RUNNING_JOB_MAX_AGE_SECONDS and task_dead:
                    expired.append(jid)
        for jid in expired:
            job = self._jobs.pop(jid, None)
            if job:
                uid = job.get("user_id")
                if uid and self._active_job_by_user.get(uid) == jid:
                    self._active_job_by_user.pop(uid, None)

    def create_job(
        self,
        user_id: str,
        chat_id: str,
        brain_mode: str,
        prompt_preview: str,
        job_id: str | None = None,
    ) -> JobDict:
        """Створити нову фонову задачу генерації та скасувати попередню для цього user_id."""
        self._cleanup_expired_jobs()
        prev_jid = self._active_job_by_user.get(user_id)
        if prev_jid and prev_jid in self._jobs:
            prev_job = self._jobs[prev_jid]
            if prev_job.get("status") == "running":
                self.cancel_job(user_id, prev_jid)

        candidate_job_id = (job_id or "").strip()
        existing_job = self._jobs.get(candidate_job_id) if candidate_job_id else None
        if existing_job and existing_job.get("user_id") != user_id:
            candidate_job_id = ""
        resolved_job_id = candidate_job_id or str(uuid.uuid4())
        cancel_event = asyncio.Event()
        job: JobDict = {
            "job_id": resolved_job_id,
            "user_id": user_id,
            "chat_id": chat_id,
            "brain_mode": brain_mode,
            "prompt_preview": (prompt_preview[:60] + "...") if len(prompt_preview) > 60 else prompt_preview,
            "status": "running",
            "started_at": int(time.time() * 1000),
            "finished_at": None,
            "active_model": self._monitor["active_model"],
            "live_thoughts": "",
            "thoughts": "",
            "result": None,
            "error": None,
            "cancel_event": cancel_event,
            "task": None,
        }
        self._jobs[resolved_job_id] = job
        self._active_job_by_user[user_id] = resolved_job_id
        self._last_cancel_event_by_user[user_id] = cancel_event
        return job

    def attach_job_task(self, job_id: str, task: asyncio.Task[Any]) -> None:
        job = self._jobs.get(job_id)
        if not job:
            return
        job["task"] = task

        def _on_done(done_task: asyncio.Task[Any]) -> None:
            current = self._jobs.get(job_id)
            if not current or current.get("status") != "running":
                return
            if done_task.cancelled():
                self.cancel_job(str(current["user_id"]), job_id)
                return
            exc = done_task.exception()
            if exc is not None:
                self.fail_job(job_id, str(exc))

        task.add_done_callback(_on_done)

    def get_job_cancel_event(self, user_id: str | None) -> asyncio.Event | None:
        if not user_id:
            return None
        jid = self._active_job_by_user.get(user_id)
        if not jid:
            return None
        job = self._jobs.get(jid)
        if not job:
            return None
        return job.get("cancel_event")

    def is_user_cancelled(self, user_id: str | None) -> bool:
        ev = self.get_job_cancel_event(user_id)
        if ev and ev.is_set():
            return True
        if user_id:
            last_ev = self._last_cancel_event_by_user.get(user_id)
            if last_ev and last_ev.is_set():
                return True
        return False

    def update_live_thoughts(self, user_id: str | None, thoughts: str, active_model: str | None = None) -> None:
        if not user_id:
            return
        jid = self._active_job_by_user.get(user_id)
        if not jid:
            return
        job = self._jobs.get(jid)
        if job and job.get("status") == "running":
            job["live_thoughts"] = thoughts
            if active_model:
                job["active_model"] = active_model

    def complete_job(self, job_id: str, result: dict[str, Any], thoughts: str = "") -> None:
        job = self._jobs.get(job_id)
        if not job:
            return
        if job.get("status") == "cancelled":
            return
        job["status"] = "completed"
        job["finished_at"] = int(time.time() * 1000)
        job["result"] = result
        final_thoughts = thoughts or job.get("live_thoughts") or ""
        job["thoughts"] = final_thoughts
        job["active_model"] = result.get("model_used") or self._monitor.get("last_model") or job.get("active_model")
        if self._active_job_by_user.get(job["user_id"]) == job_id:
            self._active_job_by_user.pop(job["user_id"], None)

    def fail_job(self, job_id: str, error: str) -> None:
        job = self._jobs.get(job_id)
        if not job:
            return
        if job.get("status") == "cancelled":
            return
        job["status"] = "failed"
        job["finished_at"] = int(time.time() * 1000)
        job["error"] = error
        if self._active_job_by_user.get(job["user_id"]) == job_id:
            self._active_job_by_user.pop(job["user_id"], None)

    def _serialize_job(self, job: JobDict, include_result: bool = True) -> dict[str, Any]:
        now_ms = int(time.time() * 1000)
        end_ms = job.get("finished_at") or now_ms
        elapsed_ms = max(0, end_ms - int(job.get("started_at") or now_ms))
        payload: dict[str, Any] = {
            "job_id": job["job_id"],
            "chat_id": job["chat_id"],
            "brain_mode": job["brain_mode"],
            "prompt_preview": job["prompt_preview"],
            "status": job["status"],
            "started_at": job["started_at"],
            "finished_at": job.get("finished_at"),
            "elapsed_ms": elapsed_ms,
            "active_model": self._monitor["active_model"] if job["status"] == "running" else job.get("active_model"),
            "live_thoughts": job.get("live_thoughts", ""),
            "thoughts": job.get("thoughts", ""),
            "error": job.get("error"),
        }
        if include_result:
            payload["result"] = job.get("result")
        return payload

    def get_job(self, job_id: str, user_id: str | None = None) -> dict[str, Any] | None:
        self._cleanup_expired_jobs()
        job = self._jobs.get(job_id)
        if not job:
            return None
        if user_id and job.get("user_id") != user_id:
            return None
        return self._serialize_job(job, include_result=True)

    def get_active_job(self, user_id: str | None) -> dict[str, Any] | None:
        if not user_id:
            return None
        jid = self._active_job_by_user.get(user_id)
        if not jid:
            return None
        job = self._jobs.get(jid)
        if not job or job.get("status") != "running":
            return None
        return self._serialize_job(job, include_result=False)

    def get_completed_jobs(self, user_id: str | None, limit: int = 5) -> list[dict[str, Any]]:
        if not user_id:
            return []
        self._cleanup_expired_jobs()
        done = [
            j
            for j in self._jobs.values()
            if j.get("user_id") == user_id and j.get("status") in ("completed", "failed", "cancelled")
        ]
        done.sort(key=lambda x: x.get("finished_at") or 0, reverse=True)
        return [self._serialize_job(j, include_result=False) for j in done[:limit]]

    def cancel_job(self, user_id: str, job_id: str | None = None) -> bool:
        target_jid = job_id or self._active_job_by_user.get(user_id)
        cancelled = False
        if target_jid and target_jid in self._jobs:
            job = self._jobs[target_jid]
            if job.get("user_id") == user_id and job.get("status") == "running":
                job["status"] = "cancelled"
                job["finished_at"] = int(time.time() * 1000)
                ev = job.get("cancel_event")
                if isinstance(ev, asyncio.Event):
                    ev.set()
                task = job.get("task")
                if isinstance(task, asyncio.Task) and not task.done():
                    task.cancel()
                cancelled = True
                if self._active_job_by_user.get(user_id) == target_jid:
                    self._active_job_by_user.pop(user_id, None)
        gen_cancelled = self.cancel_generation(user_id)
        return cancelled or gen_cancelled

    # --- ЗАГАЛЬНИЙ СТАТУС ДЛЯ API ---
    def get_status(self, caller_id: str | None = None) -> StatusDict:
        """Отримати стан для API."""
        now_ms = int(time.time() * 1000)
        task = self._monitor.get("active_task")
        sanitized_task: TaskDict | None = None
        elapsed_ms = 0
        if task:
            is_owner = bool(caller_id and caller_id == task.get("user_id"))
            start_ms = int(task.get("start_time") or now_ms)
            elapsed_ms = max(0, now_ms - start_ms)
            sanitized_task = {
                "prompt": task.get("prompt") if is_owner else "Генерація карток...",
                "start_time": task.get("start_time"),
            }

        is_generating = bool(self._monitor["is_generating"])
        model_statuses = []
        for entry in self._monitor.get("model_statuses", []):
            raw_state = entry.get("state", "ready")
            effective_state = "ready" if (not is_generating and raw_state == "active") else raw_state
            started_at = entry.get("started_at")
            entry_elapsed = (
                max(0, now_ms - int(started_at))
                if (is_generating and effective_state == "active" and started_at)
                else 0
            )
            model_statuses.append({
                "name": entry.get("name"),
                "state": effective_state,
                "reason": entry.get("reason"),
                "latency_ms": entry.get("latency_ms"),
                "elapsed_ms": entry_elapsed,
            })

        visible_events = [
            {k: v for k, v in ev.items() if k != "user_id"}
            for ev in self._monitor["events"]
            if ev.get("user_id") is None or (caller_id and ev.get("user_id") == caller_id)
        ][:30]

        return {
            "status": self._monitor["status"],
            "brain_mode": self._monitor.get("brain_mode", "universal"),
            "active_model": self._monitor["active_model"],
            "model_chain": self._monitor["model_chain"],
            "model_statuses": model_statuses,
            "step_description": self._monitor["step_description"],
            "last_model": self._monitor["last_model"],
            "last_latency_ms": self._monitor["last_latency_ms"],
            "is_generating": self._monitor["is_generating"],
            "elapsed_ms": elapsed_ms,
            "active_task": sanitized_task,
            "active_job": self.get_active_job(caller_id),
            "completed_jobs": self.get_completed_jobs(caller_id),
            "events": visible_events,
        }

    def start_generation(self, user_id: str, prompt: str, task: asyncio.Task[Any]) -> None:
        """Позначити початок генерації для користувача."""
        self._active_generations[user_id] = task
        from observability import set_active_generations
        set_active_generations(len(self._active_generations))
        prompt_preview = (prompt[:40] + "...") if len(prompt) > 40 else (prompt or "документ")
        self._monitor["is_generating"] = True
        self._monitor["last_thoughts"] = ""
        self._monitor["active_task"] = {
            "user_id": user_id,
            "prompt": prompt_preview,
            "start_time": int(time.time() * 1000),
        }
        self._monitor["status"] = "searching"
        self._monitor["step_description"] = "Пошук вільної моделі в ланцюжку..."
        self.log_event(f"Початок обробки: черга з {len(self._monitor['model_chain'])} моделей", level="info")

    def end_generation(
        self,
        user_id: str,
        task: asyncio.Task[Any],
        success: bool = True,
        model: str = "",
        latency_ms: int = 0,
    ) -> None:
        """Позначити завершення генерації без затирання реальних метрик."""
        if self._active_generations.get(user_id) is task:
            self._active_generations.pop(user_id, None)
        from observability import set_active_generations
        set_active_generations(len(self._active_generations))

        active_task_snapshot = self._monitor.get("active_task")
        remaining = bool(self._active_generations)
        self._monitor["is_generating"] = remaining
        self._monitor["active_task"] = None

        if success:
            resolved_model = model or str(self._monitor.get("last_model") or self._monitor.get("active_model") or "")
            resolved_latency = int(latency_ms or self._monitor.get("last_latency_ms") or 0)
            if resolved_latency <= 0 and active_task_snapshot and active_task_snapshot.get("start_time"):
                resolved_latency = max(1, int(time.time() * 1000) - int(active_task_snapshot["start_time"]))

            self._monitor["status"] = "completed" if not remaining else "generating"
            if resolved_model:
                self._monitor["last_model"] = resolved_model
            if resolved_latency > 0:
                self._monitor["last_latency_ms"] = resolved_latency
            self._monitor["step_description"] = (
                f"Відповідь отримано від {resolved_model} за {resolved_latency} мс"
                if resolved_model
                else "Генерацію завершено"
            )
            self.log_event(
                f"Модель {resolved_model} відповіла за {resolved_latency} мс",
                level="success",
                model=resolved_model or None,
            )
            if not remaining:
                self._finalize_active_models(final_state="ready")
        else:
            self._monitor["status"] = "idle" if not remaining else "generating"
            self._monitor["step_description"] = "Генерацію перервано"
            if not remaining:
                self._finalize_active_models(final_state="ready")

    def cancel_generation(self, user_id: str) -> bool:
        """Скасувати генерацію користувача."""
        task = self._active_generations.get(user_id)
        cancelled = False
        if task and not task.done():
            task.cancel()
            cancelled = True
            self.log_event("Генерацію скасовано за запитом користувача", level="warning")

        self._active_generations.pop(user_id, None)
        from observability import set_active_generations
        set_active_generations(len(self._active_generations))

        cur_task = self._monitor.get("active_task")
        remaining = bool(self._active_generations)
        if cur_task and cur_task.get("user_id") == user_id:
            self._monitor["is_generating"] = remaining
            self._monitor["active_task"] = None
            self._monitor["status"] = "generating" if remaining else "idle"
            self._monitor["step_description"] = "Генерацію перервано користувачем"
        if not remaining:
            self._finalize_active_models(final_state="ready")

        return cancelled


# Глобальний екземпляр (ініціалізується в main.py)
_process_monitor: ProcessMonitor | None = None


def get_monitor() -> ProcessMonitor:
    global _process_monitor
    if _process_monitor is None:
        from services.gemini import MODEL_CHAIN
        _process_monitor = ProcessMonitor(MODEL_CHAIN)
    return _process_monitor


def set_monitor(monitor: ProcessMonitor) -> None:
    global _process_monitor
    _process_monitor = monitor
