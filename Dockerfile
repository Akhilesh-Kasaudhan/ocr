
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    libglib2.0-0 \
    libgl1 \
    libstdc++6 \
    libglx0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv

COPY requirements.txt .

RUN python -m pip install --no-cache-dir --upgrade pip setuptools wheel

RUN python -m pip install --no-cache-dir -r requirements.txt

# Check installed versions
RUN python -m pip show paddlepaddle paddleocr opencv-python opencv-contrib-python

# Test OpenCV independently
RUN python -c "import cv2; print('OpenCV:', cv2.__version__)"

# Test PaddlePaddle
RUN python -c "import paddle; print('Paddle:', paddle.__version__)"

# Test PaddleOCR
RUN python -c "import loguru; loguru.logger.info('Initializing PaddleOCR'); from paddleocr import PaddleOCR; print('PaddleOCR import successful')"

COPY app ./app

EXPOSE 8001

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8001} --workers 1"]
