# Подготовка draft PR: feature/real-routing

12 декабря 2026. Backend и безопасная диагностика проверены; draft PR готов
к рассмотрению с явно указанными ограничениями. Автомобильный профиль успешно
проверен между отдельными дорожными точками OSM. Исходные координаты объектов
для driving-car дают HTTP 404 / ORS 2010, поэтому автоматическую полноценную
автомобильную логистику каталожного маршрута не объявлять готовой.
UI/последний участок до входов остаются открытыми.
Commit, push, merge, tag и создание PR агентом не выполнялись.

## Точные команды для владельца

Выполнять только в отдельном worktree на feature/real-routing. Проверить
полный staged diff перед commit; список ниже исключает .env, output/, UI,
бюджет, исторические данные и результаты. Если файлы после этой проверки
менялись, повторить скан секретов и проверки.

```powershell
Set-Location 'C:\Users\yernur\.codex\worktrees\real-routing\travel-planner'
git branch --show-current
git status --short
git add -- .env.example PLAN.md DECISIONS.md docs/CONTRACT.md docs/ROUTING.md docs/ROUTING-PR.md docs/routing-evidence/20261212T174854Z-smoke.json docs/routing-evidence/20261212-driving-access-points.json docs/routing-evidence/20261212-driving-followup.json agent-logs/017-real-routing-summary.md src/planner/service.py src/schedule/validation.py src/routing/__init__.py src/routing/__main__.py src/routing/models.py src/routing/provider.py src/routing/service.py tests/test_routing.py
git diff --cached --check
git diff --cached --stat
git diff --cached --name-only
git diff --cached
git commit -m "Add ORS routing with schedule checks and safe diagnostics"
git push --set-upstream origin feature/real-routing
```

Никакие smoke-команды в этот сценарий не включены: оба разрешённых live-лимита
исчерпаны (первые 3 запроса и дополнительные 2). Не повторять пеший/велосипедный
smoke и не запускать Gemini. Новый PR создавать как **draft**, base=main,
head=feature/real-routing. Перед merge необходимы проверка интеграции и решение
по точкам автомобильного доступа/последнему участку; это не утверждение
одобрения Рахатом или преподавателем.

## Заголовок PR

Add opt-in ORS routing, schedule validation and safe error diagnostics

## Полный текст PR

Маршруты раньше не получали независимые дорожные расстояния и длительности.
Добавлен opt-in backend ORS для walking/cycling/car/taxi: направленный кэш,
ограниченные запросы без повторов, округление времени вверх, отдельный резерв
и возврат недостаточного зазора в существующий цикл исправления расписания.
Безадресный meal/break не снимает дорожное ограничение между ближайшими
известными координатами; неизвестная география остаётся unknown.

Новая оболочка routing-v1 содержит явный режим и legs. Исторические TripRequest,
TripResult и frozen-артефакты сохранены. В новой ветке перед бюджетным расчётом
удаляются транспортные основания: автобусные 240 KZT не становятся ценой
выбранного режима. UI и бюджет Рахата не менялись. Единая инструкция подключения
формы, вывода переходов и UI-проверок находится в docs/ROUTING.md.

Ошибки теперь содержат отдельные nullable http_status и provider_error_code.
Из ограниченного тела HTTP-ошибки извлекается только безопасный числовой ORS-код;
сырой ответ, message, ключ и заголовки не сохраняются. ORS 2010 классифицируется
как POINT_NOT_FOUND, 2009 — NO_ROUTE; HTTP 404 без ORS-кода — HTTP_NOT_FOUND.
Диагностика сохраняется при кэшировании и передаётся в RoutingLeg.

Проверки: **488 offline-тестов passed**; frozen verify — 10 случаев с прежним
хешем каталога; git diff --check без замечаний. Секреты среди изменённых/новых
кандидатов не найдены, .env игнорируется и не отслеживается. Новых зависимостей нет.

Живые свидетельства сохранены раздельно:

- Первый smoke: 3 HTTP-запроса, пешком 630.2 м / 453.7 с, велосипед 647.3 м /
  247.8 с, автомобильный отказ с прежней объединённой диагностикой.
  docs/routing-evidence/20261212T174854Z-smoke.json неизменён.
- Дополнительная серия: только driving-car, ровно 2 HTTP-запроса, без повторов.
  Исходные точки: HTTP 404 / ORS 2010. Отдельные исследовательские дорожные
  точки OSM: 1053.7 м / 144 с → 3 минуты + 5 минут резерва.
  docs/routing-evidence/20261212-driving-followup.json.
- Координаты, точные OSM node/way, версии, теги дорог, даты и источники:
  docs/routing-evidence/20261212-driving-access-points.json.

Радиусы привязки в обеих сериях [100,100] м, без скрытого увеличения. Точки
дорожной сети не заменяют координаты объектов и не подключены к планировщику
автоматически. Они подтверждают дорожный участок, но не официальный вход,
парковку/право остановки и пеший последний участок. Автомобильный маршрут
для исходной каталожной пары остаётся неполным. Успех отдельной пары не
подтверждает покрытие всего Алматы.

Ограничения: нет live traffic; резерв редакционный; taxi использует driving-car,
без отдельной проверки сервиса, подачи/цены/специальных полос. Gemini в этой
задаче не вызывался. Исторические AI-метрики не пересчитывались. Полная живая
сквозная проверка приложения и UI desktop/mobile остаются открытыми.
