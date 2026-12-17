FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ftbot ./ftbot
RUN useradd --create-home bot && chown bot /app
USER bot
CMD ["python", "-m", "ftbot"]
