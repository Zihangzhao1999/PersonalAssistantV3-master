FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

COPY output_layer/backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY common/ ./common
COPY output_layer/__init__.py ./output_layer/__init__.py
COPY output_layer/main.py ./output_layer/main.py
COPY output_layer/backend/ ./output_layer/backend/

CMD ["python", "-m", "output_layer.backend.main"]
