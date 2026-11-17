FROM python:3.12-slim
WORKDIR /srv
COPY pyproject.toml ./
RUN pip install --no-cache-dir fastapi uvicorn httpx pydantic
COPY app ./app
COPY third_party ./third_party
RUN useradd -r -u 10001 ve && mkdir -p /data && chown ve /data
USER ve
ENV VE_DATA_DIR=/data
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
