# Imagen única para los dos modos. Datos reales: montar la carpeta en /app/data/real
#   docker build -t cotizador .
#   docker run -p 8501:8501 --env-file .env cotizador                       # demo
#   docker run -p 8501:8501 --env-file .env -e DATA_MODE=real \
#              -v "$PWD/data/real:/app/data/real" cotizador                 # real
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN python -m etl.generate_synthetic
EXPOSE 8501
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]
