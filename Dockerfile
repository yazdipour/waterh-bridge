FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py secrets.jso[n] ./
COPY waterh ./waterh
COPY static ./static
ENV HOST=0.0.0.0
CMD ["python", "app.py"]
