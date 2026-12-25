FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ app/
COPY database/ database/
COPY prompts/ prompts/
COPY data/synthetic_leads.csv data/synthetic_leads.csv
COPY data/generate_synthetic_leads.py data/generate_synthetic_leads.py

EXPOSE 8000 8501

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
