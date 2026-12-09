# Лабораторна 3: обробка даних IoT-датчиків serverless-технологіями

Емулятор надсилає вимірювання трьох датчиків і знімки камери. API Gateway кладе їх у чергу SQS без жодного коду. Lambda-функція, яку запускає сама черга, перевіряє і перераховує дані, а потім пише їх в Aurora PostgreSQL і, в первинному вигляді, в DynamoDB. Знімки камери завантажуються напряму в S3 за тимчасовим підписаним посиланням. Окрема функція за тим самим шлюзом повертає історію датчика.

Постійно запущених контейнерів немає: усе, крім емулятора, запускається подіями й оплачується за виклик. Повна схема і призначення кожного компонента описані в [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

```
емулятор ─POST /measurements─▶ API Gateway ─▶ SQS ─▶ Lambda iot-processor ─┬─▶ Aurora PostgreSQL
    │                               │            └─▶ DLQ (після 3 спроб)    └─▶ DynamoDB (сирі дані)
    ├─POST /uploads──────────────▶ API Gateway ─▶ Lambda iot-uploads ─▶ presigned PUT
    └─PUT знімка────────────────────────────────────────────────────────────▶ S3
клієнт ─GET /sensors/{id}/history─▶ API Gateway ─▶ Lambda iot-history ─▶ PostgreSQL / DynamoDB (+ presigned GET на S3)
```

## Публічна адреса

Приймач: `https://aqfvn23v91.execute-api.eu-central-1.amazonaws.com/v1/measurements`

| Метод і шлях | Що робить |
|---|---|
| `POST /v1/measurements` | приймає вимірювання в чергу, відповідає 202 або 400 |
| `POST /v1/uploads` | видає камері підписане посилання для завантаження знімка |
| `GET /v1/sensors/{sensor_id}/history?from=&to=&limit=&source=` | історія датчика, новіші першими |

Усі запити потребують заголовка `x-api-key`. Ключ видає `terraform output -raw api_key`, у репозиторії його немає. Після `terraform destroy` і нового `apply` адреса зміниться, актуальну показує `terraform output ingest_url`.

## Структура

| Шлях | Що там |
|---|---|
| `emulator/` | Емулятор датчиків і камери, `Dockerfile`, локальний приймач для перевірки без хмари, [інструкція із запуску](emulator/README.md) |
| `functions/` | Код Lambda: `processor.py` і `sensors.py` (обробка з черги), `history.py` (історія), `uploads.py` (посилання для завантаження), `db.py`, `raw_store.py`, `blobs.py` (доступ до PostgreSQL, DynamoDB і S3), `schema.sql` |
| `schema/` | JSON-схеми тіла запитів; їх використовують і шлюз, і локальний приймач |
| `terraform/` | Уся інфраструктура: шлюз, черги, функції, бази, S3, аларм |
| `docs/` | Документація до кожного завдання |

| Завдання | Документ |
|---|---|
| Загальна схема | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| 1. Емулятор датчиків | [emulator/README.md](emulator/README.md) |
| 2. Приймання даних у чергу | [docs/INGEST.md](docs/INGEST.md) |
| 3. Обробка даних функціями | [docs/PROCESSING.md](docs/PROCESSING.md) |
| 4. Збереження і читання історії | [docs/DATA.md](docs/DATA.md) |
| 5. Черга недоставлених повідомлень | [docs/DLQ.md](docs/DLQ.md) |
| 6. Нереляційна база для сирих даних | [docs/NOSQL.md](docs/NOSQL.md) |
| 7. Бінарні дані в об'єктному сховищі | [docs/BLOB.md](docs/BLOB.md) |

## Розгортання

Потрібні Terraform ≥ 1.6, AWS CLI з налаштованим профілем і Docker для емулятора. Бюджет зі сповіщенням налаштований у лабораторній 1 (`infra/budget.tf`).

```bash
cd lab3/terraform
terraform init
terraform apply
```

Необов'язкові змінні задаються в `terraform.tfvars`, який не потрапляє в репозиторій. Наприклад, `alert_email = "..."` вмикає листи від аларму DLQ. Решта змінних з типовими значеннями описана в `variables.tf`.

Демонстрація, 5 хвилин:

```bash
cd lab3/emulator
docker build -t iot-emulator .
docker run --rm \
  -e TARGET_URL="$(terraform -chdir=../terraform output -raw ingest_url)" \
  -e API_KEY="$(terraform -chdir=../terraform output -raw api_key)" \
  -e DURATION_S=300 iot-emulator
```

Перевірка історії:

```bash
cd lab3/terraform
B=$(terraform output -raw api_base_url); KEY=$(terraform output -raw api_key)
curl -H "x-api-key: $KEY" "$B/sensors/temp-lviv-01/history?limit=5"
curl -H "x-api-key: $KEY" "$B/sensors/cam-lviv-01/history?limit=2"
```

Прибирання: `terraform destroy`. Бакет S3 видаляється разом із файлами.

## Обмеження заради безкоштовних лімітів

- Пауза між надсиланнями кожного датчика — щонайменше 20 мс, камера знімає раз на 10–30 с, а емулятор сам зупиняється через `DURATION_S`.
- Шлюз пропускає щонайбільше 200 запитів за секунду.
- Процесор працює не більше ніж у двох копіях, база масштабується від 0 до 1 ACU і засинає через 5 хвилин без запитів.
- Журнали зберігаються 7 днів, сирі дані й знімки — 30 днів.
