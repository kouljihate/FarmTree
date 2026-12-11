# FarmTree as a Flet web app. On a headless Linux host flet already forces the
# web server (is_linux_server()), but FLET_FORCE_WEB_SERVER makes that explicit
# so the container does not depend on detection.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FLET_FORCE_WEB_SERVER=1 \
    FLET_SERVER_IP=0.0.0.0 \
    FLET_SERVER_PORT=8550

WORKDIR /app

# flet-web ships the Flutter web client bundle; it is the "web" extra of flet and
# is not pulled in by a plain `pip install flet`.
COPY requirements.txt ./
# flet-web 0.86.5 still passes `openapi_prefix` to FastAPI, which newer FastAPI
# releases removed, so the pair has to be pinned together or the web server dies
# at startup with `FastAPI.__init__() got an unexpected keyword argument`.
RUN pip install --no-cache-dir --timeout 300 --retries 20 -r requirements.txt \
    "flet-web==0.86.5" "fastapi==0.115.12" "starlette==0.45.3"

# Only what the app imports, so no keystore, logs, data or .git can leak in.
COPY main.py version.py ./
COPY app ./app
COPY assets ./assets

# flet 0.86.5's web server does not merge the app assets dir into the static
# root: the Flutter client asks for /app/assets/fonts/*.ttf and gets a 404, so
# every text falls back to a system font (the Arabic VIP-Rawy face especially).
# Copy the fonts into the packaged web root at both paths the client may use.
RUN WEB=$(python -c "import flet_web, os; print(os.path.join(os.path.dirname(flet_web.__file__), 'web'))") \
    && mkdir -p "$WEB/app/assets/fonts" \
    && cp /app/assets/fonts/*.ttf "$WEB/app/assets/fonts/" \
    && cp /app/assets/fonts/*.ttf "$WEB/assets/fonts/"

# data/ (TinyDB file, logs, Mongo URI) is created at runtime and mounted, not baked in.
VOLUME ["/app/data"]

EXPOSE 8550

CMD ["python", "main.py"]
