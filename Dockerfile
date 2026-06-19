FROM python:3.12-slim

WORKDIR /app

COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/main.py .
COPY app/templates/ templates/

EXPOSE 5000

CMD ["gunicorn", "main:app", "-b", "0.0.0.0:5000", "--workers", "2", "--timeout", "120", "--preload"]
