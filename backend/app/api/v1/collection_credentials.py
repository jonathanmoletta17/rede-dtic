from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.fingerprint import CollectionCredentialCreate, CollectionCredentialOut
from app.services.collection_credentials_service import CollectionCredentialsService

router = APIRouter()


@router.get("", response_model=list[CollectionCredentialOut])
async def list_collection_credentials(
    protocol: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    rows = await CollectionCredentialsService.list_credentials(db, protocol=protocol)
    return [CollectionCredentialsService.serialize(item) for item in rows]


@router.post("", response_model=CollectionCredentialOut)
async def create_collection_credential(
    payload: CollectionCredentialCreate,
    db: AsyncSession = Depends(get_db),
):
    credential = await CollectionCredentialsService.create_credential(
        db,
        protocol=payload.protocol,
        label=payload.label,
        scope_type=payload.scope_type,
        scope_value=payload.scope_value,
        priority=payload.priority,
        is_active=payload.is_active,
        username=payload.username,
        domain=payload.domain,
        secret=payload.secret,
        secondary_secret=payload.secondary_secret,
        settings_json=payload.settings_json,
    )
    return CollectionCredentialsService.serialize(credential)


@router.delete("/{credential_id}", response_model=dict)
async def delete_collection_credential(
    credential_id: int,
    db: AsyncSession = Depends(get_db),
):
    deleted = await CollectionCredentialsService.delete_credential(db, credential_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Collection credential not found")
    return {"status": "deleted"}
