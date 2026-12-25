FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements-postgres.txt
COPY *.py *.json intent_encoder.npz calibrated.npz paired.npz Review.html ./
COPY dashboard/ dashboard/
USER 10001:10001
CMD ["uvicorn", "service:managed_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
