FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DJANGO_SETTINGS_MODULE=backend.settings.prod

WORKDIR /app

# Todas las dependencias de requirements.txt se instalan desde wheels
# (incluido psycopg2-binary), por lo que no hacen falta gcc ni libpq-dev.
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

COPY . /app/

# Render define PORT (10000 por defecto); 8000 es solo el valor local.
EXPOSE 8000

# Forma exec: sh es PID 1 y "exec" lo sustituye por gunicorn, que recibe SIGTERM.
# Si collectstatic o migrate fallan, la cadena && se corta y gunicorn no arranca.
# --upload-unhashed-files: el collectstatic de django-cloudinary-storage (que
# sustituye al de Django) por defecto solo genera los archivos con hash; con la
# opcion copia tambien los originales, como el collectstatic estandar. Todo se
# escribe en STATIC_ROOT local (WhiteNoise); no se sube nada a Cloudinary.
CMD ["sh", "-c", "python manage.py collectstatic --no-input --upload-unhashed-files && python manage.py migrate --no-input && exec gunicorn backend.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers ${WEB_CONCURRENCY:-2} --access-logfile -"]
