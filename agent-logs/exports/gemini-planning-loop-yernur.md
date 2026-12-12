# Добавить цикл планирования Gemini

> Я Ернур. Ветка feature/planning-loop.\
> Прочитай AGENTS.md, PLAN.md, DECISIONS.md,\
> docs/CONTRACT.md и существующие модули AI и расписания.\
> \
> Соедини генерацию Gemini и check_schedule\
> в ограниченный цикл планирования:\
> \
> 1\. Получить черновик из каталога.\
> 2\. Проверить расписание.\
> 3\. При известных нарушениях передать модели\
> &#x20;  структурированные замечания и запросить исправление.\
> 4\. Повторно проверить исправленный черновик.\
> \
> Не больше трёх генераций суммарно.\
> Учти существующие повторы внутри провайдера:\
> вложенные повторы не должны увеличивать общий лимит.\
> \
> unknown не считай valid и не пытайся исправить\
> недостающие факты выдуманными часами или переходами.\
> Сбой API не подменяй демо или infeasible.\
> \
> Бюджет Рахата пока не подключай и не имитируй.\
> Не выдавай результат за полностью проверенный TripResult.\
> Не меняй app.py, UI, бюджет и общий контракт.\
> \
> Добавь offline-тесты успешного результата, исправления,\
> исчерпания попыток, unknown и ошибки API.\
> Реальные вызовы Gemini сейчас не выполняй.\
> \
> Объясни публичную функцию для будущей интеграции\
> с бюджетом и интерфейсом. Обнови документацию.\
> Не делай commit, push или merge.

<details><summary>8 previous messages</summary>

> Прочитаю правила, контракт и модули AI и расписания, затем добавлю ограниченный цикл и offline-тесты. Реальные вызовы Gemini выполнять не буду.
>
> Ветка `feature/planning-loop`, рабочее дерево чистое. Также применяю `antislop` к новым пояснениям и документации.
>
> <details><summary>Ran a command</summary>
>
> - Ran `Get-Content src/contracts/models.py | Select-Object -Skip 185 -First 135; Get-Content docs/SCHEDULE.md; Get-Content docs/GEMINI.md -Tail 65; Get-Content .gitignore; Get-ChildItem -Name`
>
> </details>
>
> Провайдер сейчас сам отклоняет нарушения часов, длительности и пересечения, поэтому они не доходят до `check_schedule`. Для нового цикла передам эти проверки валидатору расписания, сохранив строгую проверку схемы и ссылок каталога.
>
> Цикл будет вызывать провайдер с одной попыткой за шаг и считать все генерации в общем лимите. `unknown` остановит исправления; ошибка API прервёт запуск с её кодом и числом попыток.
>
> <details><summary>Created 2 files, edited 2 files, ran 2 commands</summary>
>
> - Wrote `./src/ai/__init__.py` (+4 -0)
> - Wrote `./src/ai/gemini.py` (+14 -7)
> - Wrote `./src/ai/planning.py` (+98 -0)
> - Ran `Get-Content src/schedule/__init__.py; Get-Content src/contracts/models.py -TotalCount 185; Get-Content PLAN.md -TotalCount 85; Get-Content DECISIONS.md -TotalCount 65; Get-Content docs/CONTRACT.md -Tail 55`
> - Wrote `./tests/test_ai_planning.py` (+236 -0)
> - Ran `.\.venv\Scripts\python.exe -m pytest tests/test_ai_planning.py tests/test_ai.py tests/test_schedule.py -q`
>
> </details>
>
> Цикл и новые offline-тесты проходят: вместе с тестами AI и расписания — 111 проверок. Подтверждены исправление по структурированным замечаниям, общий лимит для невалидных ответов и исправлений, остановка на `unknown` и немедленный выход при ошибке API. Доверенные оценки переходов передаются модели для выбора зазоров; придуманные моделью длительности по-прежнему отклоняются.
>
> <details><summary>Created a file, edited 6 files, ran a command</summary>
>
> - Wrote `./docs/GEMINI.md` (+8 -0)
> - Wrote `./docs/PLANNING.md` (+124 -0)
> - Wrote `./docs/SCHEDULE.md` (+6 -2)
> - Wrote `./PLAN.md` (+3 -2)
> - Wrote `./README.md` (+11 -4)
> - Ran `.\.venv\Scripts\python.exe -m pip check; .\.venv\Scripts\python.exe -m pytest tests/test_ai_planning.py --collect-only -q`
> - Wrote `./DECISIONS.md` (+45 -0)
> - Wrote `./docs/PLANNING.md` (+7 -0)
>
> </details>
>
> Полный набор прошёл: `200 passed`; `pip check` без конфликтов. Отдельный ручной replay сохранённого черновика через новый API остановился на `unknown` после одной попытки: часы Ыхласа и два перехода остаются неизвестными.
>
> Документация описывает публичную функцию, статусы и будущую интеграцию с бюджетом. Бюджетные исправления должны использовать тот же общий счётчик попыток. Проверяю итоговый diff и ссылки.
</details>

Реализован `src.ai.plan_with_schedule(...)`: генерация → `check_schedule` → структурированные замечания → исправление. Общий лимит — три генерации, включая невалидные ответы; вложенные повторы отключены.

Функция возвращает `PlanningResult` с черновиком, проверкой расписания, metadata и статусом `schedule_valid`, `unknown` либо `attempts_exhausted`. Ошибки API пробрасываются с общим числом попыток. Бюджет и `TripResult` не формируются.

Проверено:

- 29 новых offline-тестов; полный набор — **200 passed**.
- Ручной replay сохранённого черновика — `unknown`, одна попытка.
- `pip check`, `git diff --check` и локальные ссылки — без ошибок.

[Документация API и будущей интеграции](./docs/PLANNING.md) содержит команды повторной проверки. Обновлены README, PLAN и DECISIONS.

Реальных вызовов Gemini не было. UI, бюджет и общий контракт не изменены. Живой прогон исправлений и интеграция остаются открытыми. Commit, push и merge не выполнялись.
