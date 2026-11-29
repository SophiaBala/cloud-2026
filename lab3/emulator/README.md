# Емулятор датчиків

Програма емулює три датчики: температури, вологості та освітленості. Кожен датчик надсилає свої вимірювання окремими POST-запитами з власною частотою. Кожні 10 секунд у журналі з'являється, скільки повідомлень пішло і скільки було помилок, а наприкінці виводиться підсумок `TOTAL`.

## Налаштування

Усе задається у `config.json`. Будь-яке значення можна перекрити змінною середовища.

- `TARGET_URL` — куди надсилати дані;
- `API_KEY` — ключ доступу, іде в заголовку `x-api-key`;
- `TEMPERATURE_INTERVAL_MS`, `HUMIDITY_INTERVAL_MS`, `ILLUMINANCE_INTERVAL_MS` — пауза між надсиланнями, від 20 до 100 мс; інше значення емулятор не прийме;
- `DURATION_S` — скільки секунд працювати, за замовчуванням 300; `0` — до Ctrl+C;
- `ANOMALY_RATE` — частка навмисно аномальних значень, за замовчуванням 0,01;
- `LOG_EVERY_S` — як часто писати статистику.

Справжній ключ не записуйте в `config.json`, передавайте його лише через змінну середовища.

Приклад повідомлення:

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

## Локальна перевірка без хмари

Локальний приймач `local_receiver.py` перевіряє ключ і поля за тією самою схемою `../schema/measurement.json`, що й шлюз у хмарі. На коректний запит він відповідає 202, на некоректний 400.

```bash
cd lab3/emulator
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt jsonschema==4.23.0

python local_receiver.py &
DURATION_S=30 python emulator.py
```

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
