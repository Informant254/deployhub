FROM python:3.11-slim

WORKDIR /app

# Install system deps
RUN apt-get update && apt-get install -y nginx git && rm -rf /var/lib/apt/lists/*

# Install Python deps
COPY server/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy app
COPY server/ /app/server/
COPY frontend/dist/ /app/frontend/dist/
COPY nginx/ /app/nginx/
COPY scripts/ /app/scripts/

# Expose ports
# 8000 = API, 80 = Nginx, 443 = SSL
EXPOSE 80 443 8000

CMD ["python", "-m", "uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8000"]
