"""
GHDL Simulation Engine Module (ghdl_engine.py).

This module handles the interaction with the GHDL toolchain.
It manages file creation, compilation (import, make), and execution
of the VHDL simulation, returning the paths to the generated VCD files.
"""
import subprocess
import os
from config import OUTPUT_DIR

# --- GHDL ENGINE ---
def run_ghdl_simulation(files, entity_name, unique_id, stop_time):
    """
    Compiles and simulates multiple VHDL files. Returns (success, logs, vcd_path, vcd_filename).
    Runs inside a specific subfolder to avoid path issues.
    Uses 'ghdl -m' to automatically handle dependencies between files.
    """
    
    # 1. ABSOLUTE PATH SETUP (Fixes Viewer 404 Error)
    # Convert the relative path from config.py to an absolute system path.
    # This ensures GHDL writes exactly where FastAPI expects to read.
    base_dir = os.path.abspath(OUTPUT_DIR)
    sim_dir = os.path.join(base_dir, unique_id)
    os.makedirs(sim_dir, exist_ok=True)
    
    vcd_output = "simulation.vcd"
    vcd_full_path = os.path.join(sim_dir, vcd_output)
    
    # 2. WRITE CODE TO FILES (Original Logic Restored)
    # Iterates over the list of file objects provided by the API.
    file_names = []
    for file_obj in files:
        # Security: Use basename to prevent directory traversal
        safe_name = os.path.basename(file_obj.name)
        file_path = os.path.join(sim_dir, safe_name)
        
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(file_obj.content)
        
        file_names.append(safe_name)
    
    try:
        # GHDL Workflow for Multi-File Projects:
        # Step 1: Import (-i): Register all files in the GHDL work library
        subprocess.run(["ghdl", "-i"] + file_names, cwd=sim_dir, check=True, capture_output=True)
        
        # Step 2: Make (-m): Automatically analyze and elaborate dependencies in order
        # (Builds the TOP entity)
        subprocess.run(["ghdl", "-m", entity_name], cwd=sim_dir, check=True, capture_output=True)
        
        # Step 3: Run (-r): Execute the simulation
        # We pass the stop_time and output VCD file
        subprocess.run(
            ["ghdl", "-r", entity_name, f"--vcd={vcd_output}", f"--stop-time={stop_time}"], 
            cwd=sim_dir, 
            check=True, 
            capture_output=True, 
            timeout=30 # Safety timeout (real seconds) to prevent server hangs
        )
        
        # Return success and the ABSOLUTE path to the VCD for the parser
        return True, "Simulation Successful", vcd_full_path, vcd_output
        
    except subprocess.TimeoutExpired:
        return False, "Error: The simulation took too long (CPU timeout). Try reducing the 'stop_time'.", None, None
    except subprocess.CalledProcessError as e:
        # Capture both stdout and stderr for better debugging of GHDL errors
        error_msg = e.stderr.decode() if e.stderr else e.stdout.decode()
        return False, f"GHDL Error:\n{error_msg}", None, None
    except Exception as e:
        return False, f"System Error: {str(e)}", None, None