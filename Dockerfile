# Use an official Python runtime as a parent image
FROM python:3.10-slim

# Install system dependencies (Poppler is required for pdf2image)
RUN apt-get update && apt-get install -y \
    poppler-utils \
    && rm -rf /var/lib/apt/lists/*

# Set the working directory in the container
WORKDIR /app

# Copy the requirements file into the container
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy the current directory contents into the container at /app
COPY . .

# Create the invoice folder if it doesn't exist
RUN mkdir -p INVOICE-FILES

# Expose the port that the app runs on (Render sets PORT env var)
EXPOSE 2027

# Define environment variable for unbuffered output
ENV PYTHONUNBUFFERED=1

# Run invoice.py when the container launches
CMD ["python", "invoice.py"]
