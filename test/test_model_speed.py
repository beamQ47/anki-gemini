"""
Тест перевірки швидкості та пріоритету моделей Gemini.

Перевіряє:
  1. Розташування ланцюжка моделей у порядку спадання швидкості
     (найшвидші lite-моделі відповідають першими, не витрачаючи час на 503).
  2. Відображення затримки (latency) у мілісекундах у статусі монітора процесів.
  3. Коректність визначення черги та fallback-моделей.
"""
import asyncio
import io
import os
import sys
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
ROOT = r"E:\learning\projects\anki-telegram-bot"
os.chdir(ROOT)
sys.path.insert(0, ROOT)

from fastapi.testclient import TestClient  # noqa: E402

import api.dependencies as auth_deps  # noqa: E402
import main  # noqa: E402
import services.gemini as gemini_svc  # noqa: E402
from services.process_monitor import get_monitor  # noqa: E402

ok = fail = 0


def check(label, got, want):
    global ok, fail
    if got == want:
        ok += 1
        print(f"  ok   {label}")
    else:
        fail += 1
        print(f"  FAIL {label}\n         got  {got!r}\n         want {want!r}")


def check_that(label, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1
        print(f"  ok   {label}")
    else:
        fail += 1
        print(f"  FAIL {label}" + (f"\n         {detail}" if detail else ""))


print("Перевірка порядку моделей за швидкістю (спадання швидкодії)")
check("перша модель у ланцюжку — gemini-3.1-flash-lite", gemini_svc.MODEL_CHAIN[0], "gemini-3.1-flash-lite")
check("друга модель у ланцюжку — gemini-3.5-flash-lite", gemini_svc.MODEL_CHAIN[1], "gemini-3.5-flash-lite")
check("третя модель у ланцюжку — gemini-3-flash-preview", gemini_svc.MODEL_CHAIN[2], "gemini-3-flash-preview")
check_that("lite-моделі передують важким моделям",
           gemini_svc.MODEL_CHAIN.index("gemini-3.1-flash-lite") < gemini_svc.MODEL_CHAIN.index("gemini-3.8-flash"))
check_that("gemini-4-hydrogen після швидких lite-моделей",
           gemini_svc.MODEL_CHAIN.index("gemini-4-hydrogen") > gemini_svc.MODEL_CHAIN.index("gemini-3.5-flash-lite"))
check_that("gemma-4 у кінці як резерв",
           gemini_svc.MODEL_CHAIN[-2:] == ["gemma-4-26b-a4b-it", "gemma-4-31b-it"])

print("\nПеревірка ендпоїнта статусу процесів та затримки")
main.app.dependency_overrides[auth_deps.current_user_id] = lambda: "00000000-0000-4000-8000-000000000001"
try:
    with TestClient(main.app) as client:
        res = client.get("/api/system/process-status")
        check("код відповіді 200", res.status_code, 200)
        data = res.json()
        check_that("присутній active_model", "active_model" in data, str(data))
        check_that("присутній model_chain", isinstance(data.get("model_chain"), list), str(data))
        check_that("перша модель у статусі збігається з найшвидшою", data["model_chain"][0] == "gemini-3.1-flash-lite")
        check_that("присутнє поле last_latency_ms", "last_latency_ms" in data)
        check_that("присутнє поле is_generating", "is_generating" in data)
finally:
    main.app.dependency_overrides.pop(auth_deps.current_user_id, None)

print("\nІмітація швидкої відповіді та фіксація затримки")
class FakeSpeedModel:
    async def generate_content(self, model=None, config=None, contents=None):
        await asyncio.sleep(0.05)  # 50 ms
        return type("R", (), {"text": '{"cards": [{"Front": "Q", "Back": "A"}]}'})()

class FakeSpeedClient:
    class aio:
        models = FakeSpeedModel()

orig_client = gemini_svc.client
try:
    gemini_svc.client = FakeSpeedClient()
    gemini_svc.MODEL_CHAIN = ["gemini-3.1-flash-lite"]
    t0 = time.time()
    reply = asyncio.run(gemini_svc.ask_ai("питання", [], None, None, user_id="u-speed"))
    elapsed = round((time.time() - t0) * 1000)
    check_that("отримано відповідь", "cards" in reply)
    check_that("затримка зафіксована у моніторі", get_monitor().last_latency_ms >= 40)
    check("остання успішна модель", get_monitor().last_model, "gemini-3.1-flash-lite")
finally:
    gemini_svc.client = orig_client
    gemini_svc.MODEL_CHAIN = [
        name.strip()
        for name in os.getenv("GEMINI_MODEL_CHAIN", gemini_svc.DEFAULT_MODEL_CHAIN).split(",")
        if name.strip()
    ]

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
