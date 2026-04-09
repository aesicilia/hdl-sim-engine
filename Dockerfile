# ----------------------------------------------------------------------
# HDL SIMULATION ENGINE - DOCKERFILE
# Base Image: HDLC (Hardware Design Language Containers)
# Includes precompiled GHDL, Yosys, and ghdl-yosys-plugin.
# ----------------------------------------------------------------------
FROM hdlc/ghdl:yosys

ENV DEBIAN_FRONTEND=noninteractive

# 1. Install server and WaveDrom dependencies
# (ghdl and yosys are omitted as they are pre-installed in the base image)
RUN apt-get update && apt-get install -y \
    python3 \
    python3-pip \
    curl \
    libfontconfig1 \
    && rm -rf /var/lib/apt/lists/*

# 2. Install Node.js (Required for WaveDrom)
RUN curl -fsSL https://deb.nodesource.com/setup_18.x | bash - && \
    apt-get install -y nodejs

# 3. Install WaveDrom CLI
RUN npm install -g wavedrom-cli

WORKDIR /app

# 4. Install Python dependencies
COPY requirements.txt .
RUN pip3 install --no-cache-dir -r requirements.txt

# 5. Copy application code
COPY . .

# 6. Create the simulation workspace
RUN mkdir -p simulation_workspace

ENV PORT=8080

# 7. Start the engine
CMD ["python3", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]