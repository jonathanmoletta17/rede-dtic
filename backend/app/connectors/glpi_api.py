import httpx
import logging
from typing import List, Optional
from datetime import datetime, timedelta
from app.config import settings
from app.connectors.glpi_schemas import GLPITicket

logger = logging.getLogger(__name__)

class GLPIRestConnector:
    def __init__(self, tenant: str):
        self.tenant = tenant.lower()
        if self.tenant == "dtic":
            self.api_url = settings.DTIC_GLPI_URL
            self.app_token = settings.DTIC_GLPI_APP_TOKEN
            self.user_token = settings.DTIC_GLPI_USER_TOKEN
        elif self.tenant == "sis":
            self.api_url = settings.SIS_GLPI_URL
            self.app_token = settings.SIS_GLPI_APP_TOKEN
            self.user_token = settings.SIS_GLPI_USER_TOKEN
        else:
            raise ValueError(f"Unknown GLPI tenant: {tenant}")
            
        self.session_token = None
        
    async def get_client(self) -> httpx.AsyncClient:
        headers = {
            "Content-Type": "application/json",
            "App-Token": self.app_token,
        }
        if self.session_token:
            headers["Session-Token"] = self.session_token
            
        return httpx.AsyncClient(base_url=self.api_url, headers=headers, timeout=30.0)

    async def init_session(self):
        async with await self.get_client() as client:
            headers = {"Authorization": f"user_token {self.user_token}"}
            # We don't send Session-Token here, but we pass the Auth header specifically
            res = await httpx.get(
                f"{self.api_url}/initSession", 
                headers={"Content-Type": "application/json", "App-Token": self.app_token, **headers},
                timeout=10.0
            )
            res.raise_for_status()
            data = res.json()
            self.session_token = data.get("session_token")
            logger.info(f"GLPI REST session initialized for tenant {self.tenant}")

    async def kill_session(self):
        if not self.session_token: return
        try:
            async with await self.get_client() as client:
                res = await client.get("/killSession")
                if res.is_success:
                    self.session_token = None
        except Exception as e:
            logger.warning(f"Failed to kill GLPI session for {self.tenant}: {e}")

    async def fetch_recent_tickets(self, minutes_ago: int = 15) -> List[GLPITicket]:
        if not self.session_token:
            await self.init_session()
            
        # Format for GLPI range: YYYY-MM-DD HH:MM:SS
        since = (datetime.utcnow() - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%d %H:%M:%S")
        
        async with await self.get_client() as client:
            # Note: The actual REST criteria query is more complex, 
            # we'll fetch items and query their tickets for simplicity in this connector if REST fails,
            # but GLPI Search API accepts criteria.
            # 
            # For simplicity & stability, we fetch the /Ticket endpoint with a range
            # query if supported, or just the top 200 orders by date_mod DESC.
            res = await client.get("/search/Ticket", params={
                "order": "DESC",
                "sort": "19", # date_mod usually
                "range": "0-200"
            })
            res.raise_for_status()
            data = res.json()
            
            # The Search API returns generic lists. To be accurate like the MySQL legacy backend,
            # we should parse fields.
            # We will return empty for the placeholder until we connect the MySQL part.
            logger.info(f"Fetched {len(data.get('data', []))} recent tickets via REST from {self.tenant}")
            
            # For now we'll stick to the MySQL bulk ingestion which is requested to happen every 15min.
            # Actually, the original script does ticket fetching in MySQL.
            return []
