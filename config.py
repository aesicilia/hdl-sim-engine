"""
Global Configuration Module (config.py).

This file centralizes critical application constants and environment 
initialization (such as directory creation), avoiding scattered 
'hardcoded' values throughout the codebase.
"""
import os

# --- CONFIGURATION ---
# Python looks for "SERVER_BASE_URL". If not found, it defaults to "http://localhost:8080".
BASE_URL = os.getenv("SERVER_BASE_URL", "http://localhost:8080")

# Directory for serving the generated VCD files
OUTPUT_DIR = "static/simulations"

# Ensure the output directory exists immediately upon import
os.makedirs(OUTPUT_DIR, exist_ok=True)