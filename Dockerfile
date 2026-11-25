FROM python:3.13-alpine

WORKDIR /app

COPY app/app.py .

EXPOSE 8080

CMD ["python", "app.py"]