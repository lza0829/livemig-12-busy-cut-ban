FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY busy_cut_gate.py freeze_busy_mark.py live_busy_col.py ./
COPY app ./app
ENV 数据目录=/data
ENV 预置目录=/fixtures
EXPOSE 12950
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "12950"]
