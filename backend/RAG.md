# UniPath AI · RAG V1

Все команды выполняются в PowerShell из backend. Используйте существующий backend/.env с GEMINI_API_KEY и SECRET_KEY. В копии проекта нет ваших ключей или базы данных.

## Запуск с SQLite

```powershell
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements-semantic.txt
python manage.py migrate
python manage.py test
python manage.py createsuperuser
python manage.py runserver
```

Если суперпользователь уже есть, пропустите createsuperuser. Для нового окружения сначала выполните python -m venv venv. При первом запуске семантического поиска потребуется интернет для загрузки весов sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2. Модель работает на CPU, векторы имеют 384 компонента. Для экономии места можно установить CPU-сборку torch заранее.

Для быстрого старта без модели установите только requirements.txt и задайте `$env:RAG_MODE="keyword"` до запуска команд. Это поиск по совпадению слов без перевода и морфологии. По умолчанию RAG_MODE=semantic. При смене режима заново импортируйте все документы под прежними названиями. Поиск учитывает только текущий режим.

## Наполнение базы

1. Откройте http://127.0.0.1:8000/admin/knowledge/source/ под суперпользователем. Нажмите «Добавить PDF».
2. Укажите уникальное название с вузом, программой и семестром. Для кликабельных ссылок добавьте URL исходного PDF. Повторный импорт с тем же названием заменяет предыдущую версию. URL не скачивается.
3. Загружайте только публичные документы из проверенных источников. Все пользователи могут получить выдержки. Запрос, история и найденные фрагменты передаются в Gemini. Сам файл не сохраняется. Сканам нужен OCR. Импорт синхронный, для крупных документов используйте CLI.
4. В другом терминале из frontend выполните npm ci при отсутствии node_modules, затем npm run dev. Откройте http://localhost:3000/chat и раскройте источник под ответом.

Альтернативный импорт и проверка поиска без вызова Gemini (подставьте путь к своему PDF):

```powershell
python manage.py index_pdf .\guide.pdf --title "Example University 2027"
python manage.py search_pdf "IELTS"
```

Проверяйте найденные страницы на известных вопросах и вопросах без ответа. Порог RAG_MIN_SCORE=0.40 предварительный, его нужно подобрать на реальных документах. Фрагменты до 420 символов с перекрытием примерно 75. Включаются до пяти совпадений. Учитывается только текущий текст запроса, поэтому для коротких уточнений повторите название программы.

Если документы не подтверждают ответ, по умолчанию вызывается Gemini для общего объяснения. Задайте RAG_ALLOW_GENERAL=false для отключения. Опциональный RAG_WEB_SEARCH=true включает поиск с Google перед общим ответом. При этом вопрос передаётся Google, возможны расходы. Для строгого режима отключите обе опции. Проверка номеров не гарантирует правильность вывода. API POST /api/chat/ сохраняет reply и добавляет mode и sources.

## PostgreSQL с pgvector (по желанию)

Добавьте в backend/.env значения POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD и при необходимости POSTGRES_PORT. Используйте собственный пароль. Запустите Docker Desktop.

```powershell
python -m pip install -r requirements-postgres.txt
docker compose up -d db
python manage.py migrate
python manage.py createsuperuser
```

Дождитесь готовности Postgres перед миграцией. Это отдельная база. Данные из SQLite автоматически не переносятся. Миграция активирует расширение vector. Для небольшого корпуса векторы хранятся в JSON и приводятся к vector(384) при точном поиске по косинусному расстоянию. Индекса HNSW нет. SQLite вычисляет сходство в Python. Для возврата к SQLite уберите POSTGRES_DB из окружения и перезапустите сервер.

Тесты используют реальные PDF в памяти и заглушки для Gemini и эмбеддингов. Для оценки качества отдельно проверьте реальные вопросы на русском и немецком по одной и той же странице.

## V1.1

`python manage.py search_pdf "Нужно ли повторно загружать документы для каждого университета?" --debug` выводит ближайшие фрагменты, первые восемь координат и норму вектора. Для всех координат укажите --full-vector. PASS означает включение в контекст, LOW означает оценку ниже порога, LIMIT означает выход за пределы пяти результатов. В режиме диагностики сравнение выполняется в Python. Запросов к Gemini нет.

Модель и температура задаются через GEMINI_MODEL и GEMINI_TEMPERATURE в backend/.env. Перезапустите Django после изменений. Несколько вопросов с разделителем «? » обрабатываются отдельно, максимум три части. Для каждой возможны отдельные вызовы Gemini для PDF, веб-поиска и общего объяснения. В API поле parts содержит ответ, режим и источники для каждого вопроса. Веб-ответ требует метаданных Google с подтверждающими ссылками. Тип источника не гарантирует точность фактов.
## V1.2 · Official sources

Run from backend with the virtual environment active. Start with python manage.py migrate. Reimport existing PDFs to refresh sentence boundaries. The reviewed URLs and topic markers live in apps/knowledge/official.py. No API key or Gemini request is needed to sync.

- python manage.py sync_sources --dry-run   (download and validate only)
- python manage.py sync_sources --only upload vpd status kiel
- python manage.py sync_sources   (refresh all seven approved pages)
- python manage.py sync_sources --evaluate   (local retrieval check, no generation)
- python manage.py search_pdf "HAW Kiel Computer Science 180 ECTS" --debug

Each site can reject automated access. A denial, timeout, redirect, missing heading, missing required terms or a drop of more than half the chunks keeps the previous version and yields a nonzero exit status. Other pages can still update. Unchanged articles refresh checked without re-embedding. Avoid concurrent syncs. Watch the managed and checked fields in Django admin. Managed HTML expires from retrieval after 30 days without a successful check. This date describes a fetch, not the publication date. Manual PDFs do not expire. HTML uses internal page 0, exposed as null in the API.

The four regression questions require the original German checklist and semantic mode. The report shows the rank of the first matching excerpt in the top five, or MISS. A refresh that loses a previously matched answer is rolled back for that page. This is a limited regression guard, not a factuality test. Expand quality.py for new programmes and semesters. Explicit HAW Kiel queries are scoped to www.haw-kiel.de. The FAQ concerns the MSc Computer Science, not every HAW programme. No web links are followed and no general web search is enabled by this importer.

Optional weekly updates on Windows, from backend in PowerShell, under your own interactive user. First verify a manual sync. Skip registration if the task name already exists.

```powershell
$action = New-ScheduledTaskAction -Execute (Resolve-Path .\venv\Scripts\python.exe).Path -WorkingDirectory (Get-Location).Path -Argument "manage.py sync_sources"
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 12pm
$options = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "UniPath-Official-Sync" -Action $action -Trigger $trigger -Settings $options
```

Check LastTaskResult via Get-ScheduledTaskInfo -TaskName UniPath-Official-Sync. Rerun manually for details on partial failures. To pause, use Disable-ScheduledTask -TaskName UniPath-Official-Sync.
