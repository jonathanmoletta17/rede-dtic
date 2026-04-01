from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.asset import Asset, Monitor
from app.models.identity import Identity
from app.models.security import Event
from app.models.ticket import Ticket


class ProductScopeService:
    SYNTHETIC_PREFIXES = (
        "test-probe-",
        "asset-manual-",
        "device-sem-ip-",
    )
    SYNTHETIC_SOURCES = (
        "manual-flow-check",
        "manual-noip-test",
        "manual-flow-pulse",
    )
    OPEN_TICKET_STATUSES = {1, 2, 3, 4}
    AUTH_KEYWORDS = ("senha", "login", "acesso", "autentic", "credenc", "bloque")
    NETWORK_KEYWORDS = ("rede", "internet", "wifi", "conex", "vpn", "switch", "rotead")
    DEVICE_KEYWORDS = ("impress", "monitor", "notebook", "computador", "desktop", "pc", "equip")

    @classmethod
    def synthetic_asset_expression(cls, asset_model=Asset):
        lower_name = func.lower(func.coalesce(asset_model.name, ""))
        lower_hostname = func.lower(func.coalesce(asset_model.hostname, ""))
        lower_source = func.lower(func.coalesce(asset_model.source, ""))

        clauses = [lower_source.in_(cls.SYNTHETIC_SOURCES)]
        for prefix in cls.SYNTHETIC_PREFIXES:
            clauses.append(lower_name.like(f"{prefix}%"))
            clauses.append(lower_hostname.like(f"{prefix}%"))
        return or_(*clauses)

    @classmethod
    def product_asset_filters(cls, asset_model=Asset):
        return [not_(cls.synthetic_asset_expression(asset_model))]

    @classmethod
    def is_synthetic_asset(cls, asset: Any) -> bool:
        name = str(getattr(asset, "name", "") or "").strip().lower()
        hostname = str(getattr(asset, "hostname", "") or "").strip().lower()
        source = str(getattr(asset, "source", "") or "").strip().lower()
        if source in cls.SYNTHETIC_SOURCES:
            return True
        return any(name.startswith(prefix) or hostname.startswith(prefix) for prefix in cls.SYNTHETIC_PREFIXES)

    @classmethod
    def classify_ticket_bucket(cls, title: str | None) -> str:
        text = str(title or "").strip().lower()
        if not text:
            return "other"
        if any(keyword in text for keyword in cls.AUTH_KEYWORDS):
            return "auth"
        if any(keyword in text for keyword in cls.NETWORK_KEYWORDS):
            return "network"
        if any(keyword in text for keyword in cls.DEVICE_KEYWORDS):
            return "device"
        return "other"

    @staticmethod
    async def get_inventory_composition_summary(db: AsyncSession) -> dict[str, int]:
        product_asset_filters = ProductScopeService.product_asset_filters(Asset)
        glpi_filter = func.lower(func.coalesce(Asset.source, "")) == "glpi_dtic"

        total_assets = (
            await db.execute(select(func.count(Asset.id)).where(*product_asset_filters))
        ).scalar() or 0
        total_monitors = (
            await db.execute(
                select(func.count(Monitor.id))
                .join(Asset, Asset.id == Monitor.asset_id)
                .where(*product_asset_filters)
            )
        ).scalar() or 0
        monitored_assets = (
            await db.execute(
                select(func.count(func.distinct(Monitor.asset_id)))
                .join(Asset, Asset.id == Monitor.asset_id)
                .where(*product_asset_filters)
            )
        ).scalar() or 0
        glpi_assets = (
            await db.execute(select(func.count(Asset.id)).where(*product_asset_filters, glpi_filter))
        ).scalar() or 0
        glpi_monitors = (
            await db.execute(
                select(func.count(Monitor.id))
                .join(Asset, Asset.id == Monitor.asset_id)
                .where(*product_asset_filters, glpi_filter)
            )
        ).scalar() or 0

        return {
            "total_assets": int(total_assets),
            "total_monitors": int(total_monitors),
            "monitored_assets": int(monitored_assets),
            "glpi_assets": int(glpi_assets),
            "non_glpi_assets": max(0, int(total_assets) - int(glpi_assets)),
            "glpi_monitors": int(glpi_monitors),
        }


class ProductQualityService:
    GENERIC_OU_MARKERS = {
        "usuarios",
        "users",
        "piratini",
        "computadores",
        "equipamentos",
        "devices",
        "groups",
        "grupos",
    }

    @classmethod
    def _extract_ou_label(cls, dn: str | None) -> str | None:
        if not dn:
            return None

        ous = []
        for part in str(dn).split(","):
            part = part.strip()
            if part.upper().startswith("OU="):
                value = part[3:].strip()
                if value:
                    ous.append(value)

        if not ous:
            return None

        filtered = [ou for ou in ous if ou.strip().lower() not in cls.GENERIC_OU_MARKERS]
        selected = filtered[:2] if filtered else ous[:2]
        if not selected:
            return None
        if len(selected) == 1:
            return selected[0]
        return " / ".join(reversed(selected))

    @staticmethod
    def _identity_security_base_record(
        username: str,
        display_name: str | None,
        tenant: str | None,
        is_active: bool,
        is_service_account: bool,
        bad_pwd_count: int | None,
        lockout_time: int | None,
        last_logon_timestamp: int | None,
        risk_score: int | None,
    ) -> dict[str, Any]:
        tenant_value = str(tenant or "").strip().lower()
        contexts = [tenant_value] if tenant_value else []
        return {
            "username": str(username or "").strip(),
            "display_name": str(display_name or "").strip() or None,
            "is_active": bool(is_active),
            "is_service_account": bool(is_service_account),
            "bad_pwd_count": int(bad_pwd_count or 0),
            "lockout_time": int(lockout_time or 0),
            "last_logon_timestamp": int(last_logon_timestamp or 0) or None,
            "risk_score": int(risk_score or 0),
            "contexts": contexts,
        }

    @classmethod
    def _merge_identity_security_record(
        cls,
        current: dict[str, Any],
        display_name: str | None,
        tenant: str | None,
        is_active: bool,
        is_service_account: bool,
        bad_pwd_count: int | None,
        lockout_time: int | None,
        last_logon_timestamp: int | None,
        risk_score: int | None,
    ) -> None:
        display_name_value = str(display_name or "").strip()
        if not current.get("display_name") and display_name_value:
            current["display_name"] = display_name_value

        tenant_value = str(tenant or "").strip().lower()
        if tenant_value and tenant_value not in current["contexts"]:
            current["contexts"].append(tenant_value)
            current["contexts"].sort()

        current["is_active"] = bool(current.get("is_active") or is_active)
        current["is_service_account"] = bool(current.get("is_service_account") or is_service_account)
        current["bad_pwd_count"] = max(int(current.get("bad_pwd_count") or 0), int(bad_pwd_count or 0))
        current["lockout_time"] = max(int(current.get("lockout_time") or 0), int(lockout_time or 0))
        current["risk_score"] = max(int(current.get("risk_score") or 0), int(risk_score or 0))

        existing_last_logon = int(current.get("last_logon_timestamp") or 0)
        current["last_logon_timestamp"] = max(existing_last_logon, int(last_logon_timestamp or 0)) or None

    @classmethod
    def _aggregate_identity_security_rows(
        cls,
        identity_rows: list[tuple[Any, ...]],
    ) -> dict[str, dict[str, Any]]:
        identities: dict[str, dict[str, Any]] = {}
        for (
            username_key,
            username,
            display_name,
            tenant,
            is_active,
            is_service_account,
            bad_pwd_count,
            lockout_time,
            last_logon_timestamp,
            risk_score,
        ) in identity_rows:
            key = str(username_key or "").strip().lower()
            if not key:
                continue
            if key not in identities:
                identities[key] = cls._identity_security_base_record(
                    str(username or "").strip(),
                    str(display_name or "").strip() or None,
                    str(tenant or "").strip() or None,
                    bool(is_active),
                    bool(is_service_account),
                    int(bad_pwd_count or 0),
                    int(lockout_time or 0),
                    int(last_logon_timestamp or 0) or None,
                    int(risk_score or 0),
                )
            else:
                cls._merge_identity_security_record(
                    identities[key],
                    str(display_name or "").strip() or None,
                    str(tenant or "").strip() or None,
                    bool(is_active),
                    bool(is_service_account),
                    int(bad_pwd_count or 0),
                    int(lockout_time or 0),
                    int(last_logon_timestamp or 0) or None,
                    int(risk_score or 0),
                )
        return identities

    @staticmethod
    async def get_auth_signals_summary(
        db: AsyncSession,
        *,
        hours: int = 24,
        limit_users: int = 15,
        limit_events: int = 120,
    ) -> dict[str, Any]:
        window_hours = max(1, int(hours))
        top_users_limit = max(1, int(limit_users))
        recent_events_limit = max(1, int(limit_events))
        window_start = datetime.now(timezone.utc) - timedelta(hours=window_hours)

        failed_logon_24h = (
            await db.execute(
                select(func.count(Event.id)).where(
                    Event.event_type == "failed_logon",
                    Event.timestamp >= window_start,
                )
            )
        ).scalar() or 0
        lockout_events_24h = (
            await db.execute(
                select(func.count(Event.id)).where(
                    Event.event_type == "account_lockout",
                    Event.timestamp >= window_start,
                )
            )
        ).scalar() or 0
        logon_success_24h = (
            await db.execute(
                select(func.count(Event.id)).where(
                    Event.event_type == "logon_success",
                    Event.timestamp >= window_start,
                )
            )
        ).scalar() or 0
        distinct_failed_users_24h = (
            await db.execute(
                select(func.count(func.distinct(func.lower(func.trim(Event.subject_id)))))
                .where(
                    Event.event_type == "failed_logon",
                    Event.timestamp >= window_start,
                    Event.subject_id.isnot(None),
                    func.btrim(Event.subject_id) != "",
                )
            )
        ).scalar() or 0

        top_failed_rows = (
            await db.execute(
                select(
                    func.lower(func.trim(Event.subject_id)).label("username_key"),
                    func.count(Event.id).label("failed_count"),
                )
                .where(
                    Event.event_type == "failed_logon",
                    Event.timestamp >= window_start,
                    Event.subject_id.isnot(None),
                    func.btrim(Event.subject_id) != "",
                )
                .group_by(func.lower(func.trim(Event.subject_id)))
                .order_by(func.count(Event.id).desc())
                .limit(top_users_limit)
            )
        ).all()
        top_failed_usernames = [str(row.username_key).strip().lower() for row in top_failed_rows if row.username_key]

        identity_rows = []
        if top_failed_usernames:
            identity_rows = (
                await db.execute(
                    select(
                        func.lower(func.trim(Identity.username)).label("username_key"),
                        Identity.username,
                        Identity.display_name,
                        Identity.tenant,
                        Identity.is_active,
                        Identity.is_service_account,
                        Identity.bad_pwd_count,
                        Identity.lockout_time,
                        Identity.last_logon_timestamp,
                        Identity.risk_score,
                    ).where(func.lower(func.trim(Identity.username)).in_(top_failed_usernames))
                )
            ).all()
        identity_map = ProductQualityService._aggregate_identity_security_rows(identity_rows)

        top_failed_users_24h = []
        for row in top_failed_rows:
            username_key = str(row.username_key or "").strip().lower()
            if not username_key:
                continue
            identity_payload = identity_map.get(
                username_key,
                {
                    "username": username_key,
                    "display_name": None,
                    "is_active": True,
                    "is_service_account": False,
                    "bad_pwd_count": 0,
                    "lockout_time": 0,
                    "last_logon_timestamp": None,
                    "risk_score": 0,
                    "contexts": [],
                },
            )
            top_failed_users_24h.append(
                {
                    "username": identity_payload.get("username") or username_key,
                    "display_name": identity_payload.get("display_name"),
                    "failed_logon_24h": int(row.failed_count or 0),
                    "bad_pwd_count": int(identity_payload.get("bad_pwd_count") or 0),
                    "lockout_time": int(identity_payload.get("lockout_time") or 0),
                    "last_logon_timestamp": identity_payload.get("last_logon_timestamp"),
                    "is_active": bool(identity_payload.get("is_active")),
                    "is_service_account": bool(identity_payload.get("is_service_account")),
                    "risk_score": int(identity_payload.get("risk_score") or 0),
                    "contexts": identity_payload.get("contexts", []),
                }
            )

        security_identity_rows = (
            await db.execute(
                select(
                    func.lower(func.trim(Identity.username)).label("username_key"),
                    Identity.username,
                    Identity.display_name,
                    Identity.tenant,
                    Identity.is_active,
                    Identity.is_service_account,
                    Identity.bad_pwd_count,
                    Identity.lockout_time,
                    Identity.last_logon_timestamp,
                    Identity.risk_score,
                ).where(or_(Identity.bad_pwd_count > 0, Identity.lockout_time > 0))
            )
        ).all()
        security_identity_map = ProductQualityService._aggregate_identity_security_rows(security_identity_rows)
        security_identity_items = list(security_identity_map.values())

        locked_identities = [
            {
                **item,
                "lockout_time": int(item.get("lockout_time") or 0),
            }
            for item in security_identity_items
            if int(item.get("lockout_time") or 0) > 0
        ]
        locked_identities.sort(
            key=lambda item: (
                -int(item.get("lockout_time") or 0),
                -int(item.get("bad_pwd_count") or 0),
                str(item.get("username") or "").lower(),
            )
        )

        identities_with_bad_pwd_now = sum(
            1 for item in security_identity_items if int(item.get("bad_pwd_count") or 0) > 0
        )

        recent_event_rows = (
            await db.execute(
                select(Event)
                .where(
                    Event.timestamp >= window_start,
                    Event.event_type.in_(
                        [
                            "failed_logon",
                            "logon_success",
                            "logoff",
                            "screen_lock",
                            "screen_unlock",
                            "account_lockout",
                        ]
                    ),
                )
                .order_by(Event.timestamp.desc())
                .limit(recent_events_limit)
            )
        ).scalars().all()
        recent_auth_events = [
            {
                "timestamp": event.timestamp,
                "event_type": event.event_type,
                "username": str(event.subject_id or "").strip() or None,
                "object_id": event.object_id,
                "source": event.source,
                "severity": event.severity,
                "details": event.details,
            }
            for event in recent_event_rows
        ]

        return {
            "window_hours": window_hours,
            "generated_at": datetime.now(timezone.utc),
            "summary": {
                "failed_logon_24h": int(failed_logon_24h),
                "lockout_events_24h": int(lockout_events_24h),
                "logon_success_24h": int(logon_success_24h),
                "distinct_failed_users_24h": int(distinct_failed_users_24h),
                "identities_with_bad_pwd_now": int(identities_with_bad_pwd_now),
                "locked_identities_now": int(len(locked_identities)),
            },
            "top_failed_users_24h": top_failed_users_24h,
            "locked_identities": locked_identities,
            "recent_auth_events": recent_auth_events,
        }

    @staticmethod
    async def get_data_quality_summary(db: AsyncSession) -> dict[str, Any]:
        product_asset_filters = ProductScopeService.product_asset_filters(Asset)
        synthetic_expression = ProductScopeService.synthetic_asset_expression(Asset)

        total_assets = (
            await db.execute(select(func.count(Asset.id)).where(*product_asset_filters))
        ).scalar() or 0
        synthetic_assets_excluded = (
            await db.execute(select(func.count(Asset.id)).where(synthetic_expression))
        ).scalar() or 0
        assets_without_ip = (
            await db.execute(
                select(func.count(Asset.id)).where(
                    *product_asset_filters,
                    or_(Asset.ip.is_(None), func.btrim(Asset.ip) == ""),
                )
            )
        ).scalar() or 0

        identity_rows = (
            await db.execute(
                select(
                    func.lower(func.trim(Identity.username)).label("username_key"),
                    Identity.username,
                    Identity.display_name,
                    Identity.dn,
                    Identity.last_logon_timestamp,
                    Identity.bad_pwd_count,
                    Identity.is_active,
                    Identity.is_service_account,
                    Identity.lockout_time,
                )
            )
        ).all()

        identities_by_username: dict[str, dict[str, Any]] = {}
        for (
            username_key,
            username,
            display_name,
            dn,
            last_logon_timestamp,
            bad_pwd_count,
            is_active,
            is_service_account,
            lockout_time,
        ) in identity_rows:
            key = str(username_key or "").strip().lower()
            if not key:
                continue

            current = identities_by_username.setdefault(
                key,
                {
                    "username": str(username or "").strip(),
                    "display_name": str(display_name or "").strip() or None,
                    "dn": str(dn or "").strip() or None,
                    "last_logon_timestamp": 0,
                    "bad_pwd_count": 0,
                    "is_active": False,
                    "is_service_account": False,
                    "lockout_time": 0,
                },
            )
            if not current.get("username") and str(username or "").strip():
                current["username"] = str(username or "").strip()
            if not current.get("display_name") and str(display_name or "").strip():
                current["display_name"] = str(display_name or "").strip()
            if not current.get("dn") and str(dn or "").strip():
                current["dn"] = str(dn or "").strip()
            current["last_logon_timestamp"] = max(
                int(current.get("last_logon_timestamp") or 0),
                int(last_logon_timestamp or 0),
            )
            current["bad_pwd_count"] = max(
                int(current.get("bad_pwd_count") or 0),
                int(bad_pwd_count or 0),
            )
            current["lockout_time"] = max(
                int(current.get("lockout_time") or 0),
                int(lockout_time or 0),
            )
            current["is_active"] = bool(current.get("is_active") or is_active)
            current["is_service_account"] = bool(current.get("is_service_account") or is_service_account)

        canonical_identities = list(identities_by_username.values())
        total_identities = len(canonical_identities)
        usernames_with_dn = [item for item in canonical_identities if str(item.get("dn") or "").strip()]
        usernames_with_last_logon = [
            item for item in canonical_identities if int(item.get("last_logon_timestamp") or 0) > 0
        ]
        usernames_with_bad_pwd = [
            item for item in canonical_identities if int(item.get("bad_pwd_count") or 0) > 0
        ]
        disabled_identities = [item for item in canonical_identities if not bool(item.get("is_active"))]
        service_account_identities = [
            item for item in canonical_identities if bool(item.get("is_service_account"))
        ]
        locked_identities = [item for item in canonical_identities if int(item.get("lockout_time") or 0) > 0]

        identity_ad_coverage_pct = round(
            (len(usernames_with_dn) / total_identities * 100.0) if total_identities else 0.0,
            1,
        )
        identity_last_logon_coverage_pct = round(
            (len(usernames_with_last_logon) / total_identities * 100.0) if total_identities else 0.0,
            1,
        )

        top_bad_password_users = [
            {
                "username": item.get("username"),
                "display_name": item.get("display_name"),
                "bad_pwd_count": int(item.get("bad_pwd_count") or 0),
                "is_service_account": bool(item.get("is_service_account")),
                "is_active": bool(item.get("is_active")),
                "last_logon_timestamp": int(item.get("last_logon_timestamp") or 0) or None,
                "dn": item.get("dn"),
            }
            for item in sorted(
                usernames_with_bad_pwd,
                key=lambda current: (
                    -int(current.get("bad_pwd_count") or 0),
                    str(current.get("display_name") or current.get("username") or "").lower(),
                ),
            )[:8]
        ]

        ou_counter = Counter()
        for item in usernames_with_dn:
            ou_label = ProductQualityService._extract_ou_label(item.get("dn"))
            if ou_label:
                ou_counter[ou_label] += 1
        top_organizational_units = [
            {"ou": ou_label, "count": count}
            for ou_label, count in ou_counter.most_common(8)
        ]

        tenant = settings.AD_LDAP_TENANT.strip().lower() or "dtic"
        ad_last_sync_at = (
            await db.execute(
                select(func.max(Identity.last_seen)).where(
                    func.lower(func.coalesce(Identity.tenant, "")) == tenant,
                    Identity.dn.isnot(None),
                    func.btrim(Identity.dn) != "",
                )
            )
        ).scalar()
        if ad_last_sync_at and ad_last_sync_at.tzinfo is None:
            ad_last_sync_at = ad_last_sync_at.replace(tzinfo=timezone.utc)

        expected_interval_minutes = max(1, int((settings.AD_LDAP_INTERVAL_SECONDS + 59) // 60))
        ad_sync_mode = "scheduled" if settings.AD_LDAP_ENABLED else "manual-run"
        ad_sync_age_minutes = None
        ad_sync_status = "missing"
        ad_sync_is_stale = True
        if ad_last_sync_at:
            now = datetime.now(timezone.utc)
            ad_sync_age_minutes = max(0, int((now - ad_last_sync_at).total_seconds() // 60))
            stale_threshold_minutes = (
                expected_interval_minutes * 2
                if settings.AD_LDAP_ENABLED
                else max(expected_interval_minutes * 6, 24 * 60)
            )
            ad_sync_is_stale = ad_sync_age_minutes > stale_threshold_minutes
            ad_sync_status = "stale" if ad_sync_is_stale else "healthy"

        total_tickets = (await db.execute(select(func.count(Ticket.id)))).scalar() or 0
        linked_asset_tickets = (
            await db.execute(select(func.count(Ticket.id)).where(Ticket.asset_id.isnot(None)))
        ).scalar() or 0
        linked_requester_tickets = (
            await db.execute(select(func.count(Ticket.id)).where(Ticket.requester_identity_id.isnot(None)))
        ).scalar() or 0
        linked_tickets_pct = round(
            (linked_asset_tickets / total_tickets * 100.0) if total_tickets else 0.0,
            1,
        )

        return {
            "total_assets": int(total_assets),
            "synthetic_assets_excluded": int(synthetic_assets_excluded),
            "assets_without_ip": int(assets_without_ip),
            "total_identities": int(total_identities),
            "identities_with_dn": int(len(usernames_with_dn)),
            "identities_with_last_logon": int(len(usernames_with_last_logon)),
            "identities_with_bad_pwd": int(len(usernames_with_bad_pwd)),
            "identities_disabled": int(len(disabled_identities)),
            "identities_service_accounts": int(len(service_account_identities)),
            "identities_locked": int(len(locked_identities)),
            "identity_ad_coverage_pct": identity_ad_coverage_pct,
            "identity_last_logon_coverage_pct": identity_last_logon_coverage_pct,
            "ad_sync_mode": ad_sync_mode,
            "ad_sync_scope_tenant": tenant,
            "ad_last_sync_at": ad_last_sync_at,
            "ad_sync_age_minutes": ad_sync_age_minutes,
            "ad_sync_expected_interval_minutes": expected_interval_minutes,
            "ad_sync_is_stale": ad_sync_is_stale,
            "ad_sync_status": ad_sync_status,
            "top_bad_password_users": top_bad_password_users,
            "top_organizational_units": top_organizational_units,
            "total_tickets": int(total_tickets),
            "linked_asset_tickets": int(linked_asset_tickets),
            "linked_requester_tickets": int(linked_requester_tickets),
            "linked_tickets_pct": linked_tickets_pct,
        }

    @staticmethod
    async def get_service_desk_summary(db: AsyncSession) -> dict[str, Any]:
        rows = (
            await db.execute(
                select(
                    Ticket.id,
                    Ticket.title,
                    Ticket.status,
                    Ticket.asset_id,
                    Ticket.requester_identity_id,
                    Ticket.date_creation,
                    Ticket.date_solved,
                ).order_by(Ticket.date_creation.desc().nullslast())
            )
        ).all()

        bucket_map: dict[str, dict[str, int]] = {
            "auth": {"total": 0, "open": 0},
            "network": {"total": 0, "open": 0},
            "device": {"total": 0, "open": 0},
            "other": {"total": 0, "open": 0},
        }
        recent = []
        linked_asset = 0
        linked_requester = 0
        open_total = 0
        for row in rows:
            status_value = int(row.status or 0)
            is_open = status_value in ProductScopeService.OPEN_TICKET_STATUSES
            if is_open:
                open_total += 1
            if row.asset_id is not None:
                linked_asset += 1
            if row.requester_identity_id is not None:
                linked_requester += 1

            bucket = ProductScopeService.classify_ticket_bucket(row.title)
            bucket_map[bucket]["total"] += 1
            if is_open:
                bucket_map[bucket]["open"] += 1

            if len(recent) < 10:
                recent.append(
                    {
                        "id": int(row.id),
                        "title": row.title,
                        "status": status_value,
                        "bucket": bucket,
                        "has_asset_link": row.asset_id is not None,
                        "has_requester_link": row.requester_identity_id is not None,
                        "date_creation": row.date_creation,
                        "date_solved": row.date_solved,
                    }
                )

        total = len(rows)
        buckets = [
            {
                "bucket": bucket,
                "total": counts["total"],
                "open": counts["open"],
            }
            for bucket, counts in bucket_map.items()
        ]
        buckets.sort(key=lambda item: item["total"], reverse=True)

        return {
            "total_tickets": total,
            "open_tickets": open_total,
            "linked_asset_tickets": linked_asset,
            "linked_requester_tickets": linked_requester,
            "linked_asset_pct": round((linked_asset / total * 100.0) if total else 0.0, 1),
            "linked_requester_pct": round((linked_requester / total * 100.0) if total else 0.0, 1),
            "buckets": buckets,
            "recent_tickets": recent,
        }
