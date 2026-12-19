# Serveur Workprint sur Linux / NAS / VM
#   docker build -t workprint server/
#   docker run --rm -v workprint-data:/data workprint python -m workprint_server init --org "Ma PME"
#   docker run -d --name workprint -p 8765:8765 -v workprint-data:/data --restart unless-stopped workprint
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY workprint_server ./workprint_server
ENV WORKPRINT_DATA=/data PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8765
CMD ["python", "-m", "workprint_server", "run"]
