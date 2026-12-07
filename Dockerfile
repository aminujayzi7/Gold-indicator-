FROM python:3.10-slim

# Install Wine and Xvfb (virtual display for MT5)
RUN apt-get update && apt-get install -y \
    wine \
    xvfb \
    wget \
    x11-utils \
    && rm -rf /var/lib/apt/lists/*

# Setup Wine prefix
ENV WINEPREFIX=/root/.wine
ENV WINEARCH=win64

# Download and install MT5 (Headless)
RUN wget https://download.mql5.com/cdn/web/metaquotes.software.corp/mt5/mt5setup.exe && \
    xvfb-run wine mt5setup.exe /auto && \
    rm mt5setup.exe

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# Expose port for FastAPI
EXPOSE 8000

# Start the webhook
CMD ["uvicorn", "app.webhook:app", "--host", "0.0.0.0", "--port", "8000"]
