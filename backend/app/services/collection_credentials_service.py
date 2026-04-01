from __future__ import annotations

import ipaddress
import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset
from app.models.fingerprint import CollectionCredential
from app.models.scan import Credential
from app.security import decrypt_password, encrypt_password


def _normalize_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


class CollectionCredentialsService:
    @staticmethod
    async def sync_legacy_credentials(db: AsyncSession) -> int:
        rows = (
            await db.execute(
                select(Credential).where(Credential.cred_type.in_(("windows", "snmp_v2", "snmp_v3")))
            )
        ).scalars().all()
        created = 0
        for row in rows:
            existing = (
                await db.execute(
                    select(CollectionCredential.id).where(CollectionCredential.legacy_credential_id == row.id)
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue

            protocol = "wmi" if row.cred_type == "windows" else "snmp"
            settings_json: dict[str, Any] = {"legacy_cred_type": row.cred_type}
            if row.subnet_mapping:
                settings_json["legacy_subnet_mapping"] = row.subnet_mapping
            if row.cred_type == "snmp_v2":
                settings_json["snmp_version"] = "2c"
            elif row.cred_type == "snmp_v3":
                settings_json["snmp_version"] = "3"

            stmt = insert(CollectionCredential).values(
                protocol=protocol,
                label=row.label or f"legacy-{row.id}",
                is_active=True,
                priority=100,
                scope_type="global",
                scope_value=None,
                username=row.username,
                domain=row.domain,
                secret_encrypted=row.password_encrypted,
                settings_json=settings_json,
                legacy_credential_id=row.id,
            )
            await db.execute(stmt)
            created += 1

        if created:
            await db.commit()
        return created

    @staticmethod
    async def list_credentials(db: AsyncSession, *, protocol: str | None = None) -> list[CollectionCredential]:
        await CollectionCredentialsService.sync_legacy_credentials(db)
        query = select(CollectionCredential).order_by(
            CollectionCredential.protocol.asc(),
            CollectionCredential.priority.asc(),
            CollectionCredential.created_at.desc(),
        )
        if protocol:
            query = query.where(CollectionCredential.protocol == protocol)
        return (await db.execute(query)).scalars().all()

    @staticmethod
    def serialize(credential: CollectionCredential) -> dict[str, Any]:
        settings = credential.settings_json or {}
        return {
            "id": credential.id,
            "protocol": credential.protocol,
            "label": credential.label,
            "is_active": bool(credential.is_active),
            "priority": int(credential.priority or 0),
            "scope_type": credential.scope_type,
            "scope_value": credential.scope_value,
            "username": credential.username,
            "domain": credential.domain,
            "settings_json": settings,
            "has_secret": bool(credential.secret_encrypted),
            "has_secondary_secret": bool(credential.secondary_secret_encrypted),
            "legacy_credential_id": credential.legacy_credential_id,
            "created_at": credential.created_at,
            "updated_at": credential.updated_at,
        }

    @staticmethod
    async def create_credential(
        db: AsyncSession,
        *,
        protocol: str,
        label: str,
        scope_type: str = "global",
        scope_value: str | None = None,
        priority: int = 100,
        is_active: bool = True,
        username: str | None = None,
        domain: str | None = None,
        secret: str | None = None,
        secondary_secret: str | None = None,
        settings_json: dict[str, Any] | None = None,
    ) -> CollectionCredential:
        credential = CollectionCredential(
            protocol=protocol,
            label=label,
            scope_type=scope_type,
            scope_value=scope_value,
            priority=priority,
            is_active=is_active,
            username=username,
            domain=domain,
            secret_encrypted=encrypt_password(secret) if secret else None,
            secondary_secret_encrypted=encrypt_password(secondary_secret) if secondary_secret else None,
            settings_json=settings_json or {},
        )
        db.add(credential)
        await db.commit()
        await db.refresh(credential)
        return credential

    @staticmethod
    async def delete_credential(db: AsyncSession, credential_id: int) -> bool:
        row = (
            await db.execute(select(CollectionCredential).where(CollectionCredential.id == credential_id))
        ).scalar_one_or_none()
        if row is None:
            return False
        await db.delete(row)
        await db.commit()
        return True

    @staticmethod
    def expose_secret_bundle(credential: CollectionCredential) -> dict[str, Any]:
        settings = credential.settings_json or {}
        return {
            "id": credential.id,
            "protocol": credential.protocol,
            "username": credential.username,
            "domain": credential.domain,
            "scope_type": credential.scope_type,
            "scope_value": credential.scope_value,
            "settings_json": settings,
            "secret": decrypt_password(credential.secret_encrypted) if credential.secret_encrypted else None,
            "secondary_secret": (
                decrypt_password(credential.secondary_secret_encrypted)
                if credential.secondary_secret_encrypted
                else None
            ),
        }

    @staticmethod
    async def resolve_for_asset(
        db: AsyncSession,
        *,
        asset: Asset,
        protocol: str,
    ) -> CollectionCredential | None:
        await CollectionCredentialsService.sync_legacy_credentials(db)
        rows = (
            await db.execute(
                select(CollectionCredential)
                .where(
                    CollectionCredential.protocol == protocol,
                    CollectionCredential.is_active.is_(True),
                )
                .order_by(CollectionCredential.priority.asc(), CollectionCredential.created_at.asc())
            )
        ).scalars().all()

        asset_hostname = _normalize_text(asset.hostname or asset.name)
        asset_ip = _normalize_text(asset.ip)
        asset_tenant = _normalize_text(asset.tenant)
        for row in rows:
            if CollectionCredentialsService._matches_scope(
                row,
                asset_id=int(asset.id),
                hostname=asset_hostname,
                ip_address=asset_ip,
                tenant=asset_tenant,
            ):
                return row
        return None

    @staticmethod
    def _matches_scope(
        credential: CollectionCredential,
        *,
        asset_id: int,
        hostname: str | None,
        ip_address: str | None,
        tenant: str | None,
    ) -> bool:
        scope_type = (credential.scope_type or "global").strip().lower()
        scope_value = _normalize_text(credential.scope_value)
        if scope_type == "global":
            return True
        if scope_type == "asset_id":
            return scope_value == str(asset_id)
        if scope_type == "tenant":
            return scope_value is not None and tenant is not None and scope_value.lower() == tenant.lower()
        if scope_type == "hostname_regex":
            return scope_value is not None and hostname is not None and re.search(scope_value, hostname, re.I) is not None
        if scope_type == "cidr":
            if scope_value is None or ip_address is None:
                return False
            try:
                return ipaddress.ip_address(ip_address) in ipaddress.ip_network(scope_value, strict=False)
            except ValueError:
                return False
        return False

    @staticmethod
    def normalize_settings(settings_json: Any) -> dict[str, Any]:
        if settings_json is None:
            return {}
        if isinstance(settings_json, dict):
            return settings_json
        if isinstance(settings_json, str):
            try:
                return json.loads(settings_json)
            except json.JSONDecodeError:
                return {}
        return {}
