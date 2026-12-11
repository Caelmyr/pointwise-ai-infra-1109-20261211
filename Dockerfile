FROM python:3.11-slim
WORKDIR /opt/breakerwatch
COPY . /opt/breakerwatch
ENV PYTHONPATH=/opt/breakerwatch/src PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 22650
CMD ["python", "-m", "breakerwatch", "--db", "/state/shift.sqlite", "serve", "--host", "0.0.0.0"]
