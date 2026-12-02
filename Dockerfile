FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml .
COPY neuroroute/ neuroroute/
RUN pip install --no-cache-dir . && useradd --system --uid 10001 --create-home neuroroute \
    && mkdir /data && chown neuroroute /data
USER neuroroute
ENV NEUROROUTE_DB=/data/neuroroute.sqlite
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "neuroroute.api:app", "--host", "0.0.0.0", "--port", "8000"]
