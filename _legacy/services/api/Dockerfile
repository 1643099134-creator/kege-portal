FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev curl \
    && rm -rf /var/lib/apt/lists/*

# LibreOffice: Office 转 PDF 供在线预览（仅三件套+中文字体，避免全量镜像）
RUN apt-get update && apt-get install -y --no-install-recommends \
    libreoffice-writer libreoffice-calc libreoffice-impress \
    fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*

# soffice 运行需要可写 HOME
ENV HOME=/tmp

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

EXPOSE 8000

# 默认命令由 docker-compose 覆盖（先迁移 + seed 再启动）
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
