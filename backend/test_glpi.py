import asyncio
from app.connectors.glpi_mysql import GLPIMySQLConnector


async def run_manual_smoke_test():
    conn = GLPIMySQLConnector('dtic')
    async with await conn.get_connection() as c:
        async with c.cursor() as cur:
            await cur.execute("SHOW TABLES LIKE '%monitor%'")
            res = await cur.fetchall()
            print("MONITOR TABLES:", res)
            await cur.execute("SHOW TABLES LIKE '%software%'")
            res2 = await cur.fetchall()
            print("SOFTWARE TABLES:", res2)


if __name__ == "__main__":
    asyncio.run(run_manual_smoke_test())
