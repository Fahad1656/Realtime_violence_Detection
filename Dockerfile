FROM python:3.10-slim
WORKDIR /app

# Install system dependencies including git and ffmpeg
RUN apt-get update && apt-get install -y \
    git \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application files
COPY app.py .
COPY index.html .
COPY movinet_classifier.py .
COPY activity_detection.py .
COPY signal_smoothing.py .
COPY read_streams.py .
COPY stream_processor.py .

# Copy the production_models folder
COPY production_models/ ./production_models/

# Create necessary directories
RUN mkdir -p uploads processed

# Expose port
EXPOSE 7860

# Set environment variables
ENV PYTHONUNBUFFERED=1

# Run the application
CMD ["python", "app.py"]