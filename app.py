"""
Main Application Controller (app.py).

This file is the entry point of the FastAPI application.
It orchestrates the simulation workflow by calling specialized modules:
1. GHDL Engine (compilation/simulation)
2. Yosys Engine (synthesis)
3. VCD Parser (data extraction)
4. MCP Handler (AI logic and routing)
"""
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
import uuid
import json
import mimetypes
from contextlib import asynccontextmanager
import asyncio
import os
import logging
import time

# --- LOGGING CONFIGURATION ---
logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(message)s")

# --- IMPORTS OF PERSONAL MODULES ---
from config import BASE_URL, OUTPUT_DIR
from schemas import SimulationRequest
import ghdl_engine
import vcd_parser
from privacy_text import PRIVACY_POLICY_TEXT
from garbage_collector import cleanup_old_simulations
import yosys_engine
import mcp_handler # Importamos el módulo para acceder a sus variables globales mutables
from mcp_handler import mcp_router_asgi

# --- BACKGROUND TASKS ---
async def idle_timeout_watcher():
    """Monitors server activity and cuts SSE connections to allow Fly.io to hibernate."""
    IDLE_TIMEOUT_SECONDS = 15 * 60  # <-- 15 minutes without use, it shuts down.
    while True:
        await asyncio.sleep(30)  # Checks every 30 seconds
        idle_time = time.time() - mcp_handler.LAST_ACTIVITY_TIME
        
        if idle_time > IDLE_TIMEOUT_SECONDS:
            if mcp_handler.ACTIVE_SSE_TASKS:
                logging.info(f"[IDLE WATCHER] Server inactive for {idle_time/60:.1f} minutes. Triggering global disconnect.")
                await mcp_handler.close_idle_connections()
                mcp_handler.update_activity() # Resets the clock to avoid continuously cutting idle connections
@asynccontextmanager
async def lifespan(_app: FastAPI):
    _ = _app  
    gc_task = asyncio.create_task(cleanup_old_simulations())
    timeout_task = asyncio.create_task(idle_timeout_watcher())
    logging.info("Garbage collection and Idle Timeout services started in the background.")
    yield 
    gc_task.cancel()
    timeout_task.cancel()
    logging.info("Background services stopped.")

app = FastAPI(
    title="HDL Sim Engine",
    version="3.0.0",
    lifespan=lifespan
)

# -------------------------------------- VIEWER LOGGING MIDDLEWARE ------------------------- #
@app.middleware("http")
async def log_viewer_requests(request: Request, call_next):
    path = request.url.path
    
    if path.startswith("/static/surfer/index.html"):
        load_param = request.query_params.get("load", "")
        session = load_param.split("/")[-2] if "/" in load_param else "Unknown"
        logging.info(f"[WEB VIEWER] User opened Waveform Viewer (Surfer) | Session: {session}")
        
    elif path.startswith("/static/schematic/index.html"):
        load_param = request.query_params.get("load", "")
        session = load_param.split("/")[-2] if "/" in load_param else "Unknown"
        logging.info(f"[WEB VIEWER] User opened Schematic Viewer (Yosys) | Session: {session}")

    response = await call_next(request)
    return response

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
            logging.info(f"[HTTP REST] Reusing existing simulation: {unique_id}")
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
        logging.info(f"[HTTP REST] Running new GPT simulation: {unique_id}")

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

# ------------------------------------- SYNTAX CHECK ENDPOINT -------------------------------- #
@app.post("/check_syntax")
def perform_syntax_check(req: SimulationRequest):
    """
    Receives VHDL code and performs a fast syntax check without simulating.
    """
    if not req.files:
        return {
            "answer_text": "Error: You must submit 'files' to check syntax.",
            "simulation_data": None
        }
        
    unique_id = str(uuid.uuid4())
    success, logs = ghdl_engine.check_syntax_vhdl(req.files, unique_id)
    logging.info(f"[HTTP REST] Running new GPT syntax check: {unique_id}")
    
    if not success:
        return {
            "answer_text": f"Syntax Check Failed. Please fix the errors:\n{logs}",
            "simulation_data": None
        }
        
    return {
        "answer_text": logs,
        "simulation_data": None
    }

# ------------------------------------- SYNTHESIS ENDPOINT ----------------------------------- #
@app.post("/synthesize")
def perform_synthesis(req: SimulationRequest):
    if not req.files or not req.entity_name:
        return {"answer_text": "Internal error...", "simulation_data": None}
    unique_id = req.session_id if req.session_id else str(uuid.uuid4())
    success, log_output = yosys_engine.run_yosys_synthesis(req.files, req.entity_name, unique_id)
    logging.info(f"[HTTP REST] Running new GPT synthesis: {unique_id}")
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