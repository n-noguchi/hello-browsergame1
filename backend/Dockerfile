FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# 依存関係を先にインストール（レイヤーキャッシュ効率化）
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# アプリケーション本体と静的リソースをコピー
COPY app ./app
COPY static ./static

# SQLite 用データディレクトリ
RUN mkdir -p /app/data

EXPOSE 8000

# 開発モード（--reload）。本番では --reload を外すこと
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
