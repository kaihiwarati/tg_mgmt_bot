FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libstdc++6 libglib2.0-0 libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN python -c "import numpy as np; from nudenet import NudeDetector; NudeDetector().detect(np.zeros((320,320,3),dtype=np.uint8))"
COPY . .
CMD ["python", "bot.py"]
