import httpx
import asyncio
from datetime import datetime, timezone

DEEP_URL = "http://localhost:8099/api/v1/ingestion/deep"
AUTH_URL = "http://localhost:8099/api/v1/ingestion/observations/auth"

async def main():
    async with httpx.AsyncClient() as client:
        print("🚨 Simulando Cenários de Risco Crítico...")

        # 1. 50 Notebooks SEM BitLocker
        for i in range(50):
            payload = {
                "primary_ip": f"10.72.200.{i+1}",
                "hostname": f"nb-vulnerable-{i:03d}",
                "device_type": "notebook",
                "source": "security_audit",
                "attributes": {"bitlocker_enabled": False, "battery_health": "85%"}
            }
            await client.post(DEEP_URL, json=payload)
        print("✅ 50 Notebooks vulneráveis ingeridos.")

        # 2. 20 Servidores com RAID Degradado
        for i in range(20):
            payload = {
                "primary_ip": f"10.72.210.{i+1}",
                "hostname": f"srv-critical-{i:03d}",
                "device_type": "server",
                "source": "hw_monitor",
                "attributes": {"raid_status": "degraded", "cpu_cores": 64}
            }
            await client.post(DEEP_URL, json=payload)
        print("✅ 20 Servidores com falha de hardware ingeridos.")

        # 3. 10 Bloqueios de Conta
        for i in range(10):
            payload = [{
                "source_type": "auth",
                "source_system": "ad_security",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "username": f"user.compromised.{i:03d}",
                "auth_event_type": "account_locked",
                "reason": "Brute force detected",
                "tenant": "dtic"
            }]
            await client.post(AUTH_URL, json=payload)
        print("✅ 10 Identidades bloqueadas (Risco 100) ingeridas.")

if __name__ == "__main__":
    asyncio.run(main())
