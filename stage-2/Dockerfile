# Standard library only, so nothing is fetched at build or run time.
FROM python:3.12-alpine
WORKDIR /app
COPY exposure ./exposure
RUN python -m compileall -q exposure && mkdir /data
ENV PORT=8080 DATA_DIR=/data PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python", "-m", "exposure"]
