FROM python:3.13-slim
RUN pip install --no-cache-dir "paho-mqtt>=2,<3" "cryptography>=43" tzdata && mkdir /donnees && chown 1000:1000 /donnees
COPY *.py /app/
COPY web /app/web
USER 1000:1000
ENTRYPOINT ["python", "-u", "/app/conso.py", "--config", "/donnees/config.json"]
