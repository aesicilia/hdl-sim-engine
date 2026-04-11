"""
Data Models Module (schemas.py).

This file defines the Pydantic models used for request validation
and data structuring, ensuring strict typing for the API inputs.
"""
from pydantic import BaseModel
from typing import Optional, List

# --- REQUEST MODEL ---
class VHDL_File(BaseModel):
    name: str
    content: str

class SimulationRequest(BaseModel):
    entity_name: Optional[str] = None        # Name of the top-level entity to simulate
    stop_time: str = "1us"                   # Default stop time for simulation
    page_index: int = 0                      # Page index for pagination (0-based)
    session_id: Optional[str] = None         # Simulation identifier
    files: Optional[List[VHDL_File]] = None  # List of VHDL files (packages, entities, architectures)
    
    # --- DATABASE QUERY FILTERS ---
    signals_of_interest: Optional[List[str]] = None
    time_start: Optional[int] = None
    time_end: Optional[int] = None
    time_snapshot: Optional[int] = None