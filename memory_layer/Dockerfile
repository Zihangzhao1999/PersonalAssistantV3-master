FROM python:3.11-slim
WORKDIR /app
COPY memory_layer/requirements.txt /tmp/memory-requirements.txt
RUN pip install --no-cache-dir -r /tmp/memory-requirements.txt
COPY . .
RUN mkdir -p data
CMD ["python", "-m", "memory_layer.main_writer"]
