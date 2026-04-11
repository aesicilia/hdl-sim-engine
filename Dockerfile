# ----------------------------------------------------------------------
# HDL SIMULATION ENGINE - DOCKERFILE
# Base Image: HDLC (Hardware Design Language Containers)
# Includes precompiled GHDL, Yosys, and ghdl-yosys-plugin.
# ----------------------------------------------------------------------
FROM hdlc/ghdl:yosys

ENV DEBIAN_FRONTEND=noninteractive

# 1. Install server and WaveDrom dependencies
# (ghdl and yosys are omitted as they are pre-installed in the base image)
# Note: python3-pip is removed here; we will use 'uv' to manage Python packages.
RUN apt-get update && apt-get install -y \
    python3 \
    curl \
    libfontconfig1 \
    && rm -rf /var/lib/apt/lists/*

# 2. Install Node.js (Required for WaveDrom and NetlistSVG)
RUN curl -fsSL https://deb.nodesource.com/setup_18.x | bash - && \
    apt-get install -y nodejs

# 3. Install WaveDrom CLI and NetlistSVG
RUN npm install -g wavedrom-cli netlistsvg

# --- INJECT MODERN PYTHON 3.11 USING 'UV' ---

# 4. Install 'uv' (next-generation Python package manager)
RUN curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="/usr/local/bin" sh

# 5. Download Python 3.11 and create an isolated virtual environment in /opt/venv
RUN uv python install 3.11
RUN uv venv /opt/venv --python 3.11

# 6. Make this new virtual environment the default Python for the container
ENV PATH="/opt/venv/bin:$PATH"

# ----------------------------------------------

WORKDIR /app

# 7. Install Python dependencies using 'uv pip' (10x-100x faster)
COPY requirements.txt .
RUN uv pip install --python /opt/venv -r requirements.txt

# 8. Copy application code
COPY . .

# 9. Create the simulation workspace
RUN mkdir -p simulation_workspace

ENV PORT=8080

# 10. Start the engine
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]