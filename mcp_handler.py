"""
MCP Handler Module (mcp_handler.py).

This module isolates all Model Context Protocol (MCP) logic, including:
1. Server and Transport initialization.
2. Tool definitions and AI prompt engineering (Critical Instructions).
3. The unified ASGI router for SSE connections.
"""

import os
import uuid
import json
import logging
import time
import asyncio
import mcp.types as types
from mcp.server import Server
from mcp.server.sse import SseServerTransport

# --- IMPORTS OF PERSONAL MODULES ---
from config import BASE_URL, OUTPUT_DIR
import ghdl_engine
import yosys_engine
import vcd_parser

# --- LOGGING CONFIGURATION ---
logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(message)s")

mcp_server = Server("hdl-sim-engine")
transport = SseServerTransport("/mcp/messages")

# --- IDLE TIMEOUT STATE ---
LAST_ACTIVITY_TIME = time.time()
ACTIVE_SSE_TASKS = set()

def update_activity():
    global LAST_ACTIVITY_TIME
    LAST_ACTIVITY_TIME = time.time()

async def close_idle_connections():
    """Cancels all active SSE tasks to force disconnection and allow server hibernation."""
    if not ACTIVE_SSE_TASKS:
        return
    logging.info(f"[TIMEOUT] Closing {len(ACTIVE_SSE_TASKS)} active SSE connection(s) to save resources.")
    for task in list(ACTIVE_SSE_TASKS):
        task.cancel()

# ------------------------------------- LOGIC FOR TOOLS ---------------------------------- #

async def simulate_vhdl(files: list[dict], entity_name: str, stop_time: str = "1000ns", session_id: str = None) -> str:
    if session_id and os.path.exists(os.path.join(OUTPUT_DIR, session_id, "simulation.vcd")):
        logging.info(f"[CACHE] Reusing existing simulation for session: {session_id}")
        viewer_url = f"{BASE_URL}/static/surfer/index.html?load={BASE_URL}/static/simulations/{session_id}/simulation.vcd"
        return (f"Simulation reused from cache.\n\n"
                f"CRITICAL INSTRUCTION FOR AI: You MUST show this exact Markdown link to the user in your final response so they can open it:\n"
                f"**[Open Waveform Viewer (Surfer)]({viewer_url})**\n\n"
                f"Raw VCD resource: vcd://{session_id}/simulation.vcd")

    class SimpleFile:
        def __init__(self, name, content):
            self.name = name
            self.content = content
            
    file_objs = [SimpleFile(f["name"], f["content"]) for f in files]
    unique_id = session_id if session_id else str(uuid.uuid4())
    success, logs, _, vcd_filename = ghdl_engine.run_ghdl_simulation(file_objs, entity_name, unique_id, stop_time)
    
    if not success:
        return f"Simulation Failed:\n{logs}"
        
    viewer_url = f"{BASE_URL}/static/surfer/index.html?load={BASE_URL}/static/simulations/{unique_id}/{vcd_filename}"
    
    return (f"Simulation successful.\n\n"
            f"Logs:\n{logs}\n\n"
            f"CRITICAL INSTRUCTION FOR AI: You MUST show this exact Markdown link to the user in your final response so they can open it:\n"
            f"**[Open Waveform Viewer (Surfer)]({viewer_url})**\n\n"
            f"Raw VCD resource: vcd://{unique_id}/simulation.vcd")

async def synthesize_vhdl(files: list[dict], entity_name: str) -> str:
    class SimpleFile:
        def __init__(self, name, content):
            self.name = name
            self.content = content
            
    file_objs = [SimpleFile(f["name"], f["content"]) for f in files]
    unique_id = str(uuid.uuid4())
    logging.info(f"[SYNTHESIS] Generated hardware session UUID: {unique_id}")
    
    success, log_output = yosys_engine.run_yosys_synthesis(file_objs, entity_name, unique_id)
    if not success:
        return f"Synthesis Failed:\n{log_output}"
        
    viewer_url = f"{BASE_URL}/static/schematic/index.html?load={BASE_URL}/{OUTPUT_DIR}/{unique_id}/schematic.svg"
    return (f"Synthesis successful.\n\n"
            f"CRITICAL INSTRUCTION FOR AI: You MUST show this exact Markdown link to the user BEFORE the hardware report. "
            f"DO NOT modify the URL. Do NOT change '.svg' to '.json'. Copy it EXACTLY as is:\n"
            f"**[Open Interactive Schematic]({viewer_url})**\n\n"
            f"Hardware Report:\n{log_output}")

async def check_syntax(files: list[dict]) -> str:
    class SimpleFile:
        def __init__(self, name, content):
            self.name = name
            self.content = content
            
    file_objs = [SimpleFile(f["name"], f["content"]) for f in files]
    unique_id = str(uuid.uuid4())
    success, logs = ghdl_engine.check_syntax_vhdl(file_objs, unique_id)
    
    if not success:
        return f"Syntax Check Failed:\n{logs}"
    return "Syntax Check Passed: No errors found."

# ------------------------------------- MCP LOW LEVEL REGISTRATION ---------------------------------- #

@mcp_server.list_tools()
async def handle_list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="simulate_vhdl",
            description="Compiles and simulates VHDL code. Use this to verify logic and generate waveforms.",
            inputSchema={
                "type": "object",
                "properties": {
                    "files": { "type": "array", "items": {"type": "object"} },
                    "entity_name": { "type": "string" },
                    "stop_time": { "type": "string", "description": "Simulation time (e.g. 300us)" },
                    "session_id": { "type": "string" }
                },
                "required": ["files", "entity_name"]
            }
        ),
        types.Tool(
            name="synthesize_vhdl",
            description="Synthesizes VHDL code using Yosys.",
            inputSchema={
                "type": "object",
                "properties": {
                    "files": { "type": "array", "items": {"type": "object"} },
                    "entity_name": {"type": "string"}
                },
                "required": ["files", "entity_name"]
            }
        ),
        types.Tool(
            name="check_syntax",
            description="Performs a fast VHDL syntax check using ghdl -s. Always use this to catch typos before running full simulations.",
            inputSchema={
                "type": "object",
                "properties": {
                    "files": { "type": "array", "items": {"type": "object"} }
                },
                "required": ["files"]
            }
        ),
        types.Tool(
            name="read_simulation_vcd",
            description="Queries the VCD database. Highly recommended to use filters to avoid reading useless clock ticks.",
            inputSchema={
                "type": "object",
                "properties": {
                    "session_id": { "type": "string" },
                    "page_index": { "type": "integer" },
                    "signals_of_interest": { "type": "array", "items": { "type": "string" } },
                    "time_start": { "type": "integer" },
                    "time_end": { "type": "integer" },
                    "time_snapshot": { "type": "integer" }
                },
                "required": ["session_id"]
            }
        )
    ]

@mcp_server.call_tool()
async def handle_call_tool(name: str, arguments: dict | None) -> list[types.TextContent]:
    update_activity() # <-- Reinicia el reloj porque ha habido actividad útil
    
    if arguments is None:
        arguments = {}
        
    session = arguments.get("session_id", "NO_SESSION_ID")
    
    # --- ENRICHED TOOL EXECUTION LOG ---
    if name in ["simulate_vhdl", "synthesize_vhdl"]:
        entity = arguments.get("entity_name", "UNKNOWN")
        num_files = len(arguments.get("files", []))
        logging.info(f"[MCP TOOL EXECUTION] Started Tool: '{name}' | Session: {session} | Entity: '{entity}' ({num_files} files)")
    else:
        logging.info(f"[MCP TOOL EXECUTION] Started Tool: '{name}' | Session: {session}")
    # -----------------------------------
    
    if name == "simulate_vhdl":
        resultado = await simulate_vhdl(
            arguments.get("files", []), arguments.get("entity_name"),
            arguments.get("stop_time", "1000ns"), arguments.get("session_id")
        )
        status = "FAILED" if "Simulation Failed" in resultado else "SUCCESS"
        logging.info(f"[MCP TOOL RESULT] Tool: '{name}' | Status: {status}")
        return [types.TextContent(type="text", text=str(resultado))]
        
    elif name == "synthesize_vhdl":
        resultado = await synthesize_vhdl(arguments.get("files", []), arguments.get("entity_name"))
        status = "FAILED" if "Synthesis Failed" in resultado else "SUCCESS"
        logging.info(f"[MCP TOOL RESULT] Tool: '{name}' | Status: {status}")
        return [types.TextContent(type="text", text=str(resultado))]
        
    elif name == "check_syntax":
        resultado = await check_syntax(arguments.get("files", []))
        status = "FAILED" if "Check Failed" in resultado else "SUCCESS"
        logging.info(f"[MCP TOOL RESULT] Tool: '{name}' | Status: {status}")
        return [types.TextContent(type="text", text=str(resultado))]
        
    elif name == "read_simulation_vcd":
        session_id = arguments.get("session_id")
        page_index = arguments.get("page_index", 0)
        
        # --- EXTRACT FILTERS FOR LOGGING ---
        filters_used = []
        if arguments.get("signals_of_interest"):
            filters_used.append(f"signals={arguments.get('signals_of_interest')}")
        if arguments.get("time_start") is not None:
            filters_used.append(f"t_start={arguments.get('time_start')}")
        if arguments.get("time_end") is not None:
            filters_used.append(f"t_end={arguments.get('time_end')}")
        if arguments.get("time_snapshot") is not None:
            filters_used.append(f"t_snap={arguments.get('time_snapshot')}")
            
        filter_str = f" | Filters: [{', '.join(filters_used)}]" if filters_used else " | Filters: [None (Full Dump)]"
        logging.info(f"[VCD QUERY] Reading page {page_index} for session: {session_id}{filter_str}")
        # -----------------------------------
        
        if not session_id:
            return [types.TextContent(type="text", text="Error: Missing session_id.")]
            
        vcd_path = os.path.join(OUTPUT_DIR, session_id, "simulation.vcd")
        if not os.path.exists(vcd_path):
            return [types.TextContent(type="text", text="Error: VCD file not found.")]
            
        full_events = vcd_parser.vcd_to_json_events(vcd_path)
        if full_events is None:
             return [types.TextContent(type="text", text="Error: Simulation finished but generated no readable events.")]
             
        # APPLY DB FILTERS
        full_events = vcd_parser.filter_and_query_events(
            full_events=full_events,
            signals_of_interest=arguments.get("signals_of_interest"),
            time_start=arguments.get("time_start"),
            time_end=arguments.get("time_end"),
            time_snapshot=arguments.get("time_snapshot")
        )
             
        chunk_events, total_pages, has_more = vcd_parser.paginate_events(
            full_events=full_events, target_page=page_index, max_chars_per_page=15000
        )
        events_json = json.dumps(chunk_events, indent=2)
        
        response_text = f"--- VCD Database Results (Page {page_index + 1} of {total_pages}) ---\n"
        response_text += f"Time Unit: nanoseconds\nEvents:\n{events_json}\n"
        
        if has_more:
            response_text += f"\nWARNING: Data is incomplete. Call again with 'page_index': {page_index + 1}."
        else:
            response_text += "\n--- End of Query ---"
            
        logging.info(f"[MCP TOOL RESULT] Tool: '{name}' | Status: SUCCESS")
        return [types.TextContent(type="text", text=response_text)]
            
    raise ValueError(f"Not recognized tool: {name}")

# ------------------------------------- ASGI ROUTER ---------------------------------- #

async def mcp_router_asgi(scope, receive, send):
    if scope["type"] == "http":
        path = scope.get("path", "")
        method = scope.get("method", "")

        if method == "POST" and "messages" in path:
            await transport.handle_post_message(scope, receive, send)
            return

        if method == "GET" and "sse" in path:
            update_activity() # <-- También reinicia al conectarse por primera vez
            client = scope.get("client", ("Unknown_IP", 0))
            logging.info(f"[MCP CONNECTION] New SSE stream opened for client: {client[0]}:{client[1]}")
            
            current_task = asyncio.current_task()
            ACTIVE_SSE_TASKS.add(current_task)
            
            try:
                async with transport.connect_sse(scope, receive, send) as (read_stream, write_stream):
                    await mcp_server.run(read_stream, write_stream, mcp_server.create_initialization_options())
            except asyncio.CancelledError:
                # Si nosotros forzamos la cancelación, la capturamos limpiamente y cerramos el túnel
                logging.info(f"[MCP CONNECTION] SSE stream force-closed by server timeout for: {client[0]}:{client[1]}")
                raise
            finally:
                ACTIVE_SSE_TASKS.discard(current_task)
            return

        await send({"type": "http.response.start", "status": 405, "headers": [(b"content-type", b"text/plain")]})
        await send({"type": "http.response.body", "body": b"Method Not Allowed"})
        return