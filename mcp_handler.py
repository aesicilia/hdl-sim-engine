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
import mcp.types as types
from mcp.server import Server
from mcp.server.sse import SseServerTransport

# --- IMPORTS OF PERSONAL MODULES ---
from config import BASE_URL, OUTPUT_DIR
import ghdl_engine
import yosys_engine
import vcd_parser

mcp_server = Server("hdl-sim-engine")
transport = SseServerTransport("/mcp/messages")

# ------------------------------------- LOGIC FOR TOOLS ---------------------------------- #

async def simulate_vhdl(files: list[dict], entity_name: str, stop_time: str = "1000ns", session_id: str = None) -> str:
    if session_id and os.path.exists(os.path.join(OUTPUT_DIR, session_id, "simulation.vcd")):
        print(f"Reusing existing simulation: {session_id}")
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
    success, log_output = yosys_engine.run_yosys_synthesis(file_objs, entity_name, unique_id)
    if not success:
        return f"Synthesis Failed:\n{log_output}"
        
    viewer_url = f"{BASE_URL}/static/schematic/index.html?load={BASE_URL}/{OUTPUT_DIR}/{unique_id}/schematic.svg"
    return (f"Synthesis successful.\n\n"
            f"CRITICAL INSTRUCTION FOR AI: You MUST show this exact Markdown link to the user BEFORE the hardware report. "
            f"DO NOT modify the URL. Do NOT change '.svg' to '.json'. Copy it EXACTLY as is:\n"
            f"**[Open Interactive Schematic]({viewer_url})**\n\n"
            f"Hardware Report:\n{log_output}")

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
        # --- VCD SMART DB READER ---
        types.Tool(
            name="read_simulation_vcd",
            description="Queries the VCD database. Highly recommended to use filters to avoid reading useless clock ticks.",
            inputSchema={
                "type": "object",
                "properties": {
                    "session_id": { "type": "string" },
                    "page_index": { "type": "integer" },
                    "signals_of_interest": {
                        "type": "array",
                        "items": { "type": "string" },
                        "description": "Optional. Exact signal names to filter (e.g. ['clk', 'sample_out']). Ignores the rest."
                    },
                    "time_start": {
                        "type": "integer",
                        "description": "Optional. Start time in nanoseconds."
                    },
                    "time_end": {
                        "type": "integer",
                        "description": "Optional. End time in nanoseconds."
                    },
                    "time_snapshot": {
                        "type": "integer",
                        "description": "Optional. A specific time in nanoseconds to get the static state of all signals. If provided, other time filters are ignored."
                    }
                },
                "required": ["session_id"]
            }
        )
    ]

@mcp_server.call_tool()
async def handle_call_tool(name: str, arguments: dict | None) -> list[types.TextContent]:
    if arguments is None:
        arguments = {}
        
    if name == "simulate_vhdl":
        resultado = await simulate_vhdl(
            arguments.get("files", []), arguments.get("entity_name"), 
            arguments.get("stop_time", "1000ns"), arguments.get("session_id")
        )
        return [types.TextContent(type="text", text=str(resultado))]
        
    elif name == "synthesize_vhdl":
        resultado = await synthesize_vhdl(arguments.get("files", []), arguments.get("entity_name"))
        return [types.TextContent(type="text", text=str(resultado))]
        
    # --- VCD DB QUERY LOGIC ---
    elif name == "read_simulation_vcd":
        session_id = arguments.get("session_id")
        page_index = arguments.get("page_index", 0)
        
        if not session_id:
            return [types.TextContent(type="text", text="Error: Missing session_id.")]
            
        vcd_path = os.path.join(OUTPUT_DIR, session_id, "simulation.vcd")
        if not os.path.exists(vcd_path):
            return [types.TextContent(type="text", text=f"Error: VCD file not found.")]
            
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
            
        return [types.TextContent(type="text", text=response_text)]
            
    raise ValueError(f"Herramienta no reconocida: {name}")

# ------------------------------------- ASGI ROUTER ---------------------------------- #

async def mcp_router_asgi(scope, receive, send):
    if scope["type"] == "http":
        path = scope.get("path", "")
        method = scope.get("method", "")

        if method == "POST" and "messages" in path:
            await transport.handle_post_message(scope, receive, send)
            return

        if method == "GET" and "sse" in path:
            async with transport.connect_sse(scope, receive, send) as (read_stream, write_stream):
                await mcp_server.run(read_stream, write_stream, mcp_server.create_initialization_options())
            return

        await send({"type": "http.response.start", "status": 405, "headers": [(b"content-type", b"text/plain")]})
        await send({"type": "http.response.body", "body": b"Method Not Allowed"})
        return