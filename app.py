"""
Main Application Controller (app.py).

This file is the entry point of the FastAPI application.
It orchestrates the simulation workflow by calling specialized modules:
1. GHDL Engine (compilation/simulation)
2. Yosys Engine (synthesis)
3. VCD Parser (data extraction)
4. MCP Handler (AI logic and routing)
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
from mcp_handler import mcp_router_asgi

# --- BACKGROUND TASKS ---
@asynccontextmanager
async def lifespan(_app: FastAPI):
    _ = _app  
    task = asyncio.create_task(cleanup_old_simulations())
    print("Garbage collection service started in the background.")
    yield 
    task.cancel()
    print("Garbage collection service stopped.")

app = FastAPI(
    title="HDL Sim Engine",
    version="3.0.0",
    lifespan=lifespan
)

mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("application/javascript", ".js")
app.mount("/static", StaticFiles(directory="static"), name="static")

# -------------------------------------- MOUNT MCP ROUTER ---------------------------------- #
app.mount("/mcp", mcp_router_asgi)

# ------------------------------------- SIMULATION ENDPOINT ---------------------------------- #
@app.post("/simulate")
def perform_simulation(req: SimulationRequest):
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
            return {
                "answer_text": f"Error: The session '{req.session_id}' has expired.",
                "simulation_data": None
            }
    else:       
        if not req.files or not req.entity_name:
            return {
                "answer_text": "Error internal: You must submit 'files' and 'entity_name'.",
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
    full_events = vcd_parser.vcd_to_json_events(vcd_full_path)
    if full_events is None:
        return {"answer_text": "Simulation finished but generated no readable events.", "simulation_data": None}

    # 3. DATABASE FILTERING
    full_events = vcd_parser.filter_and_query_events(
        full_events=full_events,
        signals_of_interest=req.signals_of_interest,
        time_start=req.time_start,
        time_end=req.time_end,
        time_snapshot=req.time_snapshot
    )

    # 4. URLs
    vcd_public_url = f"{BASE_URL}/static/simulations/{unique_id}/{vcd_filename}"
    viewer_url = f"{BASE_URL}/static/surfer/index.html?load={vcd_public_url}"

    # 5. PAGINATION LOGIC
    chunk_events, total_pages, has_more = vcd_parser.paginate_events(
        full_events=full_events, 
        target_page=page, 
        max_chars_per_page=10000 
    )
    total_events = len(full_events)
    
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
    
    download_url = f"{BASE_URL}/{OUTPUT_DIR}/{unique_id}/{vcd_filename}"
    msg_text = f"Simulation Results (Page {page + 1} of {total_pages})."
    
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
    if not req.files or not req.entity_name:
        return {"answer_text": "Internal error...", "simulation_data": None}
    unique_id = req.session_id if req.session_id else str(uuid.uuid4())
    success, log_output = yosys_engine.run_yosys_synthesis(req.files, req.entity_name, unique_id)
    if not success:
        return {"answer_text": f"Synthesis Failed.\n{log_output}", "simulation_data": None}
    svg_public_url = f"{BASE_URL}/{OUTPUT_DIR}/{unique_id}/schematic.svg"
    viewer_url = f"{BASE_URL}/static/schematic/index.html?load={svg_public_url}"
    return {
        "answer_text": f"Synthesis successful. Hardware Report:\n```text\n{log_output}\n```\n\n### [CLICK HERE TO OPEN THE INTERACTIVE SCHEMATIC]({viewer_url})",
        "simulation_data": None 
    }


# ------------------------------------- PRIVACY ENDPOINT ----------------------------------- #
@app.get("/privacy")
def privacy_policy():
    return {"privacy_policy": PRIVACY_POLICY_TEXT}