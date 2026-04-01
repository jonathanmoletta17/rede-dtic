from typing import Annotated, Optional, List, Dict, Any
from pydantic import BaseModel, Field, ConfigDict
from datetime import datetime

class DeepInventorySignal(BaseModel):
    """
    Extensible schema for deep asset inventory.
    Can carry any information about any device type.
    """
    model_config = ConfigDict(extra="allow")

    # Core identification
    primary_ip: str
    mac_address: Optional[str] = None
    hostname: Optional[str] = None
    
    # Classification
    device_type: str = "unknown" # workstation, notebook, server, switch, printer, tv, camera
    manufacturer: Optional[str] = None
    model: Optional[str] = None
    serial: Optional[str] = None
    
    # HW Specs
    cpu: Optional[str] = None
    ram_gb: Optional[float] = None
    storage_total_gb: Optional[float] = None
    
    # OS / Software
    os_name: Optional[str] = None
    os_version: Optional[str] = None
    
    # Deep Attributes (Per device type)
    # Switches: ports, vlans, uptime
    # Printers: toner_levels, paper_count, status
    # TVs: firmware, screen_resolution, uptime
    attributes: Dict[str, Any] = Field(default_factory=dict)
    
    # Components / Peripherals
    monitors: List[Dict[str, Any]] = Field(default_factory=list)
    interfaces: List[Dict[str, Any]] = Field(default_factory=list)
    software: List[Dict[str, Any]] = Field(default_factory=list)

    source: str
    tenant: Optional[str] = None
