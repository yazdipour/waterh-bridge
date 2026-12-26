FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py secrets.jso[n] ./
COPY waterh ./waterh
COPY static ./static
ARG VERSION=dev
ENV HOST=0.0.0.0 APP_VERSION=$VERSION
CMD ["python", "app.py"]
