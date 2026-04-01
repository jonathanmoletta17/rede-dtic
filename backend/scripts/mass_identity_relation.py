import httpx
import asyncio
import random
from datetime import datetime, timezone

AUTH_URL = "http://localhost:8099/api/v1/ingestion/observations/auth"
ASSETS_URL = "http://localhost:8099/api/v1/assets?limit=1500"

USER_PATTERNS = [
    "ana.silva", "bruno.oliveira", "carlos.souza", "daniela.lima", "eduardo.costa",
    "fernanda.rocha", "gabriel.santos", "helena.ferreira", "igor.almeida", "julia.pereira",
    "kevin.martins", "larissa.barbosa", "marcos.melo", "natalia.cardoso", "otavio.nunes"
]

async def get_assets():
    async with httpx.AsyncClient() as client:
        response = await client.get(ASSETS_URL)
        return response.json()["items"]

async def create_logon(client, semaphore, user, asset):
    async with semaphore:
        payload = [{
            "source_type": "auth",
            "source_system": "ad_mass_load",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "username": user,
            "ip_address": asset["ip"],
            "hostname": asset["hostname"],
            "auth_event_type": "logon_success",
            "auth_method": "kerberos",
            "tenant": "dtic"
        }]
        try:
            await client.post(AUTH_URL, json=payload, timeout=10.0)
            return True
        except:
            return False

async def main():
    print("🔍 Buscando ativos para mapeamento de identidades...")
    assets = await get_assets()
    if not assets:
        print("❌ Nenhum ativo encontrado.")
        return

    print(f"🚀 Iniciando vinculação de {len(assets)} sessões de usuário...")
    semaphore = asyncio.Semaphore(50)
    async with httpx.AsyncClient() as client:
        tasks = []
        for i, asset in enumerate(assets):
            # Gera um username baseado no padrão + um sufixo para ter 500+ únicos
            user_base = random.choice(USER_PATTERNS)
            user = f"{user_base}.{i:03d}"
            tasks.append(create_logon(client, semaphore, user, asset))
        
        results = await asyncio.gather(*tasks)
        success_count = sum(1 for r in results if r)
        print(f"✅ Relacionamento concluído! Usuários vinculados a hosts: {success_count}")

if __name__ == "__main__":
    asyncio.run(main())
