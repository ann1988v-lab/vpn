FROM python:3.12-slim
WORKDIR /app
ENV DATA_DIR=/app/data PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py store.py ./
COPY media ./media/
CMD ["python","main.py"]
