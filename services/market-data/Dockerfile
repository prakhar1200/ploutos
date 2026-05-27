FROM python:3.11-slim

WORKDIR /app

COPY ../../libs/ploutos-core /tmp/ploutos-core
RUN pip install --no-cache-dir /tmp/ploutos-core

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/

EXPOSE 8000

CMD ["python", "-m", "src.main"]
