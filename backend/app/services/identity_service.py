import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset
from app.models.correlation import Correlation
from app.models.identity import Identity
from app.models.security import Event


from app.schemas.user_identity import UserIdentitySignals, UserSessionUpdate

class IdentityService:
    @staticmethod
    async def handle_user_signal(
        db: AsyncSession,
        signals: UserIdentitySignals,
    ) -> Identity:
        """
        Reconciles user identity from various sources and updates security state in real-time.
        """
        username = signals.normalized_username
        if not username and not signals.email and not signals.dn:
            raise ValueError("Identity signal must contain at least username, email, or DN")

        # 1. FIND EXISTING IDENTITY (Multi-factor lookup)
        query = select(Identity)
        filters = []
        if username:
            filters.append(Identity.username == username)
        if signals.email:
            filters.append(Identity.email == str(signals.email))
        if signals.dn:
            filters.append(Identity.dn == signals.dn)
            
        identity = (await db.execute(query.where(or_(*filters)).limit(1))).scalar_one_or_none()

        # 2. CREATE IF NEW
        if not identity:
            identity = Identity(
                username=username or str(signals.email).split("@")[0],
                email=str(signals.email) if signals.email else None,
                dn=signals.dn,
                display_name=signals.display_name,
                tenant=signals.tenant,
                is_active=True,
                risk_score=10 if signals.source == "ad" else 0
            )
            db.add(identity)
            await db.flush()
        else:
            # 3. UPDATE METADATA IF SOURCE IS TRUSTED
            if signals.display_name and (not identity.display_name or signals.source in ["ad", "ldap"]):
                identity.display_name = signals.display_name
            if signals.email and not identity.email:
                identity.email = str(signals.email)
            if signals.dn and not identity.dn:
                identity.dn = signals.dn
            
            # Always update last seen from any signal
            identity.last_seen = datetime.now(timezone.utc)

        return identity

    @staticmethod
    async def update_security_state(
        db: AsyncSession,
        identity_id: int,
        update: UserSessionUpdate,
    ) -> None:
        """
        Updates security counters and session state in real-time.
        """
        identity = (await db.execute(select(Identity).where(Identity.id == identity_id))).scalar_one_or_none()
        if not identity:
            return

        if update.status == "locked":
            identity.is_active = False
            identity.lockout_time = int(update.lockout_at.timestamp()) if update.lockout_at else int(time.time())
        elif update.status == "active":
            identity.is_active = True
            identity.bad_pwd_count = update.failed_attempts
            if update.last_logon:
                identity.last_logon_timestamp = int(update.last_logon.timestamp())
                identity.logon_count = (identity.logon_count or 0) + 1

        db.add(identity)
        await db.flush()

    @staticmethod
    async def get_by_username(db: AsyncSession, username: str, tenant: str | None = None):
        query = select(Identity).where(Identity.username == username)
        if tenant:
            query = query.where(Identity.tenant == tenant)
        else:
            query = query.order_by(Identity.is_active.desc(), Identity.last_seen.desc().nullslast())

        result = await db.execute(query.limit(1))
        return result.scalar_one_or_none()

    @staticmethod
    async def search_identities(db: AsyncSession, query: str, limit: int = 50):
        like = f"%{query}%"
        result = await db.execute(
            select(Identity)
            .where(
                or_(
                    Identity.username.ilike(like),
                    Identity.display_name.ilike(like),
                    Identity.dn.ilike(like),
                )
            )
            .order_by(Identity.risk_score.desc())
            .limit(limit)
        )
        rows = result.scalars().all()
        return [
            {
                "id": i.id,
                "tenant": i.tenant,
                "username": i.username,
                "display_name": i.display_name,
                "dn": i.dn,
                "is_active": i.is_active,
                "risk_score": i.risk_score,
            }
            for i in rows
        ]

    @staticmethod
    async def get_full_profile(db: AsyncSession, username: str, tenant: str | None = None):
        identity = await IdentityService.get_by_username(db, username, tenant=tenant)
        if not identity:
            return None

        window_24h = datetime.utcnow() - timedelta(hours=24)

        failed_24h = (
            await db.execute(
                select(func.count(Event.id)).where(
                    Event.subject_id == username,
                    Event.event_type == "failed_logon",
                    Event.timestamp >= window_24h,
                )
            )
        ).scalar() or 0

        last_logon_event = (
            await db.execute(
                select(func.max(Event.timestamp)).where(
                    Event.subject_id == username,
                    Event.event_type == "logon_success",
                )
            )
        ).scalar()

        last_failed_event = (
            await db.execute(
                select(func.max(Event.timestamp)).where(
                    Event.subject_id == username,
                    Event.event_type == "failed_logon",
                )
            )
        ).scalar()

        correlations = (
            await db.execute(
                select(Correlation, Asset)
                .join(Asset, Asset.id == Correlation.asset_id)
                .where(Correlation.identity_id == identity.id)
            )
        ).all()

        correlated_assets = [
            {"asset_name": asset.name, "confidence": corr.confidence_score, "rule": corr.correlation_rule}
            for corr, asset in correlations
        ]

        associated = (
            await db.execute(
                select(Asset).where(
                    Asset.tenant == identity.tenant,
                    or_(
                        Asset.glpi_user == identity.username,
                        Asset.contact == identity.username,
                    ),
                ).limit(20)
            )
        ).scalars().all()

        associated_assets = [
            {
                "id": asset.id,
                "name": asset.name,
                "hostname": asset.hostname,
                "ip": asset.ip,
                "os_name": asset.os_name,
                "is_online": asset.is_online,
            }
            for asset in associated
        ]

        recent_events_result = (
            await db.execute(
                select(Event)
                .where(Event.subject_id == username)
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
            }
            for event in recent_events_result
        ]

        inferences = []
        if identity.lockout_time and identity.lockout_time > 0:
            inferences.append({"severity": "critical", "label": "Conta bloqueada", "detail": "Lockout detectado no AD"})

        if identity.is_active and identity.last_logon_timestamp:
            days_inactive = (int(time.time()) - identity.last_logon_timestamp) // 86400
            if days_inactive > 90:
                inferences.append(
                    {"severity": "warning", "label": "Conta zumbi", "detail": f"Sem logon ha {days_inactive} dias"}
                )

        if identity.bad_pwd_count and identity.bad_pwd_count >= 3:
            inferences.append(
                {
                    "severity": "warning",
                    "label": "Senhas incorretas",
                    "detail": f"{identity.bad_pwd_count} tentativas falhas registradas",
                }
            )

        siem_data = {
            "failed_logon_24h": failed_24h,
            "last_logon_event": last_logon_event.isoformat() if last_logon_event else None,
            "last_failed_event": last_failed_event.isoformat() if last_failed_event else None,
        }

        return {
            "identity": {
                "id": identity.id,
                "tenant": identity.tenant,
                "username": identity.username,
                "display_name": identity.display_name,
                "email": identity.email,
                "dn": identity.dn,
                "is_active": identity.is_active,
                "admin_count": identity.admin_count,
                "last_logon_timestamp": identity.last_logon_timestamp,
                "risk_score": identity.risk_score,
                "is_service_account": identity.is_service_account,
                "bad_pwd_count": identity.bad_pwd_count,
                "logon_count": identity.logon_count,
                "glpi_id": identity.glpi_id,
                "last_seen": identity.last_seen.isoformat() if identity.last_seen else None,
            },
            "siem_data": siem_data,
            "inferences": inferences,
            "ad_incidents": inferences,
            "correlated_assets": correlated_assets,
            "associated_assets": associated_assets,
            "recent_events": recent_events,
            "recent_tickets": await IdentityService._get_identity_tickets(db, identity, associated),
        }

    @staticmethod
    async def _get_identity_tickets(db: AsyncSession, identity: Identity, associated_assets: list[Asset]):
        from app.models.ticket import Ticket

        conditions = [Ticket.requester_identity_id == identity.id]
        asset_ids = [asset.id for asset in associated_assets]
        if asset_ids:
            conditions.append(Ticket.asset_id.in_(asset_ids))

        tickets_result = (
            await db.execute(
                select(Ticket)
                .where(or_(*conditions))
                .order_by(Ticket.date_creation.desc().nullslast())
                .limit(20)
            )
        ).scalars().all()

        return [
            {
                "id": ticket.id,
                "glpi_id": ticket.glpi_id,
                "title": ticket.title,
                "status": ticket.status,
                "priority": ticket.priority,
                "date_creation": ticket.date_creation,
                "date_solved": ticket.date_solved,
            }
            for ticket in tickets_result
        ]

