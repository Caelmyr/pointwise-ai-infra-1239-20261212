FROM python:3.11-slim
WORKDIR /work
COPY src ./src
ENV PYTHONPATH=/work/src
CMD ["python3","-m","fillguard","serve"]
