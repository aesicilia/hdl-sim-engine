"""
Yosys Synthesis Engine Module (yosys_engine.py).

This module handles interaction with the Yosys synthesizer.
It uses the ghdl-yosys plugin to read VHDL and generate a report of the actual hardware (area, cells, logic gates).
"""

import subprocess
import os
from config import OUTPUT_DIR

def run_yosys_synthesis(files, entity_name, unique_id):
    """
    Synthesizes multiple VHDL files. Returns (success, log_output).
    """
    # 1. Prepare the working directory using the UUID
    base_dir = os.path.abspath(OUTPUT_DIR)
    sim_dir = os.path.join(base_dir, unique_id)
    os.makedirs(sim_dir, exist_ok=True)
    
    # 2. Save the VHDL files to disk
    file_names = []
    for file_obj in files:
        safe_name = os.path.basename(file_obj.name)
        file_path = os.path.join(sim_dir, safe_name)
        
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(file_obj.content)
        
        file_names.append(safe_name)
    
    # 3. Construct the Yosys command
    # Join the file names separated by spaces
    files_str = " ".join(file_names)
    
    # The command does 4 things:
    # a) Reads the files with GHDL and elaborates the TOP entity
    # b) Executes a generic synthesis (synth)
    # c) Generates the JSON netlist for the SVG viewer (write_json)
    # d) Prints the hardware statistics (stat)
    yosys_script = f"ghdl {files_str} -e {entity_name}; synth -top {entity_name}; write_json schematic.json; stat"
    
    command = [
        "yosys", 
        "-m", "ghdl", # We load the bridge plugin
        "-p", yosys_script # We pass the script
    ]
    
    try:
        # 4. Execute Yosys
        process = subprocess.run(
            command, 
            cwd=sim_dir, 
            check=True, 
            capture_output=True, 
            timeout=40 # The synthesis can take a bit longer than simulation
        )
        
        # 5. Execute NetlistSVG to draw the vector schema
        subprocess.run(
            ["netlistsvg", "schematic.json", "-o", "schematic.svg"],
            cwd=sim_dir,
            check=True,
            capture_output=True
        )
        
        # If it succeeds, capture the standard log (where the cell report is)
        log_output = process.stdout.decode()
        return True, log_output
        
    except subprocess.TimeoutExpired:
        return False, "Error: The synthesis took too long (Timeout)."
    except subprocess.CalledProcessError as e:
        # If it fails, capture the error for the GPT to know which code is not synthesizable
        error_msg = e.stderr.decode() if e.stderr else e.stdout.decode()
        return False, f"Yosys Synthesis Error:\n{error_msg}"
    except Exception as e:
        return False, f"System Error: {str(e)}"