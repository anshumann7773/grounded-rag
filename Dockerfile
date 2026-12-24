FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml ./
# Install the dependencies first, so that a change in the code doesn't download them again.
RUN python -c "import tomllib; print(*tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies'], sep='\n')" > /tmp/requirements.txt \
    && pip install --no-cache-dir -r /tmp/requirements.txt
COPY grounded ./grounded
COPY web ./web
COPY access.yaml ./
RUN useradd --create-home app && mkdir data models && chown app data models
ENV GROUNDED_MODELS=/app/models
USER app
EXPOSE 8000
CMD ["python", "-m", "grounded", "serve", "--host", "0.0.0.0"]
