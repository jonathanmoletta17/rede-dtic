import aiomysql
import logging
from typing import List, Dict, Any, AsyncGenerator
from app.config import settings

logger = logging.getLogger(__name__)

class GLPIMySQLConnector:
    def __init__(self, tenant: str):
        self.tenant = tenant.lower()
        if self.tenant == "dtic":
            self.host = settings.DB_HOST_DTIC
            self.port = settings.DB_PORT_DTIC
            self.user = settings.DB_USER_DTIC
            self.password = settings.DB_PASS_DTIC
            self.db = settings.DB_NAME_DTIC
        elif self.tenant == "sis":
            self.host = settings.DB_HOST_SIS
            self.port = settings.DB_PORT_SIS
            self.user = settings.DB_USER_SIS
            self.password = settings.DB_PASS_SIS
            self.db = settings.DB_NAME_SIS
        else:
            raise ValueError(f"Unknown GLPI tenant: {tenant}")

    async def get_connection(self):
        return await aiomysql.connect(
            host=self.host, port=self.port, user=self.user, 
            password=self.password, db=self.db,
            cursorclass=aiomysql.DictCursor,
            init_command="SET SESSION TRANSACTION READ ONLY"
        )

    async def fetch_entities(self) -> List[Dict[str, Any]]:
        query = "SELECT id, name, completename FROM glpi_entities"
        async with await self.get_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(query)
                return await cur.fetchall()

    async def fetch_locations(self) -> List[Dict[str, Any]]:
        query = "SELECT id, name, completename FROM glpi_locations"
        async with await self.get_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(query)
                return await cur.fetchall()

    async def fetch_agents(self) -> List[Dict[str, Any]]:
        query = """
            SELECT
                id,
                deviceid,
                name,
                agenttypes_id,
                last_contact,
                version,
                itemtype,
                items_id,
                useragent,
                tag,
                port,
                threads_networkdiscovery,
                threads_networkinventory,
                timeout_networkdiscovery,
                timeout_networkinventory
            FROM glpi_agents
            WHERE itemtype = 'Computer'
        """
        async with await self.get_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(query)
                return await cur.fetchall()
                
    async def fetch_users(self) -> List[Dict[str, Any]]:
        query = "SELECT id, name, realname, firstname, is_active, is_deleted FROM glpi_users"
        async with await self.get_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(query)
                return await cur.fetchall()

    async def fetch_computers(self) -> List[Dict[str, Any]]:
        # This matches the legacy query to get computers + OS + contact + entity
        async with await self.get_connection() as conn:
            async with conn.cursor() as cur:
                # First check if relations exist
                await cur.execute("SELECT COUNT(*) as c FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name = 'glpi_operatingsystems'")
                has_os_table = bool((await cur.fetchone()).get("c"))
                await cur.execute("SELECT COUNT(*) as c FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name = 'glpi_items_operatingsystems'")
                has_items_os_table = bool((await cur.fetchone()).get("c"))

                if has_os_table and has_items_os_table:
                    query = """
                        SELECT c.id, c.name, c.serial, c.entities_id, c.locations_id, c.states_id, c.contact, c.date_mod,
                               u.name as glpi_user, os.name as operating_system,
                               m.name as manufacturer, ct.name as device_type_name
                        FROM glpi_computers c
                        LEFT JOIN glpi_users u ON c.users_id = u.id
                        LEFT JOIN glpi_manufacturers m ON c.manufacturers_id = m.id
                        LEFT JOIN glpi_computertypes ct ON c.computertypes_id = ct.id
                        LEFT JOIN (
                            SELECT items_id, MAX(operatingsystems_id) AS operatingsystems_id
                            FROM glpi_items_operatingsystems
                            WHERE itemtype='Computer' AND is_deleted=0
                            GROUP BY items_id
                        ) ios ON ios.items_id = c.id
                        LEFT JOIN glpi_operatingsystems os ON os.id = ios.operatingsystems_id
                        WHERE c.is_deleted = 0
                    """
                else:
                    query = """
                        SELECT c.id, c.name, c.serial, c.entities_id, c.locations_id, c.states_id, c.contact, c.date_mod,
                               u.name as glpi_user, NULL as operating_system,
                               m.name as manufacturer, ct.name as device_type_name
                        FROM glpi_computers c
                        LEFT JOIN glpi_users u ON c.users_id = u.id
                        LEFT JOIN glpi_manufacturers m ON c.manufacturers_id = m.id
                        LEFT JOIN glpi_computertypes ct ON c.computertypes_id = ct.id
                        WHERE c.is_deleted = 0
                    """
                await cur.execute(query)
                computers = await cur.fetchall()
                
                # Enrichment: Disks
                await cur.execute("""
                    SELECT items_id, SUM(totalsize) as total, SUM(freesize) as free 
                    FROM glpi_items_disks 
                    WHERE itemtype='Computer' AND is_deleted=0 
                    GROUP BY items_id
                """)
                disks = {r['items_id']: (int(r['total']) if r['total'] else 0, int(r['free']) if r['free'] else 0) for r in await cur.fetchall()}

                # Enrichment: AVs
                await cur.execute("""
                    SELECT computers_id, name, is_active 
                    FROM glpi_computerantiviruses 
                    WHERE is_deleted=0
                """)
                avs = {}
                for r in await cur.fetchall():
                    if r['computers_id'] not in avs:
                        avs[r['computers_id']] = (r['name'], bool(r['is_active']))
                        
        # Merge enrichments to the main list
        for c in computers:
            c_id = c["id"]
            tot, free = disks.get(c_id, (None, None))
            c["storage_total"] = tot
            c["storage_free"] = free
            
            av_name, av_active = avs.get(c_id, (None, None))
            c["has_antivirus"] = av_name is not None
            c["antivirus_name"] = av_name
            c["antivirus_is_active"] = av_active or False
            
        return computers

    async def fetch_network_ports(self) -> List[Dict[str, Any]]:
        query = """
            SELECT
                c.id AS glpi_asset_id,
                np.id AS glpi_port_id,
                np.mac,
                np.name AS port_name,
                ip.id AS glpi_ip_id,
                ip.name AS ip_address,
                ip.version AS ip_version
            FROM glpi_computers c
            JOIN glpi_networkports np ON np.items_id = c.id AND np.itemtype = 'Computer'
            LEFT JOIN glpi_networknames nn ON nn.items_id = np.id AND nn.itemtype = 'NetworkPort'
            LEFT JOIN glpi_ipaddresses ip ON ip.items_id = nn.id AND ip.itemtype = 'NetworkName'
            WHERE c.is_deleted = 0 AND (np.mac IS NOT NULL OR ip.name IS NOT NULL)
        """
        async with await self.get_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(query)
                return await cur.fetchall()

    async def fetch_tickets(self, limit: int = 5000) -> List[Dict[str, Any]]:
        query = f"""
            SELECT id, name as title, status, priority, date as date_creation, date_mod, closedate as date_solved
            FROM glpi_tickets
            WHERE is_deleted = 0
            ORDER BY id DESC LIMIT {limit}
        """
        async with await self.get_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(query)
                tickets = await cur.fetchall()
                
                ticket_ids = [t['id'] for t in tickets]
                if not ticket_ids: return []
                
                # Fetch relationships
                format_strings = ','.join(['%s'] * len(ticket_ids))
                await cur.execute(f"SELECT items_id, tickets_id FROM glpi_items_tickets WHERE itemtype='Computer' AND tickets_id IN ({format_strings})", tuple(ticket_ids))
                items_tickets = await cur.fetchall()
                
                rel_map = {}
                for rel in items_tickets:
                    rel_map.setdefault(rel['tickets_id'], []).append(rel['items_id'])
                    
                for t in tickets:
                    t['asset_ids'] = rel_map.get(t['id'], [])
                    t['status'] = t.get('status', 1)
                    t['priority'] = t.get('priority', 3)
                    
        return tickets

    async def fetch_monitors(self) -> List[Dict[str, Any]]:
        """Fetch monitors linked to computers via glpi_computers_items."""
        query = """
            SELECT ci.computers_id AS glpi_asset_id,
                   m.id AS monitor_id, m.serial, m.name,
                   mfr.name AS manufacturer
            FROM glpi_computers_items ci
            JOIN glpi_monitors m ON m.id = ci.items_id AND ci.itemtype = 'Monitor'
            LEFT JOIN glpi_manufacturers mfr ON mfr.id = m.manufacturers_id
            WHERE m.is_deleted = 0
        """
        async with await self.get_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(query)
                return await cur.fetchall()

    async def fetch_softwares(self) -> List[Dict[str, Any]]:
        """Fetch installed software per computer via glpi_items_softwareversions."""
        query = """
            SELECT isv.items_id AS glpi_asset_id,
                   s.id AS software_id, s.name AS software_name,
                   sv.name AS version,
                   mfr.name AS publisher
            FROM glpi_items_softwareversions isv
            JOIN glpi_softwareversions sv ON sv.id = isv.softwareversions_id
            JOIN glpi_softwares s ON s.id = sv.softwares_id
            LEFT JOIN glpi_manufacturers mfr ON mfr.id = s.manufacturers_id
            WHERE isv.itemtype = 'Computer' AND isv.is_deleted = 0
              AND s.is_deleted = 0
        """
        async with await self.get_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(query)
                return await cur.fetchall()
