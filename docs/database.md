# База данных сервиса

Сервис пока хранит проекты в папках (`service/storage.py`). База заведена рядом: схема,
миграции и слой доступа готовы и проверены, к `Workflow` она ещё не подключена. Ядро
(`floorplan_engine` без `service/`) о базе не знает и не узнает: оно собирает чертёж из папки.

## Запуск локально

```bash
cp .env.example .env                 # пароль и порт локальной базы
docker compose up -d db              # Postgres 17, контейнер floorplan-engine-db, порт 5433
export DATABASE_URL=postgresql+psycopg://floorplan_engine:floorplan_engine@localhost:5433/floorplan_engine
uv run alembic upgrade head          # создать или обновить таблицы
```

Новая миграция после правки таблиц в `src/floorplan_engine/service/db/models/`:

```bash
uv run alembic revision --autogenerate -m "что изменилось"
```

Тесты базы (`tests/service/`) идут на тестовом Postgres из `docker compose` (порт 5433, база `*_test`, миграции Alembic — `tests/service/conftest.py`); Postgres не запущен — пропускаются, `TEST_REQUIRE_DB=1` делает пропуск ошибкой.

## Код

| Модуль | Что в нём |
| --- | --- |
| `service/db/models/` | Таблицы (SQLAlchemy 2) по темам: `accounts.py` — студии, пользователи, вход; `projects.py` — проекты, доступ к проекту, журнал, исходники и выжимки; `versions.py` — версии модели и редакции, вопросы, ответы, треды и заметки, сборки, прайсы, расход LLM; `work.py` — монтаж по задачам; `feedback.py` — отзывы; общая база и помощники колонок — `base.py`. Все — на одном `Base.metadata`, импорт — из пакета (`db.models`). JSON — `jsonb` |
| `service/db/session.py` | Подключение: `DATABASE_URL`, `make_engine`, `make_sessions`. База — только Postgres (решение D-045): схему строят миграции, `create_tables` и SQLite убраны |
| `tests/service/conftest.py` | Тесты базы — на Postgres из `docker-compose.yml`, своя база `floorplan_engine_test` (`TEST_DATABASE_URL`, имя обязано кончаться на `_test` — она пересоздаётся): миграции вверх, вниз до нуля и снова вверх, после теста таблицы очищаются; `test_db.test_migrations_match_models` сверяет схему миграций с моделями. Postgres не запущен — пропуск, `TEST_REQUIRE_DB=1` — ошибка |
| `service/db/repositories.py` | Проекты, источники (без повторов по sha256), кэш выжимок по версии алгоритма, версии модели (новая версия — сразу в таблицы вопросов, `questions.ingest`), расход LLM. Функции не делают commit — транзакцией управляет вызывающий |
| `service/db/questions.py`, `service/db/questions_yaml.py` | Вопросы и ответы в базе (раздел «Вопросы и ответы»): разбор версии в строки и ревизии (`ingest`), тексты YAML из таблиц (`texts`, `snapshot`), вопросы кода из отчёта сборки (`record_code`), история (`history`), заполнение миграцией (`backfill`); разбор и сборка текста YAML без базы — `questions_yaml` |
| `service/db/threads.py` | Треды вопросов (раздел «Вопросы и ответы», «Треды»): тред нового вопроса и ответы в него (`follow`), сообщения, принятие, закрытие, итог проверки, новый вопрос вместо нерешённого (`follow_up`), заполнение тредов вопросов без треда (`backfill`; миграция `0022` держит свою замороженную копию) |
| `service/db/revisions.py` | Редакции проекта («Редакции» ниже): v1 первой версии модели сама (`fix_first` из `add_model_version`), фиксация (`fix`, `project_store.fix_revision` — со сборкой, если её нет), подпись (`relabel`), сборка, по которой открывается редакция (`build_of`), сборки, которые не удаляются (`kept_builds`) |
| `service/db/notes.py` | Заметки на листах («Заметки на листах» ниже, `docs/notes-mode.md`): якорь и его проверка по `.epd` сборки (`parse_anchor`, `epd_anchors`, `check_anchor`), заведение с номером (`create`), правка ИИ (`apply` → `applied`, `ask` → вопрос автору), перерисовка (`resolve_applied` из `project_store.build`, `redraw_failed`) |
| `service/db/purchase.py` | Закупка материалов (`docs/purchasing.md`): потребность из строк материалов электрических задач плана, товар слоями (`purchase_item.product` → `studio_product` студии → главной), запас и упаковки — ядро `electrical/purchase.py`, правки по стороне (`side_of`: студия, заказчик — свои строки, монтажник — «на объекте»), доп. материалы, каталог студии. Без commit |
| `service/db/work.py`, `service/db/work_tasks.py`, `service/db/work_records.py` | Монтаж по задачам (`docs/work-tasks.md`): план из черновика `.epd`, его жизнь, статусы и права на них, действия студии за заказчика (`on_behalf`), галочки приёмки, строки, суммы (`totals`) — `work.py`; задачи: добавить, править, порядок, `after` без круга, объединить, перенести строки, удалить — `work_tasks.py`; фото в хранилище, комментарии, оплаты — `work_records.py`. Без commit, как `repositories.py` |
| `migrations/` | Alembic: `env.py`, `versions/0001_initial.py` |

## Схема

Пометка «новое» — что добавила миграция `0002_auth_access.py` (2026-10-28) к `0001_initial.py`.
Таблица сессий в базе — `user_session`.

```mermaid
erDiagram
  APP_USER {
    uuid id PK
    string email UK
    string name "новое"
    string account_type "новое: client | pro"
    bool is_superuser "новое: владелец платформы, видит всё"
    bool is_active "новое: блокировка"
    timestamp last_login_at "новое"
    timestamp created_at
  }
  OAUTH_ACCOUNT {
    uuid id PK "новое"
    uuid user_id FK
    string provider "google | apple | …"
    string provider_user_id "UK с provider"
    string email
    timestamp created_at
  }
  SUPPORT_GRANT {
    uuid id PK "новое: доступ разработчика к проекту"
    uuid project_id FK
    uuid user_id FK "разработчик"
    uuid granted_by FK "владелец студии"
    text reason
    timestamp expires_at
    timestamp revoked_at
  }
  STUDIO {
    uuid id PK
    string name "студия или бригада монтажника"
    string kind "новое: studio | personal (хозяин квартиры)"
    bool core "главная студия: её прайс — основа остальных (0026)"
    numeric assistant_usd "лимит ассистента в месяц, $; null — обычный (0030)"
    timestamp created_at
  }
  MEMBERSHIP {
    uuid studio_id PK, FK
    uuid user_id PK, FK
    string role "owner | designer | installer"
  }
  PROJECT_MEMBER {
    uuid project_id PK, FK "новое"
    uuid user_id PK, FK
    string role "client | installer"
    uuid invited_by FK
    timestamp created_at
  }
  INVITE {
    uuid id PK "новое"
    string email
    uuid studio_id FK "или"
    uuid project_id FK "или"
    string role
    string token_hash UK
    uuid invited_by FK
    timestamp expires_at
    timestamp accepted_at
  }
  ACCESS_CODE {
    uuid id PK "новое: код доступа к проекту"
    uuid project_id FK
    string code_hash UK
    string code "сам код, для копирования в админке; null — выдан до 0019"
    string label "кому выдан"
    string role "viewer | client_code"
    uuid created_by FK
    timestamp expires_at
    timestamp revoked_at
    int uses
  }
  USER_SESSION {
    uuid id PK "новое"
    uuid user_id FK
    string token_hash UK
    string user_agent
    timestamp created_at
    timestamp last_seen_at
    timestamp expires_at
  }
  STUDIO_PROFILE {
    uuid studio_id PK, FK
    text organization
    string stage
    json signatures
  }
  SYMBOL {
    uuid id PK
    uuid studio_id FK
    string point_type
    text object_key
  }
  PROJECT {
    uuid id PK
    uuid studio_id FK
    string name
    string slug UK "папка projects/<slug> в просмотре; у проекта API сервиса — его id"
    string state "created … built"
    text message
    int round
    jsonb services "включённые сервисы; null — все (0018)"
    bool assistant_on "ассистент отвечает заказчику сам (0030); по умолчанию да (0035)"
    numeric assistant_usd "лимит ассистента в месяц, $; null — обычный (0030)"
    jsonb setup_talk "стартовый чат заказчика [{who, text, at}]; null — нет (0035)"
    timestamp created_at
    timestamp updated_at
  }
  SOURCE {
    uuid id PK
    uuid project_id FK
    text file_name
    string sha256 "UK с project_id"
    string kind
    int pages
    text object_key
  }
  FACTS_PAGE {
    uuid id PK
    uuid source_id FK
    int page
    string algo_version
    float scale_mm
    float confidence
    json facts
  }
  MODEL_VERSION {
    uuid id PK
    uuid project_id FK
    int version "UK с project_id"
    text room_yaml
    text electrical_yaml
    text intake_yaml
    text answers_yaml
    text wiring_yaml "новое: правки трасс"
    text plumbing_yaml "вода и канализация"
    text variant_yaml "вариант проводки из просмотра"
    text furniture_yaml "план мебели (2026-11-15)"
    string author "analyzer | user | operator"
    uuid user_id FK "новое: кто именно"
    timestamp created_at
  }
  REVISION {
    uuid id PK "0025: редакция — v1, v2… в списке версий"
    uuid project_id FK "номер UK с project_id"
    int number
    text label "подпись, может быть пустой"
    uuid model_version_id FK "UK: версия — не больше одной редакции"
    string author "system | user | operator"
    uuid user_id FK
    timestamp created_at
  }
  QUESTION {
    uuid id PK "0017: вместо черновых round, question, answer"
    uuid project_id FK
    string qid "UK с project_id"
    string source "analyzer | studio | operator | code"
    int position "место в intake.yaml; пусто — не пишется туда"
  }
  BUILD {
    uuid id PK
    uuid model_version_id FK
    string status
    json report
    timestamp created_at
  }
  BUILD_FILE {
    uuid id PK
    uuid build_id FK
    string kind "dxf | epd | pdf | xlsx | csv | png"
    text name
    text object_key
  }
  PRICE_LIST {
    uuid id PK "новое: свой id"
    uuid studio_id FK "общий прайс студии — или"
    uuid project_id FK "прайс проекта"
    string currency
    string date
    json items
    json board_kit
    timestamptz updated_at "новое: когда записан, для админки"
  }
  USAGE {
    uuid id PK
    uuid project_id FK
    int round
    string kind "analyze | check | assistant (0030)"
    uuid thread_id FK "тред, ради которого вызов (0030)"
    uuid user_id FK "кому отвечал ассистент (0030)"
    uuid access_code_id FK "или код доступа (0030)"
    string backend
    string model
    int input_tokens
    int output_tokens
    numeric cost_usd
    timestamp created_at
  }
  AUDIT_EVENT {
    uuid id PK "новое"
    uuid project_id FK
    uuid user_id FK
    string action "login | answer | wiring_edit | build | invite | download | support_access"
    json payload
    timestamp created_at
  }

  APP_USER ||--o{ MEMBERSHIP : "в студиях"
  STUDIO ||--o{ MEMBERSHIP : "сотрудники"
  APP_USER ||--o{ PROJECT_MEMBER : "доступ к проектам"
  PROJECT ||--o{ PROJECT_MEMBER : "клиент, монтажник"
  APP_USER ||--o{ USER_SESSION : "сессии"
  APP_USER ||--o{ OAUTH_ACCOUNT : "вход через Google и др."
  APP_USER ||--o{ SUPPORT_GRANT : "доступ для поддержки"
  PROJECT ||--o{ SUPPORT_GRANT : "кому открыт"
  STUDIO ||--o{ INVITE : "приглашения в студию"
  PROJECT ||--o{ INVITE : "приглашения в проект"
  PROJECT ||--o{ ACCESS_CODE : "коды доступа"
  STUDIO ||--o| STUDIO_PROFILE : "штамп"
  STUDIO ||--o{ SYMBOL : "библиотека УГО"
  STUDIO ||--o{ PROJECT : "проекты"
  STUDIO ||--o| PRICE_LIST : "общий прайс"
  PROJECT ||--o| PRICE_LIST : "свой прайс"
  PROJECT ||--o{ SOURCE : "источники"
  SOURCE ||--o{ FACTS_PAGE : "выжимка по страницам"
  PROJECT ||--o{ MODEL_VERSION : "версии YAML"
  MODEL_VERSION ||--o| REVISION : "редакция"
  PROJECT ||--o{ QUESTION : "вопросы (ревизии — ниже)"
  MODEL_VERSION ||--o{ BUILD : "сборки"
  BUILD ||--o{ BUILD_FILE : "файлы сборки"
  PROJECT ||--o{ USAGE : "расход LLM"
  PROJECT ||--o{ AUDIT_EVENT : "журнал"
  APP_USER ||--o{ AUDIT_EVENT : "кто"
```

### Вопросы и ответы (решение D-162 (заменено D-216), миграция `0017`)

Правда о вопросах и ответах — таблицы ниже; `intake.yaml` и `answers.yaml` — формат обмена на
границе: сборка, анализатор, `project push`/`pull`. Правила — `service/db/questions.py` (таблицы),
`service/db/questions_yaml.py` (текст YAML), треды — `service/db/threads.py` (ниже, «Треды»).

```mermaid
erDiagram
  PROJECT ||--o{ QUESTION : "вопросы"
  QUESTION ||--o{ QUESTION_REVISION : "формулировка"
  QUESTION ||--o{ ANSWER_REVISION : "ответы"
  MODEL_VERSION ||--o{ QUESTION_REVISION : "где появилась"
  MODEL_VERSION ||--o{ ANSWER_REVISION : "где появилась"
  QUESTION {
    uuid id PK
    uuid project_id FK "CASCADE"
    string qid "q1, panel_input…; UK с project_id"
    string source "analyzer | studio | operator | code — кто завёл"
    string stage
    text target
    jsonb also
    string object "элемент чертежа: point:<id> | wall:<комната>.<стена>; пусто — нет (0027)"
    string unit
    string audience "studio | client | installer"
    string kind "value | choice | text | groups (answer в YAML)"
    jsonb options
    jsonb option_labels
    int position "место в intake.yaml; пусто — вопрос кода, снятый или известный только по ответу"
  }
  QUESTION_REVISION {
    uuid id PK
    uuid question_id FK "CASCADE"
    int number "1, 2… в вопросе; UK с question_id"
    text text
    jsonb assumption
    string severity
    text note "комментарий YAML рядом с вопросом"
    string reason "new | edit | removed | restored | superseded"
    string author "analyzer | operator | user | code"
    uuid user_id FK "SET NULL"
    string author_label "«код: Иван» или имя из log"
    uuid model_version_id FK "SET NULL"
  }
  ANSWER_REVISION {
    uuid id PK
    uuid question_id FK "CASCADE"
    int number "UK с question_id"
    jsonb value "как в answers.yaml; пусто — ответ снят"
    string state "pending | resolved | returned — у текстового ответа"
    text comment "returned: что спрашивает студия"
    jsonb log "запись log из answers.yaml как есть"
    string author
    uuid user_id FK
    string author_label
    uuid model_version_id FK
  }
```

- **Запись.** Каждая новая версия модели (`repositories.add_model_version`: push, импорт, ответ и
  мастер в просмотре, вывод анализатора через push) разбирается в таблицы (`questions.ingest`):
  новый qid — строка `question`; другая формулировка или определение — ревизия `edit`; вопроса нет
  в `intake.yaml` — ревизия `removed`, вернулся — `restored`; другой ответ или запись `log` —
  ревизия ответа, ответа нет — ревизия без значения. Битый или неверный файл не разбирается:
  проверка сообщит, таблицы хранят последнее верное. Автор — автор версии (`analyzer`,
  `operator`, `user`), её `user_id`, подпись — кода доступа или имя из `log` (только если запись
  `log` новая: чужая старая запись автора не называет).
- **Ответы из просмотра** идут прежней функцией ядра (`save_answer`, `save_answers`, `save_wizard`,
  `review_answer`) во временной папке, где `intake.yaml` и `answers.yaml` собраны из таблиц: так
  сохраняются все правила — ответ с новой ошибкой проверки не сохраняется, разобранный ответ можно
  изменить, но не снять, `log` пишется. Результат — новая версия модели и ревизии от пользователя.
  Просмотр над папкой (`view` без базы) работает с файлами, как раньше.
- **Чтение.** Тексты последней версии для сборки и `pull` собираются из таблиц
  (`questions.texts`, `project_store.project_files`); текст версии служит основой: те же данные —
  тот же текст байт в байт (тот же `answers_digest`), другой ответ — правка строки с сохранением
  комментариев (`answers_file.edit_answers`), другие вопросы — новый раздел `questions` с
  комментариями из `note`, разделы `sources` и `stages` — из текста версии. `model_version.intake_yaml`
  и `answers_yaml` остаются снимком, собранным из таблиц (`questions.snapshot`).
- **Вопросы кода** (`panel_…`, `heating_…`) после сборки записываются из отчёта с `source = code`
  (`questions.record_code`), ревизия — при изменении текста или определения; в `intake.yaml`
  они не пишутся. Ответ на вопрос, которого ещё нет (вопрос щита до первой сборки, ответ на
  снятый вопрос), заводит строку `question` без формулировки.
- **Миграция `0017`** удаляет неиспользуемые `round`, `question`, `answer` (заготовка из `0001`) и
  заполняет новые таблицы из всех версий моделей по порядку (`questions.backfill`; вопросы кода —
  из последней сборки каждой версии). Проверено на копии локальной базы (19 версий, 3 проекта):
  тексты из таблиц совпадают со снимками. Откат удаляет ревизии; тексты версий остаются.
  Заполнение идёт кодом сегодняшнего дня, поэтому колонки, добавленные позже (`question.object`,
  `0027`), `0017` добавляет на время заполнения и снимает после (`_later_columns`).
- **`object` вопроса** (решение D-266, миграция `0027`) — элемент чертежа, о котором
  вопрос: ключ в формате якоря заметки (`point:<id>`, `wall:<комната>.<стена>`, виды —
  `model/intake.ANCHOR_KINDS`). Часть определения вопроса, как `target`: другое значение — ревизия
  `edit`; новый вопрос по `follow_up` берёт `object` старого. Вопросы кода `heating_<регулятор>`
  ставят `point:<регулятор>`. У вопросов до `0027` пусто.
- **Треды** (решение D-216, миграция `0022`; план целиком — `docs/question-threads.md`).
  Вопрос обсуждается в треде: сообщения адресата и студии, одно из них студия принимает как ответ.

  ```mermaid
  erDiagram
    PROJECT ||--o{ QUESTION_THREAD : "треды"
    QUESTION ||--o{ QUESTION_THREAD : "обсуждение"
    QUESTION_THREAD ||--o{ THREAD_MESSAGE : "сообщения"
    QUESTION_THREAD ||--o| QUESTION_THREAD : "previous_thread_id"
    MODEL_VERSION ||--o| QUESTION_THREAD : "result_version_id"
    QUESTION_THREAD {
      uuid id PK
      uuid project_id FK "CASCADE"
      uuid question_id FK "CASCADE; пусто — заметка или общий тред"
      uuid previous_thread_id FK "SET NULL; предыдущий нерешённый тред цепочки"
      string state "open | checking | resolved | superseded | closed"
      uuid accepted_message_id FK "SET NULL"
      uuid result_version_id FK "SET NULL; версия модели по ответу"
      datetime created_at
      datetime closed_at
    }
    THREAD_MESSAGE {
      uuid id PK
      uuid thread_id FK "CASCADE"
      string author "user | analyzer | system"
      uuid user_id FK "SET NULL"
      string author_label "имя или «код: Иван»"
      string role "роль автора в проекте на момент сообщения; пусто — неизвестна"
      text text
      jsonb meta "у analyzer: verdict, changes, reason; у цитаты: quote, previous_thread_id"
      datetime created_at
      bool studio_visible "видит ли студия; false — разговор заказчика с ассистентом (0036)"
    }
  ```

  - **Видимость студии** (решение D-344, миграция `0036`, `docs/assistant-conversation.md`):
    `thread_message.studio_visible`, не `NULL`, по умолчанию `true` — у всех сообщений до
    миграции тоже. В общем треде заказчика при включённом ассистенте сообщения заказчика и
    ответы ассистента пишутся с `false` (`assistant_chat.mark_pending`, ответ ассистента); `true`
    становятся заявка и «Да» после подтверждения (`assistant_chat.confirm`), сообщения, ушедшие
    студии без модели (лимит, выключен, сбой вызова), а вопрос, отправленный кнопкой
    «Отправить», пишется сразу видимым (`assistant_chat.forward`, `meta.forwarded_from`). Фильтр —
    в API (`viewer_thread_view.Caller.shown`): студия скрытых не получает, тред без видимых ей
    сообщений для неё не существует; правка ИИ после «Принять» (`answer_check.gather_note`) видит
    только видимые студии сообщения. Индекса нет: фильтр идёт по сообщениям одного треда.
    Откат миграции удаляет колонку — скрытый разговор становится видимым студии.

  - **Один открытый тред на вопрос** (`open` или `checking`; частичный уникальный индекс
    `uq_question_thread_live`). Новый вопрос — открытый тред: `questions.ingest` и `record_code`
    после разбора зовут `threads.follow`. Ответы версии идут в тред вопроса: ответ формой
    (`value`, `choice`, `groups`, `accept`) — тред `resolved`, ответ формой снят — снова `open`;
    текстовый ответ — сообщение его автора, комментарий `returned` — сообщение студии,
    `resolved: true` — тред `resolved`. Роль автора — его роль в проекте сейчас
    (`access.project_role`), у кода заказчика — `client_code`, у оператора из CLI — пусто.
  - **Принятие и проверка.** Студия принимает сообщение (`accept`: `open` → `checking`,
    `accepted_message_id`). Итог проверки (шаг 2 плана, ИИ): ответ закрывает вопрос — `resolve`
    (`result_version_id`); проверка не удалась — `reopen` (снова `open`, системное сообщение с
    причиной); не закрывает — `follow_up`: тред `superseded`, его вопрос — ревизия `superseded` и
    уходит из `intake.yaml`, новый вопрос (следующий `q<n>`, `source = analyzer`, ответ текстом,
    на месте старого) с тредом `previous_thread_id`, первое сообщение — цитата принятого ответа.
    Студия закрывает открытый тред вручную (`close`). Вопрос с ревизией `superseded`, снова
    попавший в `intake.yaml`, — `restored`, как снятый. Принять можно только сообщение вопроса с
    ответом текстом: число, выбор и группы — формой.
  - **Проверка ИИ** (шаг 2, `service/answer_check.py`; правила модели — `analyzer_prompt.md`,
    «Проверка ответа»). После принятия API зовёт `AnswerChecks.check_thread(project_id,
    thread_id)`: проект встаёт в очередь, его треды `checking` проверяются по одному, от
    старого. Последняя версия — во временной папке (`project_store.workdir`), модель
    (`check_answer`, бэкенды анализатора без источников) получает вопрос, сообщения с ролями,
    принятое, цитаты цепочки (`threads.chain`), файлы этапа и ошибки; транзакция на время ответа
    закрыта. `satisfied`: файлы модели и ответ `{ text: <принятое>, resolved: true }` (в `log` —
    `by: ИИ`) пишутся в папку, ядро проверяет (`validate_project`); новых ошибок нет — версия
    модели от `analyzer`, `threads.resolve` с `result_version_id`, пересборка (`project_store.build`);
    новые ошибки — один повтор в том же разговоре, потом `reopen` с ошибками. `unsatisfied` —
    `follow_up` (адресат, вес и этап — из `followup`, по умолчанию прежние) и пересборка: новый
    вопрос — в отчёте. В тред — сообщение `analyzer` с `reason` и `changes` (`meta`: `verdict`,
    `changes`). Модель недоступна или ответила не по схеме — `reopen` с причиной. Пока модель
    думала, версия модели сменилась — проверка заново по новой модели, не больше двух раз, потом
    `reopen`; тред закрыли вручную — итог отбрасывается. Каждый вызов модели — строка `usage`
    (`round` — текущий раунд проекта).
  - **Одна проверка на проект — на всех серверах.** Проверка держит сессионную advisory-блокировку
    проекта (`pg_try_advisory_lock(20261128, hashtext(<project_id>))` — двухчисловая форма, её
    ключи не пересекаются с одночисловой (bigint) блокировкой сборки `project_store.lock`) на своём
    соединении всё время проверки, пока транзакции закрыты. Работа берётся из базы: под
    блокировкой — самый старый тред `checking` проекта, пока такие есть; после снятия — ещё один
    взгляд, и если тред появился между последним обходом и снятием, блокировка берётся снова.
    Сервер, не получивший блокировку, сразу выходит: тред увидит держатель. Упавший сервер
    теряет соединение, а с ним и блокировку; треды `checking` подбирает `recover` при старте и
    обход каждые 60 с (`SWEEP_SECONDS`). Миграции нет.
  - Ответ ИИ ложится в `answer_revision` обычным путём (`ingest`); принятое сообщение в тред не
    дублируется, тред `checking` разбор версии не закрывает — его закрывает проверка.
  - **YAML на границе не меняется:** треды в `intake.yaml` и `answers.yaml` не пишутся, сборка,
    `push` и `pull` их не знают.
  - **Миграция `0022`** создаёт таблицы и заполняет треды из ответов (`threads.backfill`): текстовый
    ответ — тред с сообщением автора, `returned` — второе сообщение студии, `resolved` — тред
    `resolved` (проверку ИИ задним числом не делаем); ответ формой — `resolved` без сообщений;
    вопрос без ответа — `open`. Проверено на копии локальной базы (3 проекта, 66 вопросов):
    66 тредов — 42 `open`, 24 `resolved`, одно сообщение; тексты `intake.yaml` и `answers.yaml`
    из таблиц до и после миграции совпадают байт в байт. Откат удаляет треды; ответы остаются в
    `answer_revision`. С 2026-11-28 (миграция `0024`) заполнение заморожено в самой миграции:
    те же правила SQL-запросами по таблицам, какими их создаёт `0022`, — модели с новыми
    колонками базу до `0022` больше не ломают.
- **Заметки на листах** (решение D-218, миграция `0024`; план — `docs/notes-mode.md`). Пин
  на элементе чертежа и тред: строка `question_thread` с `kind = note` без вопроса. Новые колонки:

  | Колонка | Тип | Что |
  | --- | --- | --- |
  | `kind` | string, по умолчанию `question` | `question` \| `note`; у всех тредов до `0024` — `question` |
  | `number` | int | номер заметки в проекте (№1, №2…, подпись пина); уникален в проекте (частичный индекс `uq_question_thread_note_number`), номера не переиспользуются |
  | `audience` | string | у заметки — сторона автора по его роли: `studio` \| `client` \| `installer`; у треда вопроса пусто (адресат — у вопроса) |
  | `anchor_key` | string | `point:<id>` или `wall:<комната>.<стена>` (`elevation:<комната>.<стена>` развёртки пишется как `wall:…`) |
  | `anchor_sheet` | string | `stage` страницы, где поставили пин |
  | `anchor_at` | jsonb | место нажатия, мм модели: `{plan: [x, y]}` или `{wall: "<комната>.<стена>", x, y}` |
  | `model_version_id` | FK `model_version`, SET NULL | версия модели, на которой оставили заметку |

  - Проверки базы: `question_thread_note_anchor` — `kind = note` ⇔ вопроса нет, а якорь, номер и
    сторона заполнены (тред вопроса без вопроса больше не заводится); `question_thread_applied_note`
    — состояние `applied` бывает только у заметки.
  - Состояния: `open → checking` (студия приняла сообщение) `→ applied` (ИИ сделал правку, ядро
    проверило, новая версия модели от `analyzer` в `result_version_id`, **без сборки**) `→
    resolved` (сборка, которая получилась); `checking → open` — ИИ спросил автора (сообщение
    `analyzer`, `meta`: `verdict: unsatisfied`, `reason`) или проверка не удалась (системное
    сообщение); `open → closed` — студия. Цепочки `superseded` у заметок нет.
  - Правка ИИ — та же очередь `AnswerChecks` (одна проверка на проект), ветка заметки
    (`_check_note`); правила модели — `analyzer_prompt.md`, «Правка по заметке». Модель правит
    только `electrical.yaml`, видит ещё `room.yaml`.
  - **Перерисовка.** `project_store.build` после каждой сборки со статусом `built` переводит в
    `resolved` заметки `applied`, у которых версия правки не новее собранной
    (`notes.resolve_applied`): кнопка «Перерисовать чертёж» (`POST …/notes/redraw`), смена
    варианта, ответ формой, `project build`. Перерисовка, которая не получилась, оставляет их
    `applied` с системным сообщением «Чертёж не перерисован: …» (`notes.redraw_failed`).
  - `intake.yaml`, `answers.yaml`, `push` и `pull` заметок не знают. Откат `0024` удаляет заметки
    с их сообщениями.
- **Общие треды** (решение D-267, миграция `0027`). Сообщение студии без вопроса и без места
  на чертеже: строка `question_thread` с `kind = general`, `question_id`, якорь и номер пусты,
  `audience` — сторона автора по роли, как у заметки. Пишут все с правом `note` (студия, заказчик
  по приглашению и по коду, монтажник). Новые колонки:

  | Колонка | Тип | Что |
  | --- | --- | --- |
  | `author_user_id` | FK `app_user`, SET NULL | кто открыл тред — пользователь |
  | `author_code_id` | FK `access_code`, SET NULL | кто открыл тред — код доступа (сессия по коду без пользователя) |

  - **Один живой общий тред на человека в проекте** (`open` или `checking`): частичные уникальные
    индексы `uq_question_thread_general_user` и `uq_question_thread_general_code`. Новое
    сообщение человека идёт в его открытый тред (`notes.write_general`, строка проекта под
    блокировкой); в `checking` — отказ «на проверке»; после `closed`, `resolved` или `applied` —
    новый тред.
  - Проверки базы: `question_thread_general` — у общего треда нет вопроса, якоря и номера, сторона
    есть; `question_thread_applied_note` теперь — `applied` бывает у заметки и у общего треда.
  - Состояния, «Принять», правка ИИ, `applied` и перерисовка — как у заметки (`notes.is_free`):
    та же очередь и ветка `_check_note`, без якоря — в задании строка «якорь: нет — общее
    сообщение студии…», правило — `analyzer_prompt.md`, «Правка по заметке», «Общее сообщение
    студии». Откат `0027` удаляет общие треды с сообщениями.
- **Дальше:** API тредов и просмотр — шаги 3–4 `docs/question-threads.md`; API истории —
  `questions.history`.

### Редакции (решение D-219, миграция `0025`)

Новая версия модели появляется на каждое действие: ответ, смену варианта, push, правку ИИ — у
проекта их десятки. В списке версий просмотра — не они, а **редакции**: короткий список
именованных точек, которые студия фиксирует явно (v1 — после генерации, v2 — после правок
заказчика…). Версии между редакциями в списке не видны.

| Колонка | Тип | Что |
| --- | --- | --- |
| `number` | int, UK с `project_id` | 1, 2… — v1, v2; следующий — max + 1, номера не переиспользуются |
| `label` | text, по умолчанию `""` | подпись, до 120 символов, необязательная |
| `model_version_id` | FK `model_version`, CASCADE, UK | версия модели редакции: одна версия — не больше одной редакции |
| `author` | string | `system` (v1 сама, бэкфилл) \| `user` (просмотр) \| `operator` (CLI) |
| `user_id`, `author_label` | FK `app_user` SET NULL, string | кто: пользователь или подпись |

- **v1** — первая версия модели проекта, сама (`repositories.add_model_version` →
  `revisions.fix_first`): первый `push`, импорт, первая версия от анализатора. Подпись — на
  языке проекта (`room.yaml`, `language`): «После генерации», `uk` — «Після генерації». Язык
  подписи — язык чертежа, а не интерфейса: подпись — текст, как и те, что пишет студия.
- **Следующие** фиксирует студия (право `review`): `POST …/revisions` в просмотре или
  `floorplan-engine project revision <slug> --label "…"`. Фиксируется последняя версия модели
  (`project_store.fix_revision`); у неё нет сборки с листами (текстовый ответ без пересборки) —
  она сначала собирается.
- **Сборка редакции** — самая новая сборка её версии со статусом `built` (`revisions.build_of`).
  `prune_builds` её не удаляет и не считает в `KEEP_BUILDS` (`kept_builds`), так что редакция
  открывается со сметой по ценам той сборки. Текущая сборка (`latest_build`) теперь — самая новая
  сборка **самой новой версии**, у которой сборка есть: пересобранная старая редакция её место
  не занимает.
- **Пересборка редакции** (`POST …/revisions/{n}/build`): у бэкфилла v1 сборки старых проектов
  давно удалены, а после смены `FORMAT_VERSION` старый `.epd` не открывается (409). Студия
  пересобирает версию редакции текущим кодом и **текущим прайсом**, новая версия модели не
  появляется. Сборка старой версии только пишет файлы: вопросы кода (`record_code`) и заметки
  (`resolve_applied`) следуют за последней версией.
- **Миграция `0025`**: у каждого проекта самая ранняя версия модели — v1 от `system` с подписью
  по языку её `room.yaml` и временем этой версии; проект без модели — без редакций. Откат
  удаляет таблицу.

### Монтаж по задачам (решение D-094, миграции `0013`, `0014`)

Состояние работ — только здесь, в папке проекта и в YAML его нет; черновик задач — ключ
`work_plan` в `.epd` последней сборки (его считает ядро, `pipeline/work_plan.py`). Правила —
`docs/work-tasks.md`, API — `docs/service-api.md`, раздел «Монтаж по задачам».

```mermaid
erDiagram
  PROJECT ||--o{ WORK_PLAN : "планы работ"
  WORK_PLAN ||--o{ WORK_TASK : tasks
  WORK_TASK ||--o{ WORK_LINE : lines
  WORK_TASK ||--o{ WORK_PHOTO : photos
  WORK_TASK ||--o{ WORK_COMMENT : comments
  WORK_TASK ||--o{ WORK_PAYMENT : payments
  WORK_PLAN {
    uuid id PK
    uuid project_id FK "CASCADE; незакрытый план — один (частичный уникальный индекс)"
    uuid model_version_id FK "версия, из которой сделан и по которой утверждён; SET NULL"
    uuid build_id FK "сборка черновика; SET NULL — сборки чистятся"
    string state "draft | proposed | approved | closed"
    string currency
    uuid created_by FK
    uuid approved_by FK "у кода доступа пусто"
    string approved_label "кто утвердил: имя или «код: …»"
    string approved_on_behalf "студия за заказчика: phone | telegram | other; пусто — сам (0014)"
    text approved_note "как подтвердил заказчик (0014)"
    timestamp approved_at
    timestamp closed_at
    string draft_digest "sha256 черновика, из которого сделан (0034)"
    string plan_digest "sha256 плана, каким сделан (0034)"
  }
  WORK_TASK {
    uuid id PK
    uuid plan_id FK
    string key "electrical.cable; у своей задачи пусто"
    string domain "electrical | plumbing | other"
    int position "порядок в списке, с 0"
    string title
    text description
    string status "proposed | todo | in_progress | review | returned | accepted"
    bool extra "доп. работа после утверждения"
    string photo "required | optional | none"
    jsonb result "критерий приёмки, строки"
    jsonb checked "номера отмеченных пунктов result (0014)"
    jsonb after "ключи или id задач"
    uuid assignee_id FK
    bool materials_included
  }
  WORK_LINE {
    uuid id PK
    uuid task_id FK
    int position
    string key "ключ сметы с параметром; у своей строки — любой или пусто"
    string kind "work | material"
    text title
    string unit
    float plan_qty
    float fact_qty "пусто — как в плане"
    numeric price "numeric(12, 2), до копейки (0023); пусто — нет цены"
  }
  WORK_PHOTO {
    uuid id PK
    uuid task_id FK
    text object_key "projects/<проект>/work/<задача>/<фото>.<ext>"
    text file_name
    string content_type
    int size
    text caption
    string target "объект чертежа тип:id, позже"
    uuid user_id FK
    string author_label
  }
  WORK_COMMENT {
    uuid id PK
    uuid task_id FK
    uuid user_id FK
    string author_label "у кода доступа — «код: подпись»"
    string kind "comment | return | status"
    string status "новый статус у return и status"
    string on_behalf "студия за заказчика: phone | telegram | other (0014)"
    text on_behalf_note "как подтвердил заказчик (0014)"
    text text
  }
  WORK_PAYMENT {
    uuid id PK
    uuid task_id FK
    numeric amount "numeric(12, 2)"
    date paid_on
    text note
    uuid recorded_by FK
  }
```

**Деньги — до копейки** (решение D-220, миграция `0023`): цена строки `work_line.price` и
оплата `work_payment.amount` — `numeric(12, 2)` (в коде — `float`, `asdecimal=False`, как у
`amount` с самого начала: точно хранит база, а API отдаёт числа); при записи цена и оплата
округляются до копейки, половина — вверх (`db/work.money_field`, `model/money.py`: 0,005 → 0,01;
оплата меньше копейки — не оплата), больше 9 999 999 999,99 — `422`. Разобранная копия прайса
(`price_list.items`) пишется с ценами до копейки (`price_list.cents_items`); текст `prices.yaml`
остаётся как записан, смета округляет то, что читает (`PriceList`). Миграция `0023` переводит
колонку (`round(price::numeric, 2)`) и округляет цены в `items` и `board_kit` на месте; откат —
обратно в `double precision`, округлённые цены JSON остаются. `usage.cost_usd` — расход LLM в
долларах, не деньги смет: `numeric(12, 6)` (миграция `0030`; вызов Haiku стоит сотые доли цента).

Суммы не хранятся: сумма строки — `(fact_qty ?? plan_qty) × price` до копейки, задачи — сумма
округлённых строк, работы и материалы отдельно (`db/work.py`, `totals`); поэтому перенос строк и объединение задач
(`db/work_tasks.py`) суммы не пересчитывают. Миграция `0014` (решения D-108): галочки
приёмки `work_task.checked` (у старых задач — `[]`) и канал подтверждения заказчика, когда студия
действует за него: `work_plan.approved_on_behalf`/`approved_note`,
`work_comment.on_behalf`/`on_behalf_note`. Удаление проекта (`project_store.delete_project`)
снимает его строки каскадом и все файлы под `projects/<id>/`, фото задач тоже.

Миграция `0034` (решение D-310, `docs/work-tasks.md`, «Черновик после пересборки»):
`work_plan.draft_digest` и `plan_digest` — sha256 черновика, из которого сделан план, и самого
плана в момент создания. Сборка последней версии (`project_store.build`) пересоздаёт план в
`draft`, у которого отпечаток не менялся (`work.refresh_draft`), остальные неутверждённые
помечает `outdated` в `GET /work`. У старых планов — `NULL`: никогда не пересоздаются.

### Закупка материалов (решение D-308, миграция `0033`)

План и правила — `docs/purchasing.md`. Потребность не хранится: это строки `kind: material`
электрических задач текущего плана (`fact_qty ?? plan_qty`), сведённые по ключу строки (без
ключа — по `~название|ед.`). Хранится только то, что меняли люди.

```mermaid
erDiagram
  STUDIO ||--o{ STUDIO_PRODUCT : catalog
  PROJECT ||--o{ PURCHASE_ITEM : purchase
  STUDIO_PRODUCT {
    uuid id PK
    uuid studio_id FK
    string key "ключ материала с параметром: cable.3x2.5; уникален в студии"
    text title
    string brand
    string article
    text url "http(s)"
    string shop
    int pack_qty "в упаковке; null — поштучно"
    string pack_label
    float reserve "доля; null — группа ядра"
  }
  PURCHASE_ITEM {
    uuid id PK
    uuid project_id FK
    string key "ключ строки задач; у доп. материала null; уникален в проекте"
    bool extra
    int position "порядок доп. материалов"
    text title
    string unit
    float extra_qty "количество доп. материала"
    jsonb product "свои поля товара проекта; {} — из каталога"
    float reserve "null — из каталога"
    string buyer "studio | client; null — по materials_included задач"
    string status "needed | ordered | bought | on_site"
    float bought_qty
    numeric bought_price "numeric(12, 2)"
    text note
    uuid updated_by FK
  }
```

Товар собирается поле за полем: каталог главной студии → каталог студии проекта → `product`
проекта; запас — проект → студия → главная → группа `electrical/purchase.yaml`. Статус
`needed`/`ordered` при `bought_qty ≥ к покупке` показывается как `bought`. Материал, который
ушёл из потребности после правки плана, остаётся в списке с `need: 0`, если по нему что-то
куплено или отмечено. Правки — в журнал: `purchase_edit`, `purchase_extra`,
`purchase_extra_delete`, `purchase_to_catalog`. Удаление студии или проекта снимает их строки
каскадом.

### Отзывы о сервисе (решение D-107, миграция `0015`)

«Оставить отзыв» в просмотре: человек пишет о самом сервисе — ошибка, идея, другое; читает
владелец платформы в админке. Это не отзыв о задаче монтажа. Правила — `service/db/feedback.py`,
API — `docs/service-api.md`, раздел «Отзывы о сервисе».

```mermaid
erDiagram
  APP_USER ||--o{ FEEDBACK : "автор"
  ACCESS_CODE ||--o{ FEEDBACK : "автор без учётки"
  PROJECT ||--o{ FEEDBACK : "о каком проекте"
  FEEDBACK {
    uuid id PK
    timestamp created_at
    uuid user_id FK "SET NULL; у кода доступа пусто"
    uuid access_code_id FK "SET NULL; вход по коду"
    string author_label "имя или «код: подпись» — остаётся, когда строки автора нет"
    uuid project_id FK "SET NULL; пусто — без проекта"
    string kind "bug | idea | other"
    text text "1…4000 знаков, без пробелов по краям"
    jsonb context "лист, путь страницы, версия, окно, браузер — обрезано"
    string status "new | seen | done"
    text admin_note "заметка владельца платформы"
    jsonb photos "[{id, key, content_type, size, file_name}], до 3"
  }
```

Фото — в хранилище под `feedback/<отзыв>/<фото>.<ext>` (`objects.feedback_photo_key`), не под
проектом: удаление проекта отзыв и фото не трогает, у отзыва остаётся `project_id = NULL`.
Частота — не больше 10 отзывов в час от одного пользователя или кода (`RATE_LIMIT`, по строкам
таблицы, поэтому общая для всех процессов). Отметки и заметки админки — в журнал
(`feedback_update`, автор — админ).

### Тариф и очередь «Моего ремонта» (решение D-244, миграция `0028`)

Проект, загруженный без входа (миграция `0029`, `db/guest_upload.py`): пространство `personal` без
участников, `project.contact_email` и `contact_lang` — куда и на каком языке писать; адрес не
подтверждён и доступа не даёт, вход — код `client_code` на 365 дней.

Бесплатная версия и запуск «Моего ремонта» — `docs/free-plan.md` и
`docs/my-renovation-launch.md`. В базе:

| Колонка | Значения | Что значит |
| --- | --- | --- |
| `studio.plan` | `free` (по умолчанию) \| `pro` | тариф пространства — у фирмы и у «Моего ремонта» одинаково; все прежние студии — `free`, `pro` ставит админ руками (`PUT /api/admin/studios/{id}/plan`, журнал `admin_studio_plan`: было → стало). Правила — `service/db/plans.py` |
| `project.intake_status` | `NULL` \| `queued` \| `in_progress` \| `ready` \| `needs_input` | очередь оператора для проекта, загруженного в «Моём ремонте» (`service/db/intake_queue.py`). `NULL` — проект не в очереди: все студийные и все прежние проекты, ведут себя как раньше |
| `project.intake_reason` | текст \| `NULL` | чего не хватает (`needs_input`) — уходит человеку в письме |
| `project.intake_since` | время | когда проект вошёл в текущий статус: «сколько ждёт» в очереди админки |
| `app_user.lang` | `ru` \| `uk` \| `en` \| `NULL` | язык писем и сообщений бота о проекте; берётся при загрузке (поле формы `lang`, иначе `Accept-Language`); `NULL` — русский |

**Почему `NULL`, а не отдельное значение для «не в очереди».** Статус есть только у проектов,
которые прошли загрузку; у остальных его нет вовсе. `NULL` не требует заполнять миграцией
старые строки, его нельзя спутать с шагом очереди, и проверка «ждёт ли проект» —
`intake_status IN (queued, in_progress, needs_input)` — не задевает студии. Допустимые значения
закреплены `CHECK` (`project_intake_status`, `studio_plan`); очередь читается по частичному
индексу `ix_project_intake_queue`.

Переходы (каждый — строка журнала с `from`, `to` и `reason`):

```
POST /api/projects ──► queued ──project pull──► in_progress ──project publish──► ready
                         ▲                         │
                         │                         └──publish --needs-input──► needs_input
                         └──── POST …/sources (догрузка файлов) ◄──────────────────┘
```

| Действие журнала | Кто | Когда |
| --- | --- | --- |
| `upload_consent` | человек | загрузка: версия текста согласия (`consent_version`) и время |
| `project_create` (`{upload: true}`) | человек | загрузка |
| `intake_pull` | оператор (CLI) | `project pull` проекта в `queued` |
| `intake_publish` | оператор (CLI) | `project publish [--needs-input]` |
| `admin_intake` | админ | `PUT /api/admin/projects/{id}/intake` |
| `intake_files` | человек | догрузка файлов в `needs_input` → `queued` |

- `ready` — только если у последней версии модели есть сборка `built`; иначе отказ с причиной
  (`нет модели`, `не собрана успешно`). `needs_input` — только с причиной.
- `project push` статус не меняет: проект показывает только явный `publish` (CLI или админка).
- Пока статус не `ready`, человек видит карточку проекта (название, статус, свои исходники), а
  листы, модель, треды, `out/` — `409 intake_pending` (`Auth.check`). Суперпользователь и
  поддержка видят всё — чтобы проверить разбор.
- Один проект на «Мой ремонт» — как раньше (`client_projects`): вторая загрузка — `409`.
- Колонки `intake_*` и `app_user.lang` в модели SQLAlchemy — `deferred`: миграция `0022`
  читает проекты и пользователей через модель на схеме, где этих колонок ещё нет. `studio.plan`
  — только серверное значение по умолчанию, без `RETURNING` на вставке (по той же причине).

**Часть 2 (2026-12-05, без миграции).** Права и регистрация — код, схема та же:

- **Регистрация — только «Мой ремонт»** (`SHTROBA_SIGNUP=personal`, по умолчанию; `any` —
  выбор, как раньше): человек без типа и без пространства при первом входе сразу получает
  `account_type = client` и `studio.kind = personal` с `plan = free` (`Auth.signs_up_personal`).
  Фирму (`POST /api/auth/firm`) не зарегистрировать — `403`. Суперпользователь и
  `SHTROBA_OWNER` не трогаются. Приглашение, принятое после такого входа, убирает ещё пустой «Мой
  ремонт» (`access.drop_empty_personal`) и даёт тип по роли — всё или ничего (точка сохранения).
- **Права по пространству** (`access.withheld`, `access.allowed`): в проекте «Моего ремонта»
  право `review` (принять ответ, закрыть тред, перерисовать, зафиксировать редакцию) — только
  суперпользователя-оператора (решение 7); на `free` право `invite` — только суперпользователя,
  приглашения студии — `403 plan_required` (`plans.check_invite`, решение 8). Проверка запроса
  (`Auth.check`) и `can` карточки читают одно и то же правило.
- **Удаление** (`service/erasure.py`). Исходники проекта (админка): файлы
  `projects/<id>/sources/` и строки `source` (`facts_page` — каскадом), журнал
  `admin_sources_delete` (`{files}`); версии модели и сборки остаются. Своя учётка
  (`DELETE /api/auth/me`, подтверждение — своя почта или телефон): `app_user` — каскадом
  `user_session`, `oauth_account`, `membership`, `project_member`; «Мой ремонт» с проектами —
  `project_store.delete_project` (строки каскадом, файлы `projects/<id>/`); коды `email_code`
  по почте и `login_ticket` по телефону или id Telegram (ключа к пользователю у них нет).
  Остаются без связи (`ON DELETE SET NULL`): `audit_event.user_id` и `project_id`, авторы
  сообщений, ответов, версий в чужих проектах и отзывы; подпись автора рядом (`author_label`) —
  «аккаунт удалён». В журнал — `account_delete` (`{user_id, space, projects, files}`, без почты и
  телефона). Владелец фирмы с сотрудниками или проектами — `409`. Что ни один внешний ключ на
  `app_user`, `studio`, `project`, `source` не мешает удалению (только `CASCADE` или `SET
  NULL`), проверяет тест `tests/service/test_erasure.py` по самой базе после миграций.

### Доступ (решения пользователя 2026-10-28, схема — черновик)

| Кто | Как задан | Видит | Может |
| --- | --- | --- | --- |
| Суперпользователь (владелец платформы) | `app_user.is_superuser` | все проекты | всё; выдаёт студии |
| Владелец, проектировщик студии | `membership` (`owner`, `designer`) | все проекты своей студии | загрузка, вопросы, вариант, приглашения, доступ поддержке |
| Монтажник студии | `membership` (`installer`) | все проекты своей студии | смотреть, скачать, выбрать вариант; прайс студии не видит |
| Монтажник со стороны | `project_member` (`installer`) | только проекты, куда позвали, до срока доступа | смотреть, скачать, выбрать вариант |
| Клиент (хозяин квартиры) | `account_type = client` + `project_member` (`client`) | **один** свой проект целиком, до срока доступа: чертежи, смета с ценами, вопросы | смотреть, скачать, отвечать на вопросы |
| Разработчик (человек или агент) | обычный пользователь своей тестовой студии | свои тестовые проекты; чужой — только по `support_grant` | чинить баги на тестовых проектах |

- **Два типа учётной записи** (`app_user.account_type`):
  - `client` — хозяин квартиры, где ремонт. Один проект; попадает в него по приглашению
    студии или монтажника. Видит всё: чертежи, смету с ценами, вопросы (упор на
    прозрачность).
  - `pro` — студия или монтажник. Регистрируется сам; при регистрации создаётся его
    `studio` с ним как `owner`. Проектов сколько угодно; позже может позвать в студию
    сотрудников (`membership`).
  Тип выбирается при регистрации и задаёт стартовый экран: клиенту — его проект, `pro` —
  список проектов студии.
- **Разработчик не видит приватные проекты студий.** Особой роли у него нет: это обычный
  пользователь со своей студией и тестовыми проектами (лучше — на отдельной базе стенда).
  Чужой проект открывается только по `support_grant`: его выдаёт владелец студии на
  конкретный проект, с причиной и сроком (по умолчанию 72 часа); каждое открытие — в журнал
  (`support_access`). Видит всё только суперпользователь.
- **Независимый монтажник или бригада — своя `studio`.** Граница доступа — студия.
- **Пространство и фирма** (решение D-042): первый вход — выбор «Мой ремонт» (личное
  пространство, `studio.kind = personal`) или «Фирма». Фирма регистрируется отдельным шагом
  (`access.register_firm`, `POST /api/auth/firm`): название, вид (`studio.business`:
  `design` — дизайн и проект, `electric` — электромонтаж, `construction` — ремонт и
  строительство, `master` — частный мастер), город и телефон по желанию. Тип пространства —
  `studio.kind`; `app_user.account_type` — подсказка стартового экрана.
- **Связи по ключу** (решение D-058): всё, что принадлежит студии, ведёт к одному
  `studio.id` — напрямую (`studio_id`) или через проект (`project_id → project.studio_id`);
  человек связан со студией строкой `membership`. **Пространство — одно на человека**:
  `membership.user_id` уникален (миграция `0007`) — своя фирма, «Мой ремонт» или чужая фирма
  сотрудником; приглашение в другую фирму не принимается. Несколько фирм и переключатель —
  позже.
  Вид фирмы пока ни на что не влияет — заведён, чтобы потом развести права, листы и тарифы.
- **Клиент — один проект**: частичный уникальный индекс Postgres
  `project_member (user_id) WHERE role = 'client'`.
- **Сроки доступа** (решение D-223, миграция `0021`): доступ к проекту (`project_member`:
  клиент или монтажник со стороны) — на 7, 30 или 90 дней (`access.ACCESS_DAYS`) или без срока.
  `project_member.expires_at` — когда доступ кончается, `NULL` — без срока (так у всех строк до
  миграции). Приглашение в проект несёт срок `invite.access_days` (`NULL` — без срока): при
  принятии `expires_at` = время принятия + дни; сама ссылка живёт по-прежнему 7 дней
  (`INVITE_DAYS`). Истёкший участник теряет проект везде: `project_role`, `visible_projects`
  (и `visible_slugs`) и список для назначения задач (`work.assignees`) берут только
  `access.member_alive()`. Строка остаётся, пока студия не уберёт человека или не продлит срок,
  и **клиент с истёкшим сроком всё ещё занимает свой один проект** (`client_projects` его
  считает): чтобы позвать его в другой проект, студия сначала убирает его из старого.
  Сотрудники студии (`membership`) — без срока. Коды доступа студия выдаёт тоже на 7, 30 или
  90 дней; админка и командная строка — на 1–365.
- **Команда и доступ** (решение D-223, `db/studio_access.py`, API —
  `docs/service-api.md`, «Команда и доступ»): владелец и дизайнер фирмы (`studio.kind = studio`,
  роль в `membership`) выдают доступ сами, в просмотре. Те же таблицы и правила, что у админки
  (`membership`, `project_member`, `invite`, `access_code`, `audit_event`): одно пространство на
  человека, клиент — один проект, у студии остаётся владелец. Сверху: в студию зовут только
  дизайнера или монтажника, роль владельца здесь не выдаётся, дизайнер не меняет и не убирает
  владельца. Автор события в журнале — сотрудник студии, имена событий — как у админки
  (`invite`, `admin_member_role`, `admin_member_remove`, `admin_invite_revoke`, `code_issue`,
  `code_revoke`), смена срока — `member_term` (`{user, access_days}`). Админка видит сроки:
  `expires` у участников проекта и проектов человека, `access_days` у приглашений.
- **Проверка доступа — одно правило в двух видах**: `project_role(user, project) → роль |
  None` для запроса к проекту и `visible_projects(user)` — тот же список одним запросом по
  ключам для списка проектов: суперпользователь → всё; `membership` по `project.studio_id`;
  `project_member` без истёкшего срока; действующий `support_grant`. Что они совпадают для каждой роли и что
  студии не пересекаются — тест `test_studios_do_not_cross`.
- **Изоляция студий проверяется тестом, а не RLS Postgres** (решение D-241,
  `tests/service/test_isolation.py`). Тест берёт все маршруты `/api` из приложения:
  - каждый маршрут лежит под `/api/projects/{key}/…` или явно внесён в `OUTSIDE_A_PROJECT`
    со своей проверкой вызывающего;
  - владелец и код заказчика фирмы A на каждом маршруте проекта фирмы B получают 404;
  - id тредов, задач, строк, фото и оплат фирмы B, подставленные в путь или тело запроса к
    своему проекту, отклоняются, а данные B не меняются.

  Отсюда правило для нового кода: обработчик ищет объект только внутри проекта из пути
  (`task_of`, `photo_of`, `thread_of` и подобные). К RLS вернёмся, если появятся несколько
  независимых платящих студий, доступ к базе в обход API (BI, ручные запросы), правила доступа
  перестанут помещаться в `db/access/` или изоляцию данных надо будет подтвердить формально.

### Вход (решения пользователя 2026-10-28)

- **Без паролей: Telegram по номеру телефона, Google или код на почту.** Apple не делаем
  ($99 в год), другие провайдеры — строкой в `oauth_account`. Новая учётка провайдера с подтверждённым email,
  который уже есть, — тот же пользователь; неподтверждённый email не привязывается.
- **Код на почту** (решение D-043): email → 6 цифр в письме → вход. Код подтверждает
  почту, поэтому вход по коду — учётка провайдера `email` с подтверждённым адресом: тот же
  email из Google — тот же пользователь. Код живёт 10 минут, действует последний; 5 неверных
  вводов — код сгорает; новый — не чаще раза в минуту и не больше 5 в час на адрес. В базе
  (`email_code`) — только sha256 «email:код». Письма — SMTP (`SMTP_HOST`…, любой сервис:
  Resend, Postmark, SES); без SMTP на http (локально) код пишется в терминал сервера, на
  https вход по коду выключен. Ограничения по IP — пока нет (до выхода к пользователям).
- **Телефон через Telegram** (решение D-046, основной вход для клиентов; SMS и Viber —
  позже, при клиентах без Telegram): страница просит билет (`login_ticket`, sha256 токена,
  10 минут, одноразовый) и открывает `t.me/<бот>?start=<токен>`; человек жмёт Start и кнопку
  «Поделиться номером» — бот получает его контакт (номер подтверждён самим Telegram, чужой
  контакт отклоняется), ставит номер в билет; страница опрашивает билет и входит. Учётка —
  провайдер `telegram` с `app_user.phone` («+380…»): тот же номер — тот же пользователь.
  `SHTROBA_SUPERUSERS` и `SHTROBA_OWNER` принимают телефоны наравне с почтой. Бот —
  `TELEGRAM_BOT_TOKEN` (`api/telegram.py`): на https — вебхук с секретом в заголовке, ставится
  при старте; локально на http сервер сам опрашивает Bot API в фоне. Правила на базе —
  `db/telegram_login.py`, миграция `0005`.
- **Два типа учётки** (`account_type`, выбор при первом входе, не меняется): `client` —
  хозяин квартиры, личное пространство (`studio.kind = personal`) на один проект, может
  загрузить свой план сам и позвать монтажника; `pro` — студия или монтажник, своя студия,
  проектов сколько угодно. Приглашённый без типа получает его по роли приглашения. На запуске
  «Моего ремонта» (`SHTROBA_SIGNUP=personal`, решение D-244) выбора нет: первый вход — сразу
  `client` (раздел «Тариф и очередь «Моего ремонта»», часть 2).
- **Сессия** — `user_session`: случайный токен в cookie `shtroba_session` (HttpOnly,
  SameSite=Lax, Secure на https, 30 дней), в базе только sha256. Выход — удаление сессии.
- **Приглашение** (`invite`) — одноразовая ссылка на 7 дней `…/?invite=<токен>`; ключ —
  сама ссылка, email не сверяется (студия видит, кто принял). Хозяин квартиры зовёт в свой
  проект только монтажника.
- **Код доступа к проекту** (`access_code`, решение D-053): студия выдаёт код
  `floorplan-engine access code projects/<имя> [--label "Иван"] [--days 30] [--role client_code]`
  (или в админке) и передаёт его человеку как есть — в переписке или на словах. На экране входа
  внизу — поле «Код от студии»: ввёл — открылся этот один проект. Код бывает двух видов
  (`access_code.role`, решение D-081, миграция 0012): **просмотр** (`viewer`, по умолчанию
  и у всех старых кодов) — только чтение: ни ответов, ни выбора варианта;
  **заказчик** (`client_code`) — заказчик без учётки настраивает проект: отвечает на вопросы и
  выбирает вариант в мастере, но не приглашает; в журнале ответов автор —
  «код: <подпись>». Учётки не появляется: в подписанной cookie — id кода, каждый
  запрос проверяет, что код не отозван и не истёк. Вход отозванным кодом — «Ваш код отозван»,
  неизвестным или истёкшим — «Код не подходит или срок его истёк». Код отозвали, пока человек
  был в проекте: запросы к API — `401` с тем же «Ваш код отозван», `GET /api/auth/me` один раз
  отдаёт `code_revoked: true` (и забывает код в сессии) — экран входа пишет это над полем кода. Код — 8 знаков без 0/O и 1/I, показывается
  как «XXXX-XXXX»; вход ищет код по sha256, а рядом лежит и сам код (`access_code.code`,
  решение D-194, миграция 0019): админка показывает действующий код в списке и копирует
  его кнопкой; у кодов, выданных раньше, его нет и не восстановить. Действует 30 дней (до 365), входов сколько угодно.
  Проекта ещё нет в базе (владелец не входил) — `access code` записывает его «без
  владельца» (студия `kind = unowned`, без участников; то же — `access link` без `--owner`),
  при входе владельца `adopt_folders` переводит такие проекты к нему. Список — `access
  codes`, отзыв — `access revoke-code <имя> <id>` (входы кончаются со следующего запроса). Чужой, отозванный и истёкший код отвечают одинаково; больше 20
  неверных кодов с адреса за 10 минут — 429. Выдача из просмотра (кнопка у проекта) — позже.
  Постоянных кодов из окружения больше нет (решение D-195): переменная
  `SHTROBA_ACCESS_CODES` удалена — код выдаётся и копируется в админке. Коды, которые она
  записала раньше, действуют до своего срока или отзыва.
- **Вход для разработки** (`SHTROBA_DEV_LOGIN=1`, решение D-044): кнопка «Зайти для
  разработки» — вход без Google и письма под первым адресом `SHTROBA_SUPERUSERS` (полные
  права, не только чтение). Только http (локально): на https или в Railway `production`
  сервис с ним не стартует.
- **Гость отладки** (`SHTROBA_VISITOR=1`): «Войти как гость» без входа — видит все проекты,
  только чтение. В окружении Railway `production` сервис с ним не стартует.
- **Журнал** (`audit_event`): входы, приглашения, проекты, выдача и использование доступа
  поддержки.

### Код входа

| Модуль | Что в нём |
| --- | --- |
| `service/db/access/` | Правила (импорт — из пакета, `access as acc`): `core.py` — роль в проекте (`project_role`), видимые проекты (`visible_projects`), права (`can`); `accounts.py` — пользователи OAuth, тип учётки, сессии; `folders.py` — папки студий и новые проекты; `invites.py` — приглашения, доступ поддержки; `audit.py` — журнал |
| `service/db/email_codes.py` | Код на почту: выдать (`issue_code`, частота), проверить (`check_code`, срок, попытки) |
| `service/db/access_codes.py` | Код доступа к проекту: выдать (`issue_code`), вход (`use_code`), проверка на каждом запросе (`active_code`), список и отзыв (`list_codes`, `revoke_code`) |
| `service/db/telegram_login.py`, `service/api/telegram.py` | Вход через Telegram: билеты (`issue_ticket`, `bind_chat`, `confirm_phone`, `claim_ticket`, номер — `normalize_phone`); бот — клиент Bot API, разбор обновлений (`handle_update`), вебхук или опрос |
| `service/db/admin/`, `service/api/admin.py` | Админка платформы: виды (`views.py`: студии с прайсом и профилем, пользователи, клиенты, проекты, журнал) и изменения (`changes.py`: участники, роли, приглашения, коды, поддержка, блокировка, сервисы проекта) по правилам `access`, выключатель и лимиты ассистента; API `/api/admin/*` — только действующий суперпользователь (иначе 403), нарушение правила — 409 с причиной |
| `service/db/studio_access.py`, `service/api/studio_access.py` | «Команда и доступ» студии (решение D-223): кто управляет (`manager`: владелец или дизайнер фирмы), сотрудники и их роли, приглашения в студию и в проект со сроком, сроки участников (`set_term`), коды, отзыв; вид экрана (`view`); API `/api/studio/*` — только свои студия и проекты (чужой id — 404), нарушение правила — 409, срок не из 7/30/90 — 422 |
| `service/api/mail.py` | Письмо с кодом на языке страницы: SMTP или лог (локально) |
| `service/db/services.py` | Сервисы проекта (решение D-192): каталог `SERVICES` (`electrical`, `plumbing`, `demolition`, функция `work` — задачи и закупка, 2026-12-21), `normalize`, `enabled` — включённые в порядке каталога (`None` — все), `unknown` — ключи не из каталога, `off`, `switched_off` — выключенные в коде (сантехника, 2026-12-23), их `normalize` убирает; задачи плана работ по ним отбирает `work.service_tasks` |
| `service/db/feedback.py`, `service/api/feedback.py` | Отзывы о сервисе: создание (`create`: вид, текст, контекст `clean_context`, фото, частота `check_rate`), список для админки с фильтрами и счётчиками (`listing`), отметка и заметка (`update`, в журнал); маршруты `POST /api/feedback` и `/api/admin/feedback…`, только в режиме базы; письмо о новом отзыве на `FEEDBACK_NOTIFY_EMAIL` |
| `service/db/plans.py` | Тариф пространства (решение D-245): `PLANS`, `plan_of`, `is_free`, `can_export` (не `free` или суперпользователь), `can_invite` и `check_invite` (на `free` приглашений нет — `PlanRequired` → `403 plan_required`), `set_plan` — админка, в журнал `admin_studio_plan` |
| `service/erasure.py` | Удаление личных данных: исходники проекта (`delete_sources`, админка) и своя учётка (`delete_account`, `confirmed`) — с файлами в хранилище, журнал `admin_sources_delete`, `account_delete` |
| `service/db/intake_queue.py`, `service/api/uploads.py`, `service/api/notify.py` | «Мой ремонт» (решение D-244): загрузка с согласием (`create_upload`, `check_file`, `store_files` — потоком), статусы очереди (`set_status`, `mark_pulled`, `publish`, `check_ready`), очередь админки (`queue`); маршруты `POST /api/projects`, `POST …/sources`; оповещения оператору и человеку (`Notifier`, best effort) |
| `service/api/auth.py`, `auth_config.py`, `login.py` | Веб: настройки из окружения (`auth_config.AuthConfig.from_env`, подбор кода — `CodeLimiter`), маршруты `/api/auth/*` и `/api/invites/*` (`login.py`: Google через Authlib, код на почту `/api/auth/email/start`, `/verify`, Telegram, код доступа `/api/auth/code`), сессия, cookie и проверка доступа к `/api/projects/{имя}/…` (`auth.Auth`: нет входа — 401, чужой проект — 404, нет права — 403) |
| `web/src/pages/Gate`, `widgets/TelegramLogin`, `widgets/EmailLogin`, `widgets/CodeLogin`, `shared/auth.ts` | Экран входа (Telegram, Google, код на почту, код доступа к проекту), выбор «кто вы», принятие приглашения, «Выйти» |

Пока проекты живут в папках, строка `project` связана с папкой по `slug`:
`floorplan-engine access link projects/<имя> --owner <email>` (владелец уже входил и выбрал
тип), ссылка-приглашение — `floorplan-engine access invite projects/<имя> --role client`,
код доступа без учётки — `floorplan-engine access code projects/<имя>`.
Папка без строки в базе видна только суперпользователю и гостю. На сервере связывает сам
вход (решение D-047): пользователь с почтой `SHTROBA_OWNER` входит или выбирает «Фирма» —
все папки без строки уходят в его студию (`access.adopt_folders` из `Auth._adopt`); новые папки
после деплоя подхватываются при следующем входе. Ни консоли, ни перезапуска не нужно.

**Админка платформы** (решение D-057): отдельный фронт `admin/` для владельца платформы
(суперпользователя) над API `/api/admin/*`. Студиям своим доступом управлять — потом, в
настройках студии просмотра. Изменения из админки не пишут в таблицы напрямую, а идут через
правила доступа: человек — в одном пространстве, у клиента — один проект, у студии остаётся
владелец, хозяин квартиры не бывает сотрудником фирмы; каждое — в журнал (`admin_*`).
Админка живёт на домене просмотра по пути `/admin/` (Caddy), поэтому вход общий — через
просмотр. Состояние приглашения, кода и доступа поддержки API отдаёт словом (`active`,
`accepted`, `revoked`, `expired`), людей и студии из журнала — с именами. Устройство фронта —
`admin/README.md`. С 2026-11-28 админка показывает клиентов (`/api/admin/clients`: свой «Мой
ремонт», проект студии или без проекта) и в карточке студии — её прайс и профиль только для
чтения (`price_list.updated_at` — когда прайс записан, миграция `0020`).

**Прайс студии** (решение D-221): страницу прайса открывают и правят только владелец и
дизайнер студии (`access.PRICE_ROLES`) и суперпользователь; монтажнику студии — `403`.

**Главная студия** (решение D-243, миграция `0026`): `studio.core` — студия оператора, «под
админом»; главная одна (частичный уникальный индекс `uq_studio_one_core … WHERE core`), только
фирма (`kind = studio`). Её прайс — основа всех остальных, слоями по ключу снизу вверх: прайс
главной → прайс студии → прайс проекта (`pipeline.prices.merge_prices`, как решение D-201). Строка `price_list` студии хранит только свои ключи («ветку»): ключ, которого в ней
нет, берётся у главной и следует её правкам; снять свою цену — вернуться к цене главной.
`currency`, `note`, `splice` и условия (`terms`) наследуются так же. У самой главной основы нет.
«Мой ремонт» и «без владельца» своего прайса не правят — их смета считается по прайсу главной
(раньше — без цен). Сборка из базы кладёт прайс главной файлом `prices.core.yaml` рядом с
`prices.yaml` студии (`project_store.studio_files`, не для самой главной); `studio pull` и
`scripts/server.py studio-prices` кладут его в папку так же, поэтому сборка из папки считает
те же цены. Кто главная: миграция отмечает фирму, которой владеет суперпользователь, если она одна, иначе —
студию корня (`folder = ''`, `kind = studio`), если она одна; `sync.ensure_owner` (студия `SHTROBA_OWNER`, `project import --create-owner`)
делает свою главной, если главной ещё нет; явно — `floorplan-engine access core --owner
<почта>` (прежняя главная перестаёт ею быть, `access.set_core`, в журнал — `studio_core`). Без
`--owner` команда показывает, какая студия главная.

**Сервисы проекта** (решение D-192, миграция `0018`): у проекта — список включённых
сервисов `project.services` (jsonb): `electrical` (электрика, тёплый пол входит в неё),
`plumbing` (сантехника; пока выключена в коде — решение D-339, `services.off()`: из
списков убирается, включить нельзя), `demolition` (монтаж и демонтаж — пока не реализован: галочка есть,
на сборку и просмотр не влияет) и `work` — функция, а не раздел чертежа: монтаж по задачам и
закупка (решение D-308, `docs/purchasing.md`; выключена — API задач `404`, в проекте
`work: false`; миграция `0032` дописала `work` в уже сохранённые списки, чтобы задачи у них
остались). Каталог и порядок — `service/db/services.py` (`SERVICES`, `normalize`, `enabled`). `NULL` — все сервисы: проекты, заведённые до колонки, ничего не теряют; пустой
список — ни одного. Галочки ставит админ (`PUT /api/admin/projects/{id}/services`, в журнал —
`admin_project_services`), просмотр получает `services` в карточке проекта и скрывает разделы
выключенных; план работ берёт из черновика только задачи включённых сервисов (решение D-207, `work.service_tasks`: домен задачи — ключ сервиса), сборка по-прежнему считает всё; просмотр папок базы не знает и отдаёт весь каталог. API — `docs/service-api.md`,
«Сервисы проекта».

**Лимиты ассистента** (решение D-268, миграция `0030`; `docs/assistant-chat.md`): ассистент в
чате платит за каждый вызов, поэтому до вызова `service/db/assistant_limits.py` складывает
`usage.cost_usd` строк `kind = assistant` — за сутки по серверу, за месяц по студии и проекту — и
считает ответы человеку за сутки (сообщения `analyzer` с `meta.reply_to`, без `meta.limit`).
Отдельных счётчиков нет: сумма всегда сходится с `usage`, индексы — `ix_usage_kind_created`,
`ix_usage_project_created`. Правка ИИ после «Принять» (`kind = check`) в лимит не входит. Строки до
`0030` получили `check`: других вызовов тогда в базу не писали. `project.assistant_on` и
`assistant_usd` у проекта и студии меняет только админ, в журнал. Ассистент
по умолчанию выключен (`assistant_on = false`, решение D-275 (заменено D-328)), и у старых, и у новых проектов:
его включает админ по одному. С 2026-12-22 (миграция `0035`) — наоборот: по умолчанию включён,
миграция включила его у всех проектов, админ выключает по одному; откат миграции возвращает только
значение по умолчанию. Без `SHTROBA_ASSISTANT` на сервере очереди ассистента нет, и включённый
проект ведёт себя как раньше: сообщение ждёт студию.

**Стартовый чат** (решение D-329, миграция `0035`, `service/db/setup_talk.py`):
`project.setup_talk` — разговор первого входа заказчика, как его показал просмотр:
`[{who: assistant | client, text, at}]`, `at` у всех реплик одно — время сохранения. Пишет его
`POST /wizard` с `talk` (`docs/service-api.md`), новый заменяет старый; не тред и не сообщения.
Загружается при обращении (`deferred`): списки проектов его не читают. Удаление аккаунта
заказчика (`erasure.delete_account`) очищает его в проектах, где человек — заказчик; `project
push`/`pull` его не переносят, как и треды. Бэкап — дамп базы, он там есть.
Миграция `0022` читает у проекта только `id` и `studio_id`, поэтому новые колонки `project` её
больше не ломают.

**Папки студий** (решение D-059): у каждой студии свои файлы — проекты, прайс
`prices.yaml` и профиль `studio.yaml` — в своей папке корня просмотра (`access.studio_folder`,
поле `studio.folder`, миграция `0008`): `<корень>/<studio.id>/`. Корень — это `projects/`
оператора: он принадлежит одной студии, той, что забрала папки корня (`access.claim_root` —
из `adopt_folders` и `access link`), и проектам «без владельца». Ядро не меняется: прайс и
профиль оно находит в папке над проектом, то есть в папке его студии. Новая студия прайс
корня папкой не наследует, но с 2026-12-05 получает прайс главной студии основой
(`prices.core.yaml`, «Главная студия»): без своего — смета по ценам главной. С 2026-11-27 прайс и
профиль в папке — только рабочая копия: они живут в базе (`price_list`, `studio_profile`),
просмотр папок их не правит. Рыночная выборка
`market.yaml` — общая, в корне. Запрос к проекту (`Auth.check`) кладёт папку студии проекта в
`request.state.folder`, прайс — папку студии вызывающего. Имя проекта в адресе пока
уникально во всей базе (`project.slug`); уникальность внутри студии — вместе с переходом
адресов на id.

Окружение — в `.env.example` и docstring `service/api/auth.py`. Локально — файл `.env` в корне
репозитория: его читают команды сервиса (`view`, `dev`, `serve`, `access`, `analyze`;
`cli.load_env`), заданное в окружении главнее; `build` и `check` его не читают. Скачанный из
консоли `client_secret_*.json` в git не кладётся (`.gitignore`): id и секрет — в `.env`. На Railway: Postgres (адрес
`postgresql://…` код сам переводит на psycopg 3), `SHTROBA_AUTH=on`, `SHTROBA_SECRET`,
`SHTROBA_PUBLIC_URL`, `GOOGLE_CLIENT_ID` и `GOOGLE_CLIENT_SECRET`, `SHTROBA_SUPERUSERS`;
миграции применяет `deploy/start.sh` при старте. В Google Cloud Console у OAuth-клиента
адрес возврата — `<SHTROBA_PUBLIC_URL>/api/auth/google/callback`.

## Переезд проектов из папок в базу (этап Б)

Решения пользователя 2026-11-03:
- **Правда — база.** Проект живёт в базе; папка — только рабочая копия. Для работы в Claude
  Code: `floorplan-engine project pull` выгружает проект в папку, `push` заливает правки новой
  версией модели (с проверкой, что в базе за это время не появилась более новая). Деплой
  проекты больше не копирует; `projects/` в git перестаёт быть источником.
- **Модель — YAML-текст и jsonb-копия.** Правда — текст каждого файла модели как есть
  (комментарии «# PDF, масштаб», пометки допущений и порядок полей сохраняются, выгрузка в
  папку — байт в байт); рядом — разобранная копия в jsonb для запросов и админки.
- **Файлы — сначала volume, S3 потом.** Интерфейс `ObjectStore` (ключ → байты) с реализацией
  «папка по ключу» на volume сервера; файл адресуется ключом из базы, а не папкой проекта.
  R2/S3 — второй реализацией, когда понадобится.

Ядро не меняется: оно по-прежнему собирает из папки. Сервис выкладывает версию модели,
источники, прайс и профиль студии во временную папку, собирает и забирает результат.

| Шаг | Что |
| --- | --- |
| Б1 | `ObjectStore` (локальная папка по ключу); `model_version` — все файлы модели (+ `plumbing.yaml`, `variant.yaml`, с 2026-11-15 `furniture.yaml`) текстом и jsonb-копией; прайс студии — текстом YAML (с комментариями) |
| Б2 | Проект из базы: выложить версию во временную папку, собрать, забрать `out/` в хранилище (`build`, `build_file`); тесты на круг «база → папка → сборка → хранилище» |
| Б3 | `project push` / `pull`: папка ↔ база (новая версия, источники, сборка); импорт текущих проектов |
| Б4 | Просмотр из базы: проекты и листы — по id проекта из хранилища; правка трасс и вариант — новой версией модели и пересборкой; прайс и профиль — из базы; адреса `web/` — по id, `slug` уникален внутри студии |
| Б5 | Деплой: `start.sh` проекты не копирует; перенос проектов с volume в базу и сверка |
| Б6 | API сервиса (`app.py`, `Workflow`) на базе (проверка доступа уже есть: `project_guard.py`, связь по `project.slug` = id сервиса); кэш выжимок, расход LLM — в базе |
| Б7 | Папки проектов на сервере удаляются после сверки; `FileStorage` остаётся для тестов |

Команды (Б3, `service/sync.py`): `floorplan-engine project push <папка> [--owner]`, `project pull
<имя> [--to] [--force]`, `project import <папка проектов> --owner` (все проекты сразу), `studio
pull <папка> --owner`. Прайсы студии и проекта и профиль студии из папки в базу не идут (решение D-213): правда — база, правка — на странице прайса; `project push` прайс проекта не трогает,
`pull` и `studio pull` пишут их рабочие копии. Папка помнит, откуда она, в скрытом
`.shtroba.yaml` (id проекта и версия; в git не идёт): push откажет, если в базе за это время
появилась версия новее (правка трасс на сервере — сначала pull), pull откажет затирать правки,
которых нет в базе (`--force` — затереть). Новая версия модели — только если файлы изменились;
исходники — по хешу, без повторов; если строка исходника есть, а файла в хранилище нет (выкладка
без volume 2026-11-04 стёрла файлы, строки остались), push записывает его заново под тем же ключом.
Хранилище файлов — `SHTROBA_OBJECTS`: папка (по умолчанию `data/objects`, `LocalObjectStore`)
или бакет Cloudflare R2 — `s3://<бакет>` (`S3ObjectStore`, 2026-12-16). Для бакета нужны
`S3_ENDPOINT` (`https://<account id>.r2.cloudflarestorage.com`), `S3_ACCESS_KEY_ID`,
`S3_SECRET_ACCESS_KEY` (токен R2 `floorplan-engine`, Object Read & Write только на бакеты
`shtroba-uploads-dev` и `shtroba-uploads-prod`), `S3_REGION` необязателен (`auto`). Ключи те же,
что у папки; файлы из бакета API отдаёт через `get()` (`local_path` — `None`). Бэкап и
восстановление знают оба вида хранилища: `scripts/server.py backup` читает бакет внутри контейнера
(ключи R2 на ноутбуке не нужны), `scripts/local.py restore` пишет только в бакет с именем на `-dev`.

Переезд папки в бакет: `floorplan-engine objects copy <папка> s3://<бакет>` — докачивает то, чего в
бакете нет (сверка по ключу и размеру), ничего не удаляет, прерванное копирование запускается
снова; `floorplan-engine objects list` — размер и ключ каждого файла хранилища. Порядок на сервере:
1) выложить версию с командой `objects` и задать в Railway `S3_*`, хранилище ещё на volume;
2) в контейнере — `floorplan-engine objects copy /data/objects s3://shtroba-uploads-prod`;
3) `SHTROBA_OBJECTS=s3://shtroba-uploads-prod` — сервис перезапускается; 4) ещё раз шаг 2 — файлы,
записанные между копированием и перезапуском; 5) `scripts/server.py check`. Volume не отключать,
пока не снят бэкап уже из бакета: назад — прежнее значение `SHTROBA_OBJECTS` и `objects copy`
обратно.

Просмотр из базы (Б4, `service/api/viewer_db.py`) включается `SHTROBA_STORAGE=db` (только со
входом): проект — по id (старая ссылка по имени открывается), листы и `out/` — из последней
сборки в хранилище, модель — из последней версии; правка трасс и вариант — той же функцией ядра
во временной папке, новой версией модели от пользователя (`model_version.user_id`) и
пересборкой; прайс — строка `price_list` студии вызывающего, рыночная выборка — файл в корне.
Без переключателя просмотр работает с папкой, как раньше, — до Б7.

Имя проекта (`slug`) уникально внутри студии (миграция `0010`): у двух студий может быть по своему
`kv42`. Ссылка по имени ищет среди проектов, которые видит вызывающий, и открывается, только если
имя там одно; без вызывающего (команды CLI) имя должно быть одно во всей базе, иначе — «укажите
студию» (`--owner`) или id. Id открывает всегда; доступ проверяется отдельно.

Выкладка (Б5, `deploy/start.sh`): со входом режим базы включён по умолчанию (`SHTROBA_STORAGE=files`
— назад к папкам), хранилище — `SHTROBA_OBJECTS`: `/data/objects` на volume или бакет R2. Старт: миграции, затем `project import
/app/projects-seed --owner $SHTROBA_OWNER --create-owner --only-new` — проекты образа переносятся
один раз, уже лежащее в базе (проекты, прайс и профиль студии) не трогается — кроме потерянных
хранилищем файлов исходников: их импорт берёт из образа (`sync.restore_sources`), новые файлы
образа не добавляет; нет владельца или его
фирмы — создаются (`sync.ensure_owner`, фирма «Shtroba»). Проверено на образе с пустой базой:
первый старт — три проекта перенесены и собраны; правка варианта через API пережила перезапуск.

Строка проекта без модели и исходников (её создают `access link`, код доступа, привязка папки при
входе) считается не перенесённой: импорт и `project push` заполняют её из папки, id и коды доступа
остаются (`sync.take_blank`). Пустая строка «без владельца» переходит в студию владельца, а если
там проект уже есть — вливается в него: коды, приглашения и участники переходят к нему.

Пересобрать проекты из базы текущим кодом, не меняя модель: `floorplan-engine project build
--owner <владелец>` (все проекты студии), `project build <имя>…` или `project build --all` (все
проекты базы, всех студий: локальная копия, `scripts/local.py update`). На сервере — внутри контейнера:
файлы сборок лежат на его volume.

Сборки: у проекта хранятся 3 последние (`project_store.KEEP_BUILDS`, решение D-067) — более старые
удаляются вместе с файлами сразу после новой сборки; версии модели остаются. Хранилище-папка на Railway — только на Volume, подключённом к `/data`: без него выкладка стирает файлы (`deploy/start.sh` предупреждает, `scripts/server.py check` показывает диск).

Эксплуатация: миграции Alembic при выкладке, секреты (`DATABASE_URL`, ключи хранилища) — из
окружения сервера.

Резервная копия (решение D-111) — `uv run python scripts/server.py backup [--to папка]` на
ноутбуке, по умолчанию в `~/shtroba-backups` (вне репозитория). Нужны `railway` с привязанным
проектом и Docker. База — `pg_dump` из образа `postgres:18` по `DATABASE_PUBLIC_URL` сервиса
`Postgres` (в контейнере сервиса `pg_dump` нет; адрес идёт через окружение, не аргументом),
формат custom, проверяется `pg_restore --list`. Файлы хранилища — зеркалом `objects/`: ключ после
записи не меняется, поэтому каждый раз докачиваются только новые; удалённые на сервере старые
сборки в зеркале остаются. Рядом с дампом — список файлов на тот момент
(`shtroba-<дата>-objects.txt`). Перед релизом с миграцией — обязательно.

Восстановление: база — `docker run -i --rm postgres:18 pg_restore --clean --if-exists --no-owner
--dbname="$URL" < db/shtroba-<дата>.dump` (`$URL` — адрес пустой или испорченной базы); файлы —
содержимое `objects/` в хранилище сервера (`/data/objects` на volume или бакет — `objects copy`). Локально
одной командой — `uv run python scripts/local.py restore`: последний дамп копии — в базу из
`docker compose` (только localhost; затем миграции до текущего кода), зеркало `objects/` — в
`SHTROBA_OBJECTS` (`docs/development.md`, «Локально как на сервере»).
