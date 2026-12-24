FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt requirements-postgres.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-postgres.txt
COPY avyukt_backend ./avyukt_backend
RUN useradd --no-create-home avyukt
USER avyukt
EXPOSE 8000
CMD ["uvicorn", "--factory", "avyukt_backend.app:from_environment", \
     "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
