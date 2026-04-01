from typing import Annotated, Optional
from pydantic import BaseModel, Field, ConfigDict
from datetime import datetime

class UserIdentitySignals(BaseModel):
    """
    Validated signals for user identification.
    Used to reconcile users from AD, LDAP, VPN, Proxy, and Flow logs.
    """
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    username: Optional[str] = None
    email: Optional[str] = None
    dn: Optional[str] = None
    display_name: Optional[str] = None
    ip_address: Optional[str] = None
    tenant: Optional[str] = None
    source: str = Field(default="unknown", description="Source of the signal (e.g., 'ad', 'ldap', 'vpn')")

    @property
    def normalized_username(self) -> Optional[str]:
        if not self.username:
            return None
        # Remove domain prefix/suffix if present
        name = self.username.split("\\")[-1].split("@")[0].lower()
        return name

class UserSessionUpdate(BaseModel):
    """
    Live session updates for real-time tracking.
    """
    username: str
    ip_address: str
    last_logon: Optional[datetime] = None
    status: str = "active" # active, locked, expired
    failed_attempts: int = 0
    lockout_at: Optional[datetime] = None
