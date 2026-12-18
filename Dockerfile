
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    libglib2.0-0 \
    libgl1 \
    libstdc++6 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv

COPY requirements.txt .

# Install build tools required by PaddlePaddle
RUN python -m pip install --no-cache-dir --upgrade pip setuptools wheel

# Install application dependencies
RUN python -m pip install --no-cache-dir -r requirements.txt

# Verify PaddlePaddle
RUN python -c "import paddle; print('Paddle version:', paddle.__version__)"

# Verify PaddleOCR
RUN python -c "from paddleocr import PaddleOCR; print('PaddleOCR import successful')"

COPY app ./app

EXPOSE 8001

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8001} --workers 1"]
