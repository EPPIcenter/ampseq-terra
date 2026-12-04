FROM python:3.12-slim

# pmotools imports pandas and validates the PMO. The image is tagged
# terra-prototype and is not latest.
RUN pip install --no-cache-dir pmotools

WORKDIR /opt/ampseq-terra
COPY ampseq_terra /opt/ampseq-terra/ampseq_terra
ENV PYTHONPATH=/opt/ampseq-terra
