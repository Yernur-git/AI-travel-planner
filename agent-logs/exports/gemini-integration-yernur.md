# Подключить Gemini для маршрутов

> Я Ернур. Работаем в ветке feature/gemini-planner.\
> Прочитай AGENTS.md, PLAN.md, DECISIONS.md,\
> docs/CONTRACT.md и существующий каталог.\
> \
> Задача — подключить Gemini API free tier и получить\
> первый реальный маршрут из нашего каталога.\
> \
> Сначала:\
> 1\. Проверь по официальной документации доступные модели,\
> &#x20;  бесплатный тариф и способ подключения.\
> 2\. Объясни, как получить API-ключ и сохранить его локально.\
> &#x20;  Не проси отправлять ключ в чат.\
> 3\. Проверь существующую конфигурацию. Реальный ключ\
> &#x20;  не должен попасть в Git, логи или вывод команд.\
> \
> После настройки ключа:\
> \- реализуй провайдер Gemini и отдельный CLI для проверки;\
> \- используй реальные ID мест и источников из каталога;\
> \- проверяй структуру ответа по существующему контракту;\
> \- не позволяй модели придумывать цены, часы или ссылки;\
> \- обрабатывай отсутствие ключа, исчерпание квоты,\
> &#x20; недоступность сервиса и некорректный ответ;\
> \- не выдавай демо за реальную генерацию.\
> \
> Не меняй app.py, интерфейс и бюджетный модуль Рахата.\
> Если нужна правка общего контракта, сначала объясни её.\
> Не подключай платные услуги.\
> \
> Проведи подходящие тесты. Отдельно укажи, выполнен ли\
> настоящий вызов Gemini: тест с подменённым ответом\
> этого не доказывает.\
> \
> Обнови документацию и объясни ручную проверку.\
> Не делай commit, push или merge.

<details><summary>5 previous messages</summary>

> Проверю документы, каталог и конфигурацию, не выводя значения секретов. Затем сверю модели и бесплатный тариф с официальной документацией Gemini и объясню локальную настройку ключа.
>
> Ветка `feature/gemini-planner` подтверждена, рабочая копия чистая. Проверяю, как принять `PlanDraft` без изменения общего контракта. Применяю навык `antislop` для ясных текстов; интерфейс Рахата не затрагиваю.
>
> В актуальной документации доступ новых проектов к моделям 2.5 ограничен. Проверю современную модель с free tier, чтобы не закладывать устаревший вариант.
>
> Ключа в окружении нет, локальных `.env` и Streamlit secrets тоже нет. `.env.example` содержит пустые значения; Git игнорирует локальные файлы секретов.
>
> Для первого вызова подходит `gemini-3.5-flash-lite`: официальная таблица указывает бесплатные входные и выходные токены. Квоты конкретного проекта нужно смотреть в AI Studio; доступ пока не подтверждён. Подключение Python поддерживается через `google-genai`. На бесплатном тарифе Google может использовать переданные данные для улучшения продуктов. [Тариф](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite), [подключение](https://aistudio.google.com/docs/get-started), [квоты](https://aistudio.google.com/docs/rate-limits).
>
> Создай ключ на странице [API Keys](https://aistudio.google.com/apikey) в проекте с тарифом **Free**, без подключения billing. Если потребуется проверка проекта, пройди её, не переходя на платный тариф. Затем в локальном PowerShell из папки проекта выполни:
>
> ```powershell
> Copy-Item .env.example .env
> notepad .env
> ```
>
> В открывшемся файле заполни `GEMINI_API_KEY` и укажи `GEMINI_MODEL=gemini-3.5-flash-lite`, сохрани и закрой редактор. Не вводи ключ в командную строку и не отправляй его в чат. Сейчас приложение `.env` не загружает; чтение будет добавлено в отдельный CLI после настройки.
>
> Когда локальный .env будет сохранён, сообщи только о готовности и подтверди, что проект в AI Studio имеет тариф Free без подключённого billing. Ключ не присылай.
>
> Каталог загрузился: 5 мест и 13 источников. Подтверждённые часы есть только у центрального музея; у остальных они неизвестны. Первый ответ Gemini поэтому будет черновиком по существующему `PlanDraft`, без заявления о проверенном бюджете или полном расписании. Менять общий контракт для отдельной проверки провайдера не требуется.
>
> Текущие тесты прошли: **84 passed**. Проверка отслеживаемых файлов и 7 доступных Git-коммитов не нашла строк стандартного формата Google API key; это ограниченная проверка, не универсальный аудит секретов. Сохраню инструкции и результаты предварительной проверки в документации. Реального вызова Gemini ещё не было.
</details>

Предварительная проверка завершена. Ветка `feature/gemini-planner` подтверждена.

- Кандидат: **`gemini-3.5-flash-lite`**. В официальном [тарифе](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite) входные и выходные токены бесплатны для Free tier. Доступ и квоты вашего проекта ещё не проверены.
- Подключение Python: официальный SDK `google-genai`.
- Ключа и локального `.env` сейчас нет. Игнорирование секретов работает. В отслеживаемых файлах и 7 коммитах стандартный шаблон Google API key не найден.
- Существующие тесты: **84 passed**. **Настоящий вызов Gemini не выполнен**, маршрут пока не получен.

Создай ключ в [Google AI Studio](https://aistudio.google.com/apikey), выбрав проект **Free без billing**. Затем из папки проекта:

```powershell
Copy-Item .env.example .env
notepad .env
```

В редакторе заполни `GEMINI_API_KEY` и установи `GEMINI_MODEL=gemini-3.5-flash-lite`. Сохрани файл. Ключ в чат не отправляй и в командную строку не вставляй.

Инструкция и результаты сохранены в [docs/GEMINI.md](./docs/GEMINI.md); обновлены README, PLAN и DECISIONS. Код приложения, контракт, UI и бюджет Рахата не менялись. Commit, push и merge не выполнялись.

Сообщи только: **«Ключ сохранён, проект Free, billing не подключён»**. После настройки продолжу реализацию провайдера, CLI и проверку настоящего вызова согласно заданной последовательности.

> Локальный .env сохранён. В AI Studio проверил:\
> проект на Free tier, billing не подключён.\
> Можешь продолжать.

<details><summary>10 previous messages</summary>

> Продолжу: проверю наличие локальных настроек без вывода ключа, реализую отдельный провайдер и CLI, затем запущу тесты и настоящий вызов Gemini. `app.py`, UI и бюджет Рахата останутся без изменений.
>
> <details><summary>Ran a command</summary>
>
> - Ran `@'
> import inspect
> from google import genai
> from google.genai import types
> from dotenv import dotenv_values
> from pathlib import Path
> config=dotenv_values('.env',interpolate=False)
> print('key_configured='+str(bool(config.get('GEMINI_API_KEY'))))
> print('expected_model_configured='+str(config.get('GEMINI_MODEL')=='gemini-3.5-flash-lite'))
> print('sdk='+__import__('importlib.metadata').metadata.version('google-genai'))
> print('client_signature='+str(inspect.signature(genai.Client)))
> print('retry_fields='+str(types.HttpRetryOptions.model_fields.keys()))
> with genai.Client(api_key='[REDACTED_SECRET]') as client:
>  print('create_signature='+str(inspect.signature(client.interactions.create)))
> '@ | .\.venv\Scripts\python.exe -`
>
> </details>
>
> Локальные настройки найдены, модель указана верно; значение ключа не выводилось. Установлены `google-genai 3.6.1` и `python-dotenv 1.2.4`.
>
> CLI будет показывать диагностический `PlanDraft`. Цены, часы и ссылки будут браться только из каталога. Свободные объяснения модели заменю текстом, построенным из выбранных интересов, чтобы неподтверждённые факты не попали в результат.
>
> <details><summary>Created 5 files, edited a file, ran a command</summary>
>
> - Wrote `./data/gemini-request.example.json` (+11 -0)
> - Wrote `./requirements.txt` (+2 -0)
> - Wrote `./src/ai/__init__.py` (+1 -0)
> - Wrote `./src/ai/__main__.py` (+74 -0)
> - Wrote `./src/ai/gemini.py` (+204 -0)
> - Ran `@'
> from google import genai
> import inspect
> with genai.Client(api_key='[REDACTED_SECRET]') as c:
>  print(inspect.getfile(type(c.interactions)))
> '@ | .\.venv\Scripts\python.exe -; rg -n 'max_output_tokens|status.*completed|class GenerationConfig' .venv/Lib/site-packages/google/genai/interactions* -g '*.py'`
> - Wrote `./tests/test_ai.py` (+176 -0)
>
> </details>
>
> Провайдер и CLI реализованы, 32 новых теста прошли; зависимости совместимы. Первый запуск CLI завершился ошибкой `SERVICE_UNAVAILABLE`, маршрут не выдан. Проверю, дошёл ли запрос до сервиса или был отклонён локально SDK. Выведу только тип ошибки и безопасные диагностические признаки, без ключа и сырого текста исключения.
>
> <details><summary>Ran a command</summary>
>
> - Ran `.\.venv\Scripts\python.exe -m src.ai --request data/gemini-request.example.json --max-attempts 2 > output/gemini-first.json; if ($LASTEXITCODE -ne 0) { Get-Content -Encoding utf8 output/gemini-first.json } else { @'
> import json,sys
> from pathlib import Path
> sys.stdout.reconfigure(encoding='utf-8')
> r=json.loads(Path('output/gemini-first.json').read_text(encoding='utf-8-sig'))
> print(json.dumps(r['metadata'],ensure_ascii=False))
> names={p['place_id']:p['name'] for p in r['places']}
> for d in r['draft']['days']:
>  print(d['date'])
>  for a in d['activities']:
>   print(a['start_time'],a['end_time'],names.get(a['place_id'],a['kind']))
> print('source_count='+str(len(r['sources'])))
> '@ | .\.venv\Scripts\python.exe - }`
>
> </details>
>
> Получен первый настоящий черновик Gemini из каталога. Финальный запуск принял ответ со второй генерации после отклонения первого:
>
> - 26 ноября, 10:00–11:30: центральный музей;
> - 11:30–12:00: питание;
> - 12:00–13:00: музей Ыхласа.
>
> Сохранены реальные ID и 5 источников каталога. Это пока черновик: часы музея Ыхласа, переходы и расходы не проверены. Во время предыдущих запусков также наблюдался ответ сервиса HTTP 503; сбои не подменялись демо. Завершу граничные проверки и запишу результаты запусков.
>
> <details><summary>Created a file, edited 7 files, ran 2 commands</summary>
>
> - Wrote `./src/ai/gemini.py` (+5 -2)
> - Wrote `./tests/test_ai.py` (+51 -1)
> - Ran `rg -n 'Gemini|SDK|настройк|провайдер|ключ' README.md PLAN.md docs/GEMINI.md; git status --short; Get-Content -Encoding utf8 eval/results/gemini-first.json | Select-Object -First 85`
> - Wrote `./.env.example` (+1 -1)
> - Wrote `./docs/GEMINI.md` (+34 -12)
> - Wrote `./PLAN.md` (+6 -6)
> - Wrote `./README.md` (+12 -6)
> - Wrote `./DECISIONS.md` (+16 -0)
> - Wrote `./PLAN.md` (+1 -1)
> - Wrote `./README.md` (+1 -1)
> - Wrote `./agent-logs/004-gemini-summary.md` (+27 -0)
> - Wrote `./docs/GEMINI.md` (+1 -1)
> - Ran `git diff --check; git status --short; @'
> import json, os, re, subprocess, sys
> from pathlib import Path
> from src.ai.gemini import load_settings
> sys.stdout.reconfigure(encoding='utf-8')
> secret=[REDACTED_SECRET]
> paths=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z']).split(b'\0')
> files=[Path(p.decode('utf-8')) for p in paths if p]
> print('actual_key_matches_in_git_candidates='+str(sum(secret.encode() in p.read_bytes() for p in files if p.is_file())))
> print('google_key_pattern_matches='+str(sum(bool(re.search(rb'AIza[0-9A-Za-z_-]{35}',p.read_bytes())) for p in files if p.is_file())))
> missing=[]
> for p in [Path(x) for x in ('README.md','PLAN.md','DECISIONS.md','docs/GEMINI.md','agent-logs/004-gemini-summary.md')]:
>  for target in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf-8')):
>   if '://' not in target and not target.startswith('#') and not (p.parent/target.split('#')[0]).exists(): missing.append((str(p),target))
> print('missing_local_links='+str(missing))
> protected=['app.py','src/contracts/models.py','data/places.json','data/sources.json','docs/CONTRACT.md']
> changed=subprocess.check_output(['git','diff','--name-only'],text=True).splitlines()
> print('protected_files_changed='+str([p for p in changed if p in protected or p.startswith(('src/ui/','src/budget/'))]))
> env=dict(os.environ,GEMINI_API_KEY='')
> run=subprocess.run([sys.executable,'-m','src.ai','--request','data/gemini-request.example.json'],env=env,capture_output=True,encoding='utf-8')
> r=json.loads(run.stdout)
> print('manual_missing_key_cli='+str((run.returncode,r['error'],r['attempts'],r['draft'])))
> print('env_ignored='+str(subprocess.run(['git','check-ignore','-q','.env']).returncode==0))
> '@ | .\.venv\Scripts\python.exe -`
>
> </details>
>
> Итоговые проверки прошли: **125 тестов**, `pip check` без конфликтов, ссылки документации корректны. Ручной запуск без ключа вернул `MISSING_API_KEY`, `attempts=0`, `draft=null`. Точное значение локального ключа не найдено среди файлов, доступных для добавления в Git; `.env` игнорируется.
>
> Принятый реальный результат сохранён в `eval/results/gemini-first.json`. Приложение Рахата, общие модели и данные каталога не изменены.
>
> <details><summary>Edited a file</summary>
>
> - Wrote `./agent-logs/004-gemini-summary.md` (+2 -0)
>
> </details>
</details>

Gemini подключён. **Настоящий вызов выполнен**, первый черновик из каталога сохранён в [gemini-first.json](./eval/results/gemini-first.json).

Маршрут на 26 ноября:

- 10:00–11:30 — центральный музей;
- 11:30–12:00 — питание;
- 12:00–13:00 — музей Ыхласа.

Это черновик: бюджет не рассчитан, часы Ыхласа и переходы неизвестны. Финальный запуск принял вторую генерацию; предыдущие ошибки, включая HTTP 503, зафиксированы.

Добавлены провайдер, CLI, проверки ответа и обработка ошибок. **125 тестов прошли**, зависимости совместимы. Ключ не найден среди кандидатов Git; `.env` игнорируется.

Повторный запуск из корня проекта:

```powershell
.\.venv\Scripts\python.exe -m src.ai --request data/gemini-request.example.json --max-attempts 2
```

[Документация и ограничения](./docs/GEMINI.md) обновлены. `app.py`, UI, бюджет Рахата и общий контракт не менялись. Commit, push и merge не выполнялись.
