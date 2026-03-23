FROM python:3.11-slim
WORKDIR /app
COPY perception_layer/requirements.txt /tmp/perception-requirements.txt
RUN pip install --no-cache-dir -r /tmp/perception-requirements.txt
COPY . .
CMD ["python", "-m", "perception_layer.main"]
