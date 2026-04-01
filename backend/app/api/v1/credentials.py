"""
Credentials API — CRUD for scan credentials (SNMP/WMI/SSH).

GAP 4 FIX: Password enters via POST, gets encrypted with Fernet, stored as ciphertext.
           Password NEVER exits via any API endpoint — only internal workers read it.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models.scan import Credential
from app.schemas.scan import CredentialCreate, CredentialOut
from app.security import encrypt_password

router = APIRouter()


@router.get("", response_model=list[CredentialOut])
async def list_credentials(db: AsyncSession = Depends(get_db)):
    """List all credentials. Passwords are NEVER included in the response."""
    result = await db.execute(select(Credential).order_by(Credential.created_at.desc()))
    return result.scalars().all()


@router.post("", response_model=CredentialOut)
async def create_credential(payload: CredentialCreate, db: AsyncSession = Depends(get_db)):
    """Create a credential. The password is encrypted with Fernet before storage."""
    cred = Credential(
        label=payload.label,
        username=payload.username,
        password_encrypted=encrypt_password(payload.password),
        domain=payload.domain,
        cred_type=payload.cred_type,
        subnet_mapping=payload.subnet_mapping,
    )
    db.add(cred)
    await db.commit()
    await db.refresh(cred)
    return cred


@router.delete("/{cred_id}", response_model=dict)
async def delete_credential(cred_id: int, db: AsyncSession = Depends(get_db)):
    cred = (await db.execute(select(Credential).where(Credential.id == cred_id))).scalar_one_or_none()
    if not cred:
        raise HTTPException(status_code=404, detail="Credential not found")
    await db.delete(cred)
    await db.commit()
    return {"status": "deleted"}
