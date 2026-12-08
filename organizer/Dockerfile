# Read-only sandbox for the organizer's scan (proposal, "Safety: the sandbox").
# The scan runs in here with the user's folder mounted read-only at /data; the executor, which
# moves files, runs outside on the host and only with an approved plan.
#
# Build from the repo root (the image needs shared/handoff.schema.json):
#   docker build -f organizer/Dockerfile -t agentic-organizer:sandbox .
# Run (python -m organizer scan <folder> --sandbox does this for you):
#   docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
#     --mount type=bind,src=<folder>,dst=/data,readonly agentic-organizer:sandbox
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1

WORKDIR /app/organizer
COPY organizer/requirements-runtime.txt ./
RUN pip install --no-cache-dir -r requirements-runtime.txt

COPY shared/handoff.schema.json /app/shared/handoff.schema.json
COPY organizer/organizer ./organizer

# Not root: even a writable mount would only be writable by this unprivileged user.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin sandbox
USER 10001

ENTRYPOINT ["python", "-m", "organizer"]
CMD ["scan", "/data"]
