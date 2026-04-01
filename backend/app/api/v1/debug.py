from fastapi import APIRouter
from app.connectors.glpi_mysql import GLPIMySQLConnector

router = APIRouter()

@router.get("/tables")
async def get_tables(q: str):
    conn = GLPIMySQLConnector('dtic')
    async with await conn.get_connection() as c:
        async with c.cursor() as cur:
            await cur.execute(f"SHOW TABLES LIKE '%{q}%'")
            res = await cur.fetchall()
            return {"tables": res}

@router.get("/columns")
async def get_columns(table: str):
    conn = GLPIMySQLConnector('dtic')
    async with await conn.get_connection() as c:
        async with c.cursor() as cur:
            await cur.execute(f"SHOW COLUMNS FROM {table}")
            res = await cur.fetchall()
            return {"columns": res}
