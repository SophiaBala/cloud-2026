FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY emulator.py config.json ./

RUN useradd --create-home emulator
USER emulator

ENV PYTHONUNBUFFERED=1
CMD ["python", "emulator.py"]
