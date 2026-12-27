FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
# Named, non-login image identities selected only by Scenario 2 Compose.
RUN groupadd -g 21101 iiot-modbus-collector && useradd --uid 21101 --gid 21101 --no-create-home --no-log-init --shell /usr/sbin/nologin iiot-modbus-collector && \
    groupadd -g 21102 iiot-cloud-forwarder && useradd --uid 21102 --gid 21102 --no-create-home --no-log-init --shell /usr/sbin/nologin iiot-cloud-forwarder
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
