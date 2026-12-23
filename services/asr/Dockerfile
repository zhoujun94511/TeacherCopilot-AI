FROM python:3.11-slim

ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_INDEX_URL=${PIP_INDEX_URL} \
    HF_ENDPOINT=https://hf-mirror.com \
    ASR_MODEL_SIZE=base \
    ASR_COMPUTE_TYPE=int8

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py ./

EXPOSE 8867

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8867"]
