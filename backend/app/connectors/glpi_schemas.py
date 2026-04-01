from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime

class GLPIEntity(BaseModel):
    id: int
    name: str
    completename: Optional[str] = None

class GLPILocation(BaseModel):
    id: int
    name: str
    completename: Optional[str] = None

class GLPIComputer(BaseModel):
    id: int
    name: Optional[str] = None
    serial: Optional[str] = None
    entities_id: Optional[int] = None
    locations_id: Optional[int] = None
    states_id: Optional[int] = None
    contact: Optional[str] = None
    date_mod: Optional[datetime] = None
    glpi_user: Optional[str] = None
    operating_system: Optional[str] = None
    storage_total: Optional[int] = None
    storage_free: Optional[int] = None
    has_antivirus: bool = False
    antivirus_name: Optional[str] = None
    antivirus_is_active: bool = False

class GLPINetworkPort(BaseModel):
    glpi_asset_id: int
    mac: str
    ip_address: Optional[str] = None
    port_name: Optional[str] = None

class GLPIUser(BaseModel):
    id: int
    name: str
    realname: Optional[str] = None
    firstname: Optional[str] = None
    is_active: bool = True
    is_deleted: bool = False
    
    @property
    def full_name(self) -> str:
        parts = []
        if self.firstname: parts.append(self.firstname)
        if self.realname: parts.append(self.realname)
        return " ".join(parts) if parts else self.name

class GLPITicket(BaseModel):
    id: int
    name: str = Field(..., alias="title")
    status: int
    priority: int
    date_creation: Optional[datetime] = Field(None, alias="date")
    date_solved: Optional[datetime] = Field(None, alias="closedate")
    date_mod: Optional[datetime] = None
    asset_ids: List[int] = Field(default_factory=list)
