from __future__ import annotations

import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset
from app.models.correlation import Correlation
from app.models.identity import Identity
from app.models.security import Event
from app.models.ticket import Ticket
from app.services.asset_online_status_service import AssetOnlineStatusService


class IdentityCanonicalService:
    _PRIMARY_CONTEXT_ORDER = ("dtic", "sis")

    @staticmethod
    def normalize_username(username: str | None) -> str:
        return (username or "").strip().lower()

    @staticmethod
    def _normalize_text(value: str | None) -> str:
        return (value or "").strip().lower()

    @classmethod
    def _context_priority(cls, tenant: str | None) -> int:
        normalized = cls._normalize_text(tenant)
        if normalized in cls._PRIMARY_CONTEXT_ORDER:
            return cls._PRIMARY_CONTEXT_ORDER.index(normalized)
        return len(cls._PRIMARY_CONTEXT_ORDER) + 1

    @staticmethod
    def _datetime_sort_value(value: datetime | None) -> float:
        if not value:
            return float("-inf")
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.timestamp()

    @classmethod
    def _pick_primary_row(cls, rows: list[Identity]) -> Identity:
        if not rows:
            raise ValueError("rows must not be empty")
        return sorted(
            rows,
            key=lambda r: (
                cls._context_priority(r.tenant),
                0 if bool(r.is_active) else 1,
                -cls._datetime_sort_value(r.last_seen),
                r.id,
            ),
        )[0]

    @staticmethod
    def _max_int(values: list[int | None]) -> int | None:
        valid = [v for v in values if v is not None]
        return max(valid) if valid else None

    @staticmethod
    def _max_dt(values: list[datetime | None]) -> datetime | None:
        valid = [v for v in values if v is not None]
        if not valid:
            return None
        return max(valid)

    @classmethod
    def _build_context_details(cls, rows: list[Identity]) -> list[dict[str, Any]]:
        details = [
            {
                "id": row.id,
                "tenant": row.tenant,
                "username": row.username,
                "display_name": row.display_name,
                "email": row.email,
                "dn": row.dn,
                "is_active": bool(row.is_active),
                "risk_score": int(row.risk_score or 0),
                "bad_pwd_count": int(row.bad_pwd_count or 0),
                "logon_count": int(row.logon_count or 0),
                "last_logon_timestamp": row.last_logon_timestamp,
                "pwd_last_set": row.pwd_last_set,
                "account_expires": row.account_expires,
                "password_expiry": row.password_expiry,
                "bad_password_time": row.bad_password_time,
                "lockout_time": int(row.lockout_time or 0),
                "is_service_account": bool(row.is_service_account),
                "last_seen": row.last_seen,
                "glpi_id": row.glpi_id,
            }
            for row in rows
        ]
        details.sort(
            key=lambda item: (
                cls._context_priority(item.get("tenant")),
                0 if bool(item.get("is_active")) else 1,
                -cls._datetime_sort_value(item.get("last_seen")),
                int(item.get("id") or 0),
            )
        )
        return details

    @classmethod
    def _aggregate_group(cls, rows: list[Identity]) -> dict[str, Any]:
        primary = cls._pick_primary_row(rows)
        contexts = sorted({(row.tenant or "").strip().lower() for row in rows if row.tenant})
        glpi_ids_by_context: dict[str, int | None] = {}
        for row in rows:
            if not row.tenant:
                continue
            tenant_key = row.tenant.strip().lower()
            if tenant_key not in glpi_ids_by_context or glpi_ids_by_context[tenant_key] is None:
                glpi_ids_by_context[tenant_key] = row.glpi_id

        active_values = {bool(row.is_active) for row in rows}
        display_names = {cls._normalize_text(row.display_name) for row in rows if row.display_name}
        display_names.discard("")

        primary_context = None
        if contexts:
            if "dtic" in contexts:
                primary_context = "dtic"
            elif "sis" in contexts:
                primary_context = "sis"
            else:
                primary_context = contexts[0]

        first_display_name = next((row.display_name for row in rows if row.display_name), None)
        first_email = next((row.email for row in rows if row.email), None)
        first_dn = next((row.dn for row in rows if row.dn), None)

        return {
            "id": primary.id,
            "tenant": primary_context,
            "username": primary.username,
            "display_name": primary.display_name or first_display_name,
            "email": primary.email or first_email,
            "dn": primary.dn or first_dn,
            "is_active": any(bool(row.is_active) for row in rows),
            "admin_count": max(int(row.admin_count or 0) for row in rows),
            "last_logon_timestamp": cls._max_int([row.last_logon_timestamp for row in rows]),
            "risk_score": max(int(row.risk_score or 0) for row in rows),
            "is_service_account": any(bool(row.is_service_account) for row in rows),
            "bad_pwd_count": max(int(row.bad_pwd_count or 0) for row in rows),
            "logon_count": max(int(row.logon_count or 0) for row in rows),
            "pwd_last_set": cls._max_int([row.pwd_last_set for row in rows]),
            "bad_password_time": cls._max_int([row.bad_password_time for row in rows]),
            "account_expires": cls._max_int([row.account_expires for row in rows]),
            "password_expiry": cls._max_int([row.password_expiry for row in rows]),
            "last_seen": cls._max_dt([row.last_seen for row in rows]),
            "glpi_id": primary.glpi_id,
            "contexts": contexts,
            "context_count": len(contexts),
            "primary_context": primary_context,
            "glpi_ids_by_context": glpi_ids_by_context,
            "active_conflict": len(active_values) > 1,
            "display_name_conflict": len(display_names) > 1,
            "lockout_time": max(int(row.lockout_time or 0) for row in rows),
            "identity_ids": [row.id for row in rows],
        }

    @classmethod
    def _canonicalize_rows(cls, rows: list[Identity]) -> list[dict[str, Any]]:
        grouped: dict[str, list[Identity]] = defaultdict(list)
        for row in rows:
            key = cls.normalize_username(row.username)
            if not key:
                continue
            grouped[key].append(row)

        return [cls._aggregate_group(group_rows) for _, group_rows in grouped.items()]

    @staticmethod
    async def _query_identity_rows(
        db: AsyncSession,
        search: str | None = None,
        ou: str | None = None,
        days: int | None = None,
        active_only: bool | None = None,
    ) -> list[Identity]:
        query = select(Identity)
        if search:
            like = f"%{search}%"
            query = query.where(
                or_(
                    Identity.username.ilike(like),
                    Identity.display_name.ilike(like),
                    Identity.dn.ilike(like),
                )
            )
        if ou:
            query = query.where(Identity.dn.ilike(f"%OU={ou}%"))
        if days is not None:
            threshold = int(time.time()) - (int(days) * 86400)
            query = query.where(
                or_(
                    Identity.last_logon_timestamp.is_(None),
                    Identity.last_logon_timestamp < threshold,
                )
            )
        if active_only is True:
            query = query.where(Identity.is_active.is_(True))
        if active_only is False:
            query = query.where(Identity.is_active.is_(False))

        return (await db.execute(query)).scalars().all()

    @classmethod
    async def list_canonical_identities(
        cls,
        db: AsyncSession,
        search: str | None = None,
        ou: str | None = None,
        days: int | None = None,
        active_only: bool | None = None,
    ) -> list[dict[str, Any]]:
        rows = await cls._query_identity_rows(db, search=search, ou=ou, days=days, active_only=active_only)
        return cls._canonicalize_rows(rows)

    @classmethod
    async def get_canonical_identity(cls, db: AsyncSession, username: str) -> dict[str, Any] | None:
        normalized = cls.normalize_username(username)
        if not normalized:
            return None

        rows = (
            await db.execute(
                select(Identity).where(func.lower(func.trim(Identity.username)) == normalized)
            )
        ).scalars().all()
        if not rows:
            return None

        canonical = cls._aggregate_group(rows)
        canonical["context_details"] = cls._build_context_details(rows)
        return canonical

    @classmethod
    async def get_canonical_counts(cls, db: AsyncSession) -> tuple[int, int]:
        rows = (await db.execute(select(Identity.username, Identity.is_active))).all()
        status_by_username: dict[str, bool] = {}
        for username, is_active in rows:
            key = cls.normalize_username(username)
            if not key:
                continue
            status_by_username[key] = status_by_username.get(key, False) or bool(is_active)

        total = len(status_by_username)
        active = sum(1 for is_active in status_by_username.values() if is_active)
        return total, active

    @classmethod
    async def get_correlated_active_canonical_count(cls, db: AsyncSession) -> int:
        usernames = (
            await db.execute(
                select(Identity.username)
                .join(Correlation, Correlation.identity_id == Identity.id)
                .where(Identity.is_active.is_(True))
            )
        ).scalars().all()
        return len({cls.normalize_username(username) for username in usernames if cls.normalize_username(username)})

    @classmethod
    async def get_active_orphan_canonical_identities(cls, db: AsyncSession) -> list[dict[str, Any]]:
        correlated_identity_ids = set(
            (await db.execute(select(Correlation.identity_id).distinct())).scalars().all()
        )
        active_rows = (
            await db.execute(select(Identity).where(Identity.is_active.is_(True)))
        ).scalars().all()
        grouped: dict[str, list[Identity]] = defaultdict(list)
        for row in active_rows:
            key = cls.normalize_username(row.username)
            if not key:
                continue
            grouped[key].append(row)

        orphan_items: list[dict[str, Any]] = []
        for group_rows in grouped.values():
            if any(row.id in correlated_identity_ids for row in group_rows):
                continue
            item = cls._aggregate_group(group_rows)
            item["context_details"] = cls._build_context_details(group_rows)
            orphan_items.append(item)

        orphan_items.sort(
            key=lambda item: (
                -(int(item.get("last_logon_timestamp") or 0)),
                -cls._datetime_sort_value(item.get("last_seen")),
            )
        )
        return orphan_items

    @classmethod
    async def get_full_profile(cls, db: AsyncSession, username: str) -> dict[str, Any] | None:
        normalized = cls.normalize_username(username)
        if not normalized:
            return None

        rows = (
            await db.execute(
                select(Identity).where(func.lower(func.trim(Identity.username)) == normalized)
            )
        ).scalars().all()
        if not rows:
            return None

        canonical = cls._aggregate_group(rows)
        canonical["context_details"] = cls._build_context_details(rows)
        canonical["contexts"] = canonical.get("contexts", [])
        canonical["context_count"] = len(canonical["contexts"])

        identity_ids = canonical.get("identity_ids", [])

        window_24h = datetime.now(timezone.utc) - timedelta(hours=24)
        failed_24h = (
            await db.execute(
                select(func.count(Event.id)).where(
                    func.lower(func.trim(Event.subject_id)) == normalized,
                    Event.event_type == "failed_logon",
                    Event.timestamp >= window_24h,
                )
            )
        ).scalar() or 0

        last_logon_event = (
            await db.execute(
                select(func.max(Event.timestamp)).where(
                    func.lower(func.trim(Event.subject_id)) == normalized,
                    Event.event_type == "logon_success",
                )
            )
        ).scalar()

        last_failed_event = (
            await db.execute(
                select(func.max(Event.timestamp)).where(
                    func.lower(func.trim(Event.subject_id)) == normalized,
                    Event.event_type == "failed_logon",
                )
            )
        ).scalar()

        correlated_rows = (
            await db.execute(
                select(Correlation, Asset)
                .join(Asset, Asset.id == Correlation.asset_id)
                .where(Correlation.identity_id.in_(identity_ids or [0]))
            )
        ).all()

        correlated_assets_map: dict[int, dict[str, Any]] = {}
        for corr, asset in correlated_rows:
            current = correlated_assets_map.get(asset.id)
            if current and int(current.get("confidence") or 0) >= int(corr.confidence_score or 0):
                continue
            correlated_assets_map[asset.id] = {
                "asset_id": asset.id,
                "asset_name": asset.name,
                "asset_hostname": asset.hostname,
                "asset_ip": asset.ip,
                "confidence": corr.confidence_score,
                "rule": corr.correlation_rule,
                "is_online": bool(asset.is_online),
            }

        associated_assets = (
            await db.execute(
                select(Asset)
                .where(
                    or_(
                        func.lower(func.trim(Asset.glpi_user)) == normalized,
                        func.lower(func.trim(Asset.contact)) == normalized,
                    )
                )
                .order_by(Asset.last_seen.desc().nullslast())
                .limit(50)
            )
        ).scalars().all()

        associated_asset_payload = [
            {
                "id": asset.id,
                "name": asset.name,
                "hostname": asset.hostname,
                "ip": asset.ip,
                "os_name": asset.os_name,
                "is_online": bool(asset.is_online),
            }
            for asset in associated_assets
        ]

        asset_ids = {
            int(asset["id"]) for asset in associated_asset_payload if asset.get("id") is not None
        } | {int(asset_id) for asset_id in correlated_assets_map.keys()}
        telemetry_map = await AssetOnlineStatusService.get_last_telemetry_by_asset_id(db, asset_ids)

        for asset in associated_asset_payload:
            last_telemetry_at = telemetry_map.get(int(asset["id"]))
            asset["last_telemetry_at"] = last_telemetry_at
            asset["online_status"] = AssetOnlineStatusService.get_online_status(last_telemetry_at)

        correlated_assets = list(correlated_assets_map.values())
        for asset in correlated_assets:
            asset_id = int(asset["asset_id"])
            last_telemetry_at = telemetry_map.get(asset_id)
            asset["last_telemetry_at"] = last_telemetry_at
            asset["online_status"] = AssetOnlineStatusService.get_online_status(last_telemetry_at)

        recent_events_result = (
            await db.execute(
                select(Event)
                .where(func.lower(func.trim(Event.subject_id)) == normalized)
                .order_by(Event.timestamp.desc())
                .limit(20)
            )
        ).scalars().all()
        recent_events = [
            {
                "timestamp": event.timestamp.isoformat() if event.timestamp else None,
                "event_type": event.event_type,
                "object_id": event.object_id,
                "details": event.details,
                "source": event.source,
                "severity": event.severity,
            }
            for event in recent_events_result
        ]

        ticket_filters = []
        if identity_ids:
            ticket_filters.append(Ticket.requester_identity_id.in_(identity_ids))
        if asset_ids:
            ticket_filters.append(Ticket.asset_id.in_(list(asset_ids)))

        recent_tickets = []
        if ticket_filters:
            ticket_rows = (
                await db.execute(
                    select(Ticket)
                    .where(or_(*ticket_filters))
                    .order_by(Ticket.date_creation.desc().nullslast())
                    .limit(20)
                )
            ).scalars().all()
            recent_tickets = [
                {
                    "id": ticket.id,
                    "glpi_id": ticket.glpi_id,
                    "title": ticket.title,
                    "status": ticket.status,
                    "priority": ticket.priority,
                    "date_creation": ticket.date_creation,
                    "date_solved": ticket.date_solved,
                    "tenant": ticket.tenant,
                }
                for ticket in ticket_rows
            ]

        inferences = []
        if int(canonical.get("lockout_time") or 0) > 0:
            inferences.append(
                {
                    "severity": "critical",
                    "label": "Conta bloqueada",
                    "detail": "Lockout detectado no AD em pelo menos um contexto.",
                }
            )

        last_logon_timestamp = canonical.get("last_logon_timestamp")
        if canonical.get("is_active") and last_logon_timestamp:
            days_inactive = (int(time.time()) - int(last_logon_timestamp)) // 86400
            if days_inactive > 90:
                inferences.append(
                    {
                        "severity": "warning",
                        "label": "Conta zumbi",
                        "detail": f"Sem logon ha {days_inactive} dias.",
                    }
                )

        if int(canonical.get("bad_pwd_count") or 0) >= 3:
            inferences.append(
                {
                    "severity": "warning",
                    "label": "Senhas incorretas",
                    "detail": f"{canonical.get('bad_pwd_count')} tentativas falhas registradas.",
                }
            )

        siem_data = {
            "failed_logon_24h": int(failed_24h or 0),
            "last_logon_event": last_logon_event.isoformat() if last_logon_event else None,
            "last_failed_event": last_failed_event.isoformat() if last_failed_event else None,
        }

        canonical.pop("identity_ids", None)

        return {
            "identity": canonical,
            "contexts": canonical.get("contexts", []),
            "context_details": canonical.get("context_details", []),
            "siem_data": siem_data,
            "inferences": inferences,
            "ad_incidents": inferences,
            "correlated_assets": correlated_assets,
            "associated_assets": associated_asset_payload,
            "recent_events": recent_events,
            "recent_tickets": recent_tickets,
        }
