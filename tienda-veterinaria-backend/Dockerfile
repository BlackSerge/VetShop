FROM python:3.12-slim


ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1


ENV DJANGO_SETTINGS_MODULE=backend.settings.prod


WORKDIR /app


RUN apt-get update && apt-get install -y \
    libpq-dev \
    gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

COPY . /app/

# Render inyecta PORT (10000 por defecto); 8000 solo se usa como valor local.
EXPOSE 8000

# collectstatic: --upload-unhashed-files es necesario porque django-cloudinary-storage
# sobrescribe collectstatic y por defecto solo copia los archivos con hash.
CMD sh -c "python manage.py collectstatic --no-input --upload-unhashed-files && python manage.py migrate --no-input && exec gunicorn backend.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers ${WEB_CONCURRENCY:-2} --access-logfile -"