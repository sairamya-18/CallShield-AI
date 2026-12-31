FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY classifier.py context.py dashboard.py decision_engine.py detector.py dialogue.py hosted.py model.json natural_voice.py phone.py regional.py replies.py ./
USER 10001
EXPOSE 8000
CMD ["sh","-c","exec python -m uvicorn hosted:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --no-access-log --log-level warning --ws-max-size 32768"]
