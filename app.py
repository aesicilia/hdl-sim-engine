"""
Main Application Controller (app.py).

This file is the entry point of the FastAPI application.
It orchestrates the simulation workflow by calling specialized modules:
1. GHDL Engine (compilation/simulation)
2. VCD Parser (data extraction)
3. Waveform Manager (interactive viewer)
"""
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
import uuid
import json
import mimetypes
from contextlib import asynccontextmanager
import asyncio
import os

# --- IMPORTS OF PERSONAL MODULES ---
from config import BASE_URL, OUTPUT_DIR
from schemas import SimulationRequest
import ghdl_engine
import vcd_parser
from privacy_text import PRIVACY_POLICY_TEXT
from garbage_collector import cleanup_old_simulations
import yosys_engine

# --- BACKGROUND TASKS ---
# Start the garbage collector as a background task when the application starts
@asynccontextmanager
async def lifespan(_app: FastAPI):
    _ = _app  # Dummy assignment to silence the strict linter
    # --- STARTUP CODE ---
    # Launch the garbage collector as a background task
    task = asyncio.create_task(cleanup_old_simulations())
    print("Garbage collection service started in the background.")
    
    yield # This is where FastAPI keeps running and serving requests
    
    # --- SHUTDOWN CODE ---
    # When the server shuts down, cleanly cancel the task
    task.cancel()
    print("Garbage collection service stopped.")

# --- APP INSTANTIATION ---
# Create the FastAPI instance ONCE, injecting the title, version, and lifespan
app = FastAPI(
    title="HDL Sim Engine",
    version="3.0.0",
    lifespan=lifespan
)

# --- MIME TYPES CONFIGURATION ---
# Essential to ensure that the browser accepts Rust (Surfer) binary files
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("application/javascript", ".js")

# --- STATIC FILES ---
# Mount the 'static' directory. This now serves BOTH:
# 1. The interactive viewer (/static/surfer)
# 2. The simulation results (/static/simulations)
app.mount("/static", StaticFiles(directory="static"), name="static")


# ------------------------------------- MIME TYPES CONFIGURATION ---------------------------------- #
@app.post("/simulate")
def perform_simulation(req: SimulationRequest):
    """
    Receives code, runs GHDL, parses output, and returns a URL to the interactive viewer.
    """
    
    page = req.page_index
    vcd_filename = "simulation.vcd"

    # 1. ROUTING LOGIC
    if req.session_id:
        if os.path.exists(os.path.join(OUTPUT_DIR, req.session_id, vcd_filename)):
            unique_id = req.session_id
            vcd_full_path = os.path.join(OUTPUT_DIR, unique_id, vcd_filename)
            success = True  
            print(f"Reusing existing simulation: {unique_id}")
        else:
            # THE ID EXISTS BUT THE FOLDER DOES NOT: The server restarted or the Garbage Collector acted
            print(f"[WARNING] Session requested expired or deleted: {req.session_id}")
            return {
                "answer_text": f"Error: The session '{req.session_id}' has expired (server cleanup or restart). To retrieve page {page}, you must initiate a new request by resubmitting the 'files' and 'entity_name' so the server can recompile the code.",
                "simulation_data": None
            }
    else:
        # THIS IS A NEW REQUEST (No session_id)        
        if not req.files or not req.entity_name:
            return {
                "answer_text": "Error internal: To initiate a new simulation, you must submit 'files' and 'entity_name'.",
                "simulation_data": None
            }
            
        unique_id = str(uuid.uuid4())
        success, logs, vcd_full_path, vcd_filename = ghdl_engine.run_ghdl_simulation(
            req.files, req.entity_name, unique_id, req.stop_time
        )
        print(f"Running new simulation: {unique_id}")

    if not success:
        return {
            "answer_text": f"Compilation/Simulation Failed:\n{logs}",
            "simulation_data": None
        }

    # 2. Parse VCD
    # We still parse events to provide the text summary/chat context if needed
    full_events = vcd_parser.vcd_to_json_events(vcd_full_path)
    
    if full_events is None:
        return {
            "answer_text": "Simulation finished but generated no readable events.",
            "simulation_data": None
        }

    # 3. GENERATE INTERACTIVE VIEWER URL
    # Access to the full simulation is guaranteed regardless of pagination

    # Construct the public URL for the VCD file
    vcd_public_url = f"{BASE_URL}/static/simulations/{unique_id}/{vcd_filename}"
    
    # Construct the URL for the Surfer Viewer with the 'load' parameter
    viewer_url = f"{BASE_URL}/static/surfer/index.html?load={vcd_public_url}"

# 4. PAGINATION LOGIC (DYNAMIC PAYLOAD-AWARE)
    chunk_events, total_pages, has_more = vcd_parser.paginate_events(
        full_events=full_events, 
        target_page=page, 
        max_chars_per_page=10000 # We can adjust this limit based on the average tokens per character to ensure we stay within the token limits of the model. This is a more flexible approach than a fixed number of events per page.
    )
    total_events = len(full_events)
    
    # 5. Construct Payload (With Viewer URL)
    events_lines = ",\n    ".join([json.dumps(e, separators=(',', ':')) for e in chunk_events])
    has_more_str = "true" if has_more else "false"    
  
    full_json_text = f"""{{
    "pagination_info": {{
        "session_id": "{unique_id}",
        "current_page": {page},
        "total_pages": {total_pages},
        "total_events": {total_events},
        "has_more": {has_more_str}
    }},
    "time_unit": "nanoseconds",
    "format_guide": "Keys: 't'=time, 's'=signal, 'v'=value",
    "image_url": "{viewer_url}",
    "events": [
        {events_lines}
    ]
    }}"""
    
    # 6. Construct URL and Message
    download_url = f"{BASE_URL}/{OUTPUT_DIR}/{unique_id}/{vcd_filename}"
    
    msg_text = f"Simulation Results (Page {page + 1} of {total_pages})."
    
    # Add Viewer Link for the GPT/User (Always visible)
    if viewer_url:
        msg_text += f" **[CLICK HERE TO OPEN INTERACTIVE VIEWER]({viewer_url})** "
        
    msg_text += f"Full VCD: {download_url}"
    
    if has_more:
        msg_text += f" WARNING: Data is incomplete. Please call again with 'page_index': {page + 1}."
    else:
        msg_text += " Data transmission complete."

    return {
        "answer_text": msg_text,
        "simulation_data": full_json_text
    }


# ------------------------------------- SYNTHESIS ENDPOINT ----------------------------------- #
@app.post("/synthesize")
def perform_synthesis(req: SimulationRequest):
    """
    Receives VHDL code, runs Yosys synthesis, and returns the hardware statistics.
    """
    # 1. Input validation
    if not req.files or not req.entity_name:
        return {
            "answer_text": "Internal error: To initiate synthesis, you must submit 'files' and 'entity_name' (ensure Testbench is NOT included).",
            "simulation_data": None
        }

    # 2. UUID Assignment (We reuse the simulation file, if one exists, to group files)
    unique_id = req.session_id if req.session_id else str(uuid.uuid4())
    print(f"Executing Yosys synthesis: {unique_id}")

    # 3. Call to the Yosys engine
    success, log_output = yosys_engine.run_yosys_synthesis(
        req.files, req.entity_name, unique_id
    )

    # 4. Process the result
    if not success:
        return {
            "answer_text": f"Synthesis Failed. Your code might be simulable but not synthesizable:\n{log_output}",
            "simulation_data": None
        }

    # 5. Successful response for the GPT
    return {
        "answer_text": f"Synthesis successful. Hardware Report for '{req.entity_name}':\n```text\n{log_output}\n```",
        "simulation_data": None 
    }

# ------------------------------------- PRIVACY POLICY ENDPOINT ----------------------------------- #
@app.get("/privacy")
def privacy_policy():
    return {
        "privacy_policy": PRIVACY_POLICY_TEXT
    }