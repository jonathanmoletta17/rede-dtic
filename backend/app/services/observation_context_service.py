from __future__ import annotations

from dataclasses import dataclass
from ipaddress import ip_address, ip_network
from typing import Any, Literal

from sqlalchemy import asc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.observation import AssetObservation, ObservationContextMap


ClassificationBasis = Literal["payload", "sensor_map", "source_system_map", "cidr", "unknown"]


@dataclass
class ResolvedObservationContext:
    site: str | None
    segment: str | None
    classification_basis: ClassificationBasis
    context_rule_id: int | None


def _normalize_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _normalize_lower(value: Any) -> str | None:
    text = _normalize_text(value)
    if text is None:
        return None
    return text.lower()


def _normalize_environment(value: Any) -> str:
    raw = _normalize_lower(value)
    if raw in {"prod", "production"}:
        return "prod"
    if raw in {"lab", "test", "testing", "staging", "dev", "development"}:
        return "lab"
    if raw in {"all"}:
        return "all"
    return "prod"


def _normalize_match_type(value: Any) -> str:
    raw = _normalize_lower(value) or ""
    if raw in {"sensor", "sensor-id", "sensor_id"}:
        return "sensor_id"
    if raw in {"source", "source-system", "source_system"}:
        return "source_system"
    if raw == "cidr":
        return "cidr"
    return raw


def _normalize_match_value(match_type: str, value: Any) -> str:
    text = _normalize_text(value) or ""
    if match_type in {"sensor_id", "source_system"}:
        return text.lower()
    return text


def _normalize_ip(value: Any) -> str | None:
    text = _normalize_text(value)
    if text is None:
        return None
    try:
        return str(ip_address(text))
    except ValueError:
        return None


def _tenant_rank(rule_tenant: str | None, tenant: str | None) -> int:
    rt = _normalize_lower(rule_tenant)
    tt = _normalize_lower(tenant)
    if rt is None:
        return 1
    if tt is not None and rt == tt:
        return 0
    return 2


class ObservationContextService:
    @staticmethod
    async def list_rules(
        db: AsyncSession,
        *,
        environment: str | None = None,
        include_inactive: bool = False,
    ) -> list[ObservationContextMap]:
        query = select(ObservationContextMap)
        if environment and environment != "all":
            env_key = _normalize_environment(environment)
            query = query.where(ObservationContextMap.environment.in_([env_key, "all"]))
        if not include_inactive:
            query = query.where(ObservationContextMap.is_active.is_(True))
        query = query.order_by(
            asc(ObservationContextMap.priority),
            asc(ObservationContextMap.id),
        )
        rows = (await db.execute(query)).scalars().all()
        return list(rows)

    @staticmethod
    async def create_rule(
        db: AsyncSession,
        *,
        environment: str,
        tenant: str | None,
        match_type: str,
        match_value: str,
        site: str | None,
        segment: str | None,
        priority: int,
        is_active: bool,
        notes: str | None,
    ) -> ObservationContextMap:
        normalized_match_type = _normalize_match_type(match_type)
        normalized_match_value = _normalize_match_value(normalized_match_type, match_value)
        model = ObservationContextMap(
            environment=_normalize_environment(environment),
            tenant=_normalize_lower(tenant),
            match_type=normalized_match_type,
            match_value=normalized_match_value,
            site=_normalize_text(site),
            segment=_normalize_text(segment),
            priority=int(priority),
            is_active=bool(is_active),
            notes=_normalize_text(notes),
        )
        db.add(model)
        await db.commit()
        await db.refresh(model)
        return model

    @staticmethod
    async def update_rule(
        db: AsyncSession,
        rule_id: int,
        *,
        environment: str | None = None,
        tenant: str | None = None,
        match_type: str | None = None,
        match_value: str | None = None,
        site: str | None = None,
        segment: str | None = None,
        priority: int | None = None,
        is_active: bool | None = None,
        notes: str | None = None,
    ) -> ObservationContextMap | None:
        rule = (
            await db.execute(
                select(ObservationContextMap).where(ObservationContextMap.id == int(rule_id))
            )
        ).scalar_one_or_none()
        if rule is None:
            return None

        if environment is not None:
            rule.environment = _normalize_environment(environment)
        if tenant is not None:
            rule.tenant = _normalize_lower(tenant)
        if match_type is not None:
            rule.match_type = _normalize_match_type(match_type)
        if match_value is not None:
            rule.match_value = _normalize_match_value(rule.match_type, match_value)
        if site is not None:
            rule.site = _normalize_text(site)
        if segment is not None:
            rule.segment = _normalize_text(segment)
        if priority is not None:
            rule.priority = int(priority)
        if is_active is not None:
            rule.is_active = bool(is_active)
        if notes is not None:
            rule.notes = _normalize_text(notes)

        await db.commit()
        await db.refresh(rule)
        return rule

    @staticmethod
    async def deactivate_rule(
        db: AsyncSession,
        rule_id: int,
    ) -> bool:
        rule = (
            await db.execute(
                select(ObservationContextMap).where(ObservationContextMap.id == int(rule_id))
            )
        ).scalar_one_or_none()
        if rule is None:
            return False
        rule.is_active = False
        await db.commit()
        return True

    @staticmethod
    async def resolve_context(
        db: AsyncSession,
        *,
        environment: str,
        tenant: str | None,
        payload_site: str | None,
        payload_segment: str | None,
        sensor_id: str | None,
        source_system: str | None,
        candidate_ips: list[str] | None = None,
        rules_cache: dict[str, list[ObservationContextMap]] | None = None,
    ) -> ResolvedObservationContext:
        site = _normalize_text(payload_site)
        segment = _normalize_text(payload_segment)
        if site and segment:
            return ResolvedObservationContext(
                site=site,
                segment=segment,
                classification_basis="payload",
                context_rule_id=None,
            )

        env_key = _normalize_environment(environment)
        cache_key = f"{env_key}:active"
        rules = None
        if rules_cache is not None:
            rules = rules_cache.get(cache_key)
        if rules is None:
            rules = await ObservationContextService.list_rules(
                db,
                environment=env_key,
                include_inactive=False,
            )
            if rules_cache is not None:
                rules_cache[cache_key] = rules

        selected_basis: ClassificationBasis = "unknown"
        selected_rule_id: int | None = None

        sensor_rule = ObservationContextService._pick_exact_rule(
            rules,
            match_type="sensor_id",
            match_value=sensor_id,
            tenant=tenant,
        )
        if sensor_rule:
            site, segment, selected_basis, selected_rule_id = ObservationContextService._merge_context_from_rule(
                site=site,
                segment=segment,
                rule=sensor_rule,
                basis="sensor_map",
                selected_basis=selected_basis,
                selected_rule_id=selected_rule_id,
            )

        source_rule = ObservationContextService._pick_exact_rule(
            rules,
            match_type="source_system",
            match_value=source_system,
            tenant=tenant,
        )
        if source_rule:
            site, segment, selected_basis, selected_rule_id = ObservationContextService._merge_context_from_rule(
                site=site,
                segment=segment,
                rule=source_rule,
                basis="source_system_map",
                selected_basis=selected_basis,
                selected_rule_id=selected_rule_id,
            )

        cidr_rule = ObservationContextService._pick_cidr_rule(
            rules,
            candidate_ips=candidate_ips or [],
            tenant=tenant,
        )
        if cidr_rule:
            site, segment, selected_basis, selected_rule_id = ObservationContextService._merge_context_from_rule(
                site=site,
                segment=segment,
                rule=cidr_rule,
                basis="cidr",
                selected_basis=selected_basis,
                selected_rule_id=selected_rule_id,
            )

        if not site and not segment:
            return ResolvedObservationContext(
                site=None,
                segment=None,
                classification_basis="unknown",
                context_rule_id=None,
            )

        return ResolvedObservationContext(
            site=site,
            segment=segment,
            classification_basis=selected_basis,
            context_rule_id=selected_rule_id,
        )

    @staticmethod
    def _merge_context_from_rule(
        *,
        site: str | None,
        segment: str | None,
        rule: ObservationContextMap,
        basis: ClassificationBasis,
        selected_basis: ClassificationBasis,
        selected_rule_id: int | None,
    ) -> tuple[str | None, str | None, ClassificationBasis, int | None]:
        new_site = site or _normalize_text(rule.site)
        new_segment = segment or _normalize_text(rule.segment)
        if (new_site != site or new_segment != segment) and selected_basis == "unknown":
            selected_basis = basis
            selected_rule_id = int(rule.id)
        return new_site, new_segment, selected_basis, selected_rule_id

    @staticmethod
    def _pick_exact_rule(
        rules: list[ObservationContextMap],
        *,
        match_type: str,
        match_value: str | None,
        tenant: str | None,
    ) -> ObservationContextMap | None:
        normalized_value = _normalize_match_value(match_type, match_value)
        if not normalized_value:
            return None

        best: ObservationContextMap | None = None
        best_rank = (99, 999999, 999999)
        for rule in rules:
            if rule.match_type != match_type:
                continue
            if _normalize_match_value(match_type, rule.match_value) != normalized_value:
                continue
            tenant_rank = _tenant_rank(rule.tenant, tenant)
            if tenant_rank >= 2:
                continue
            rank = (tenant_rank, int(rule.priority or 100), int(rule.id or 0))
            if rank < best_rank:
                best_rank = rank
                best = rule
        return best

    @staticmethod
    def _pick_cidr_rule(
        rules: list[ObservationContextMap],
        *,
        candidate_ips: list[str],
        tenant: str | None,
    ) -> ObservationContextMap | None:
        normalized_ips = [ip for ip in (_normalize_ip(value) for value in candidate_ips) if ip]
        if not normalized_ips:
            return None

        best: ObservationContextMap | None = None
        best_rank = (99, 999999, 999999, 999999)
        for rule in rules:
            if rule.match_type != "cidr":
                continue
            tenant_rank = _tenant_rank(rule.tenant, tenant)
            if tenant_rank >= 2:
                continue
            try:
                network = ip_network(str(rule.match_value), strict=False)
            except ValueError:
                continue
            if not any(ip_address(candidate) in network for candidate in normalized_ips):
                continue
            rank = (
                tenant_rank,
                -int(network.prefixlen),
                int(rule.priority or 100),
                int(rule.id or 0),
            )
            if rank < best_rank:
                best_rank = rank
                best = rule
        return best

    @staticmethod
    async def classify_asset_ip_by_cidr(
        db: AsyncSession,
        *,
        environment: str,
        tenant: str | None,
        ip_value: str | None,
        rules_cache: dict[str, list[ObservationContextMap]] | None = None,
    ) -> ResolvedObservationContext:
        return await ObservationContextService.resolve_context(
            db,
            environment=environment,
            tenant=tenant,
            payload_site=None,
            payload_segment=None,
            sensor_id=None,
            source_system=None,
            candidate_ips=[ip_value] if ip_value else [],
            rules_cache=rules_cache,
        )

    @staticmethod
    async def backfill_asset_observation_context(
        db: AsyncSession,
        *,
        environment: str = "all",
        limit: int = 5000,
    ) -> dict[str, int]:
        env_key = _normalize_environment(environment)
        query = select(AssetObservation).order_by(AssetObservation.observed_at.desc(), AssetObservation.id.desc())
        if env_key in {"prod", "lab"}:
            query = query.where(AssetObservation.environment == env_key)
        rows = (await db.execute(query.limit(max(1, int(limit))))).scalars().all()

        rules_cache: dict[str, list[ObservationContextMap]] = {}
        updated = 0
        classified_by_cidr = 0
        classified_by_sensor = 0
        classified_by_source = 0

        for observation in rows:
            context = await ObservationContextService.resolve_context(
                db,
                environment=observation.environment or "prod",
                tenant=observation.tenant,
                payload_site=observation.site,
                payload_segment=observation.segment,
                sensor_id=observation.sensor_id,
                source_system=observation.source_system,
                candidate_ips=[observation.src_ip, observation.dst_ip],
                rules_cache=rules_cache,
            )
            normalized_basis = context.classification_basis
            if (
                observation.site != context.site
                or observation.segment != context.segment
                or (observation.classification_basis or "unknown") != normalized_basis
                or observation.context_rule_id != context.context_rule_id
            ):
                observation.site = context.site
                observation.segment = context.segment
                observation.classification_basis = normalized_basis
                observation.context_rule_id = context.context_rule_id
                updated += 1

            if normalized_basis == "cidr":
                classified_by_cidr += 1
            elif normalized_basis == "sensor_map":
                classified_by_sensor += 1
            elif normalized_basis == "source_system_map":
                classified_by_source += 1

        await db.commit()
        return {
            "processed": len(rows),
            "updated": updated,
            "classified_by_cidr": classified_by_cidr,
            "classified_by_sensor_map": classified_by_sensor,
            "classified_by_source_system_map": classified_by_source,
        }
