FROM python:3.11-slim

WORKDIR /app

# Install required packages, including unzip for Deno
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg curl ca-certificates unzip && rm -rf /var/lib/apt/lists/*

# Install Deno
RUN curl -fsSL https://deno.land/install.sh | sh

ENV PATH="/root/.deno/bin:${PATH}"
ENV PYTHONUNBUFFERED=1

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application files
COPY . .

# Start application
CMD ["sh", "-c", "exec gunicorn --bind :${PORT:-8080} --workers 1 --threads 4 --timeout 300 server:app"]
