
FROM python:3.10-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    libglib2.0-0 \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

# Reinstall the pinned pyclipper version cleanly
RUN pip install --no-cache-dir --force-reinstall pyclipper==1.3.0.post6

# Verify the compiled extension before loading PaddleOCR
RUN python -c "import pyclipper; print('pyclipper:', pyclipper.__version__)"

COPY app ./app

# Pre-download PaddleOCR models
# RUN python -c "from paddleocr import PaddleOCR; PaddleOCR(use_angle_cls=True, lang='en', show_log=False)"

EXPOSE 8001

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1"]
