# ----------------------------------------------------------------------
# HDL SIMULATION ENGINE - DOCKERFILE
# Base Image: Ubuntu 22.04 LTS (Stable, robust, and GHDL-compatible)
# ----------------------------------------------------------------------
FROM ubuntu:22.04

# Prevent interactive prompts during package installation (e.g., timezone requests)
ENV DEBIAN_FRONTEND=noninteractive

# 1. Update Linux package repositories and 2. Install System Dependencies
# - python3 & pip: For the FastAPI server
# - ghdl: The core open-source VHDL simulator
# - curl & git: Required for internal operations and fetching dependencies
RUN apt-get update && apt-get install -y \
    python3 \
    python3-pip \
    ghdl \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

# Set the working directory inside the container
WORKDIR /app

# 3. Install Python Dependencies
# Copy requirements first to leverage Docker cache
COPY requirements.txt .
RUN pip3 install --no-cache-dir -r requirements.txt

# 4. Copy Application Code
# This moves all python files and the static folder (Surfer) into the container
COPY . .

# 5. Create Workspace
# Dedicated folders for simulations and static results to keep things clean
RUN mkdir -p simulation_workspace static/simulations

# Internal container port (Expected by the application)
EXPOSE 8080

# 6. Start the Engine
# Launch the FastAPI server using Uvicorn
CMD ["python3", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]