import httpx
import asyncio
import random
import uuid

BASE_URL = "http://localhost:8099/api/v1/ingestion/deep"

DEVICE_TYPES = {
    "workstation": {"mfr": ["Dell", "HP", "Lenovo"], "os": "Windows 10 Pro"},
    "notebook": {"mfr": ["Apple", "Dell", "Lenovo"], "os": "Windows 11 / macOS"},
    "server": {"mfr": ["Supermicro", "Dell", "HP", "Cisco"], "os": "Linux / ESXi / WinServer"},
    "printer": {"mfr": ["HP", "Ricoh", "Brother", "Kyocera"], "os": "Embedded"},
    "voip": {"mfr": ["Cisco", "Yealink", "Polycom", "Avaya"], "os": "Linux Arm"},
    "camera": {"mfr": ["Hikvision", "Axis", "Dahua", "Bosch"], "os": "BusyBox"},
    "tv": {"mfr": ["Samsung", "LG", "Sony", "TCL"], "os": "SmartOS"},
    "switch": {"mfr": ["Aruba", "Cisco", "Juniper", "Extreme"], "os": "NetworkOS"},
    "access_point": {"mfr": ["Ubiquiti", "Aruba", "Mist"], "os": "Linux"}
}

async def ingest_one(client, semaphore, idx):
    async with semaphore:
        d_type = random.choice(list(DEVICE_TYPES.keys()))
        mfr = random.choice(DEVICE_TYPES[d_type]["mfr"])
        
        vlan = random.choice(range(10, 110, 10))
        third_octet = vlan + random.randint(0, 9)
        ip = f"10.72.{third_octet}.{random.randint(2, 254)}"
        mac = f"00:{random.randint(10,99):02x}:{random.randint(10,99):02x}:{random.randint(10,99):02x}:{random.randint(10,99):02x}:{random.randint(10,99):02x}".lower()
        hostname = f"{d_type[:3]}-{mfr[:3].lower()}-{idx:04d}"
        
        payload = {
            "primary_ip": ip,
            "mac_address": mac,
            "hostname": hostname,
            "device_type": d_type,
            "manufacturer": mfr,
            "model": f"Pro-{random.randint(100, 999)}",
            "serial": str(uuid.uuid4())[:12].upper(),
            "os_name": DEVICE_TYPES[d_type]["os"],
            "source": "enterprise_mass_sync",
            "tenant": "dtic",
            "attributes": {
                "vlan": vlan,
                "site": random.choice(["Matriz", "Filial-01", "DataCenter-A"]),
                "last_audit": "2026-03-30",
                "department": random.choice(["TI", "RH", "Financeiro", "Seguranca", "Operacoes"])
            }
        }
        
        try:
            await client.post(BASE_URL, json=payload, timeout=10.0)
            return True
        except:
            return False

async def main(target_count=1200):
    semaphore = asyncio.Semaphore(50) # 50 requisições simultâneas
    async with httpx.AsyncClient() as client:
        tasks = [ingest_one(client, semaphore, i) for i in range(target_count)]
        print(f"🚀 Iniciando ingestão concorrente de {target_count} ativos...")
        results = await asyncio.gather(*tasks)
        success_count = sum(1 for r in results if r)
        print(f"✅ Concluído! Sucesso: {success_count} / Falha: {target_count - success_count}")

if __name__ == "__main__":
    asyncio.run(main(1200))
