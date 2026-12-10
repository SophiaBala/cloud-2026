# Емулятор датчиків

Програма емулює чотири датчики: температури, вологості, освітленості та камеру. Перші три надсилають свої вимірювання окремими POST-запитами з власною частотою. Камера раз на 10–30 секунд робить знімок JPEG до 1 МБ, завантажує його напряму в S3 за тимчасовим підписаним посиланням і лише потім надсилає звичайне повідомлення з ключем файлу, докладніше в `../docs/BLOB.md`. Кожні 10 секунд у журналі з'являється, скільки повідомлень пішло і скільки було помилок, а наприкінці виводиться підсумок `TOTAL`.

## Налаштування

Усе задається у `config.json`. Будь-яке значення можна перекрити змінною середовища.

- `TARGET_URL` — куди надсилати дані;
- `API_KEY` — ключ доступу, іде в заголовку `x-api-key`;
- `UPLOADS_URL` — де камера бере посилання для завантаження; якщо не задано, це `TARGET_URL` з `/uploads` замість `/measurements`;
- `TEMPERATURE_INTERVAL_MS`, `HUMIDITY_INTERVAL_MS`, `ILLUMINANCE_INTERVAL_MS` — пауза між надсиланнями, від 20 до 100 мс; інше значення емулятор не прийме;
- `CAMERA_INTERVAL_S` — пауза між знімками, від 10 до 30 с, за замовчуванням 15;
- `DURATION_S` — скільки секунд працювати, за замовчуванням 300; `0` — до Ctrl+C;
- `ANOMALY_RATE` — частка навмисно аномальних значень, за замовчуванням 0,01;
- `LOG_EVERY_S` — як часто писати статистику.

Справжній ключ не записуйте в `config.json`, передавайте його лише через змінну середовища.

Приклад повідомлення датчика:

```json
{
  "sensor_id": "temp-lviv-01",
  "sensor_type": "temperature",
  "value": 21.37,
  "unit": "C",
  "location": {"lat": 49.8397, "lon": 24.0297},
  "measured_at": "2026-11-29T20:48:58.716Z"
}
```

Повідомлення камери. `value` — розмір знімка в байтах:

```json
{
  "sensor_id": "cam-lviv-01",
  "sensor_type": "camera",
  "value": 198734,
  "unit": "B",
  "location": {"lat": 49.8414, "lon": 24.0316},
  "measured_at": "2026-12-09T20:58:12.402Z",
  "object_key": "camera/cam-lviv-01/2026/12/09/205812-3f9c….jpg"
}
```

У журналі для камери додатково видно, скільки кілобайтів завантажено: `cam-lviv-01 sent=20 errors=0 uploaded_kb=3880`.

## Локальна перевірка без хмари

Локальний приймач `local_receiver.py` перевіряє ключ і поля за тими самими схемами з `../schema/`, що й шлюз у хмарі. На коректне вимірювання він відповідає 202, на некоректне 400. Для камери він імітує S3: `POST /uploads` видає одноразове посилання на сам приймач, а `PUT` за ним приймає файл, лише якщо тип і розмір збігаються із заявленими.

```bash
cd lab3/emulator
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt jsonschema==4.23.0

python local_receiver.py &
DURATION_S=30 python emulator.py
```

Так виглядає перевірка: спершу емулятор відмовляється працювати з паузою 10 мс, потім 30 секунд надсилає дані на локальний приймач без жодної помилки, а наприкінці збирається Docker-образ.

![Локальна перевірка емулятора](../docs/img/emulator-local.png)

## Запуск у Docker

```bash
cd lab3/emulator
docker build -t iot-emulator .

docker run --rm --add-host=host.docker.internal:host-gateway \
  -e TARGET_URL=http://host.docker.internal:8080/measurements \
  -e DURATION_S=60 iot-emulator
```

## Запуск проти хмари

Адресу і ключ можна взяти з Terraform:

```bash
docker run --rm \
  -e TARGET_URL="$(terraform -chdir=../terraform output -raw ingest_url)" \
  -e API_KEY="$(terraform -chdir=../terraform output -raw api_key)" \
  -e DURATION_S=600 iot-emulator
```
