import io
import json
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, r"E:\learning\projects\anki-telegram-bot")
from services.json_repair import normalize_cards_for_frontend as norm

ok = fail = 0
def check(label, got, want):
    global ok, fail
    if got == want:
        ok += 1; print(f"  ok   {label}")
    else:
        fail += 1; print(f"  FAIL {label}\n         got  {got!r}\n         want {want!r}")

F = ["Код", "Назва", "Приклад"]

print("вкладена форма (як у промпті)")
check("повна картка", norm({
    "model": {"fields": F},
    "cards": [{"fields": {"Код": "200", "Назва": "OK", "Приклад": "HTTP 200"}}],
}), [{"Код": "200", "Назва": "OK", "Приклад": "HTTP 200"}])

print("\nвкладена, друга картка неповна")
check("пропущені поля порожні", norm({
    "model": {"fields": F},
    "cards": [{"fields": {"Код": "404", "Назва": "NF"}}],
}), [{"Код": "404", "Назва": "NF", "Приклад": ""}])

print("\nплоска форма (модель відхилилася від схеми)")
check("читається як є", norm({
    "model": {"fields": F},
    "cards": [{"Код": "200", "Назва": "OK", "Приклад": "HTTP"}],
}), [{"Код": "200", "Назва": "OK", "Приклад": "HTTP"}])

print("\nбез model.fields — імена з ключів")
check("виводиться з картки", norm({
    "cards": [{"Код": "200", "Назва": "OK"}],
}), [{"Код": "200", "Назва": "OK"}])

print("\nзахисні випадки")
check("порожня відповідь", norm({}), [])
check("без cards", norm({"model": {"fields": F}}), [])
check("картка без даних відкидається", norm({
    "model": {"fields": F},
    "cards": [{"fields": {}}, {"fields": {"Код": "500"}}],
}), [{"Код": "500", "Назва": "", "Приклад": ""}])
check("None замість значень", norm({
    "model": {"fields": F},
    "cards": [{"fields": {"Код": None, "Назва": "OK"}}],
}), [{"Код": "", "Назва": "OK", "Приклад": ""}])
check("пробіли обрізано", norm({
    "model": {"fields": F},
    "cards": [{"fields": {"Код": "  200  "}}],
}), [{"Код": "200", "Назва": "", "Приклад": ""}])
check("не dict у cards", norm({
    "model": {"fields": F},
    "cards": ["текст", None, {"fields": {"Код": "200"}}],
}), [{"Код": "200", "Назва": "", "Приклад": ""}])
check("фільтри як поля не стають", norm({
    "cards": [{"guid": "abc", "position": 1, "Код": "200"}],
}), [{"Код": "200"}])
check("філери та тире в додаткових полях стають порожніми", norm({
    "model": {"fields": F},
    "cards": [
        {"fields": {"Код": "200", "Назва": "—", "Приклад": "немає"}},
        {"fields": {"Код": "201", "Назва": "Created", "Приклад": "N/A"}},
    ],
}), [
    {"Код": "200", "Назва": "", "Приклад": ""},
    {"Код": "201", "Назва": "Created", "Приклад": ""},
])

from services.json_repair import parse_reply

print("\nparse_reply (відновлення невалідного JSON від Gemini)")
broken_gemini = r'''
```json
{
"deck_name": "Класична механіка",
"cards": [
{
"fields": {
"Питання": "Як перетворюються прискорення за перетвореннями Галілея?",
"Відповідь": "Прискорення залишаються інваріантними.",
"Формула": "\vec{a} = \vec{a}'

\vec{a} — прискорення в нерухомій системі"
}
},
{
"fields": {
"Питання": "Коли непридатні?",
"Відповідь": "При швидкостях світла.",
"Формула": "c = 3 \cdot 10^8 м/с",
}
},
]
}
```
'''
parsed = parse_reply(broken_gemini)
check("невалідний JSON з LaTeX та переносами відновлено", bool(parsed and len(parsed.get("cards", [])) == 2), True)
check("перша картка містить формулу", "\\vec{a}" in (parsed["cards"][0]["fields"].get("Формула") or ""), True)

print("\njson_repair: переноси рядків vs LaTeX та хімічні символи")
from services.json_repair import repair_json

repaired_nl = json.loads(repair_json(r'{"deck_name":"T","cards":[{"fields":{"Питання":"Line1\nWord","Відповідь":"\\frac{1}{2} + \\nabla f"}}]}'))
check("звичайний перенос \\nWord не ламається", repaired_nl["cards"][0]["fields"]["Питання"], "Line1\nWord")

repaired_latex = json.loads(repair_json('{"deck_name":"T","cards":[{"fields":{"Питання":"Q","Відповідь":"\\frac{1}{2} + \\nabla f"}}]}'))
check("LaTeX \\frac та \\nabla все ще екрануються", "\\frac{1}{2}" in repaired_latex["cards"][0]["fields"]["Відповідь"] and "\\nabla" in repaired_latex["cards"][0]["fields"]["Відповідь"], True)

check("символ Na не стирається як філер", norm({
    "model": {"fields": ["Елемент", "Символ", "Примітка"]},
    "cards": [{"fields": {"Елемент": "Натрій", "Символ": "Na", "Примітка": "None"}}],
}), [{"Елемент": "Натрій", "Символ": "Na", "Примітка": "None"}])

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
