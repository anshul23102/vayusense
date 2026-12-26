FROM python:3.11-slim

WORKDIR /srv
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock

COPY . .
# the newest data is not in main's history; the build fails, and the running version stays up,
# if the pinned files cannot be fetched or do not match their checksums
RUN python -m vayudata.published fetch

# Run as a non-root user: if a future dependency vulnerability or bug ever
# lets an attacker execute code inside this container, they land as an
# unprivileged user, not root -- a real container-escape or arbitrary-write
# bug is far less dangerous from here.
RUN useradd --create-home --shell /usr/sbin/nologin vayusense \
    && chown -R vayusense:vayusense /srv
USER vayusense

ENV PORT=8080
CMD exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT}
