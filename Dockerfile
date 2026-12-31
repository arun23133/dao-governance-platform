FROM python:3.12-slim
WORKDIR /app
COPY dao_governance ./dao_governance
COPY pyproject.toml README.md ./
# Local/demo use only: the API has no authentication and tokens are fictional.
# Do not publish this port on an untrusted network.
ENV DAO_HOST=0.0.0.0 DAO_PORT=8772 DAO_DATA=/data/dao.json
RUN mkdir -p /data && useradd --system --no-create-home appuser \
    && chown -R appuser /app /data
USER appuser
VOLUME ["/data"]
EXPOSE 8772
HEALTHCHECK --interval=30s --timeout=3s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8772/health', timeout=2)"
CMD ["python","-m","dao_governance","serve","--seed-demo"]
