from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset, AssetInterface, AssetInterfaceIP
from app.models.observation import AssetIdentifier
from app.schemas.identity import AssetIdentitySignals as AssetMatchSignals

if TYPE_CHECKING:
    from app.schemas.identity import AssetIdentitySignals

@dataclass
class AssetMatchResult:
    asset: Asset | None
    status: str
    confidence: int
    reason: str
    metadata: dict | None = None


def _normalize_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _normalize_lower(value: str | None) -> str | None:
    text = _normalize_text(value)
    if text is None:
        return None
    return text.lower()


def _normalized_mac_sql(column):
    return func.lower(func.replace(func.replace(func.replace(column, ":", ""), "-", ""), ".", ""))


class AssetMatchService:
    @staticmethod
    async def resolve_asset(
        db: AsyncSession,
        signals: AssetMatchSignals,
    ) -> AssetMatchResult:
        """
        Resolves an asset based on identity signals using a weighted scoring system
        and source-based trust multipliers.
        """
        candidate_scores: dict[int, float] = {}
        candidate_reasons: dict[int, set[str]] = {}
        
        # Source trust multiplier (Quality factor)
        trust_multiplier = signals.get_source_trust_multiplier()

        # 1. MAC ADDRESS MATCHING (Highest Confidence)
        if signals.mac_address:
            normalized_mac = signals.normalized_mac
            
            # Check Identity Registry (historical evidence)
            AssetMatchService._register_matches(
                candidate_scores,
                candidate_reasons,
                await AssetMatchService._find_by_identifier(db, "mac", normalized_mac),
                "identifier_mac",
                100 * trust_multiplier,
            )
            
            # Check direct and interface MACs
            direct_mac_ids, interface_mac_ids = await AssetMatchService._find_by_asset_mac(db, normalized_mac)
            AssetMatchService._register_matches(
                candidate_scores,
                candidate_reasons,
                direct_mac_ids,
                "asset_mac",
                95 * trust_multiplier,
            )
            AssetMatchService._register_matches(
                candidate_scores,
                candidate_reasons,
                interface_mac_ids,
                "interface_mac",
                85 * trust_multiplier,
            )

        # 2. IP ADDRESS MATCHING
        if signals.primary_ip:
            ip_str = str(signals.primary_ip)
            
            AssetMatchService._register_matches(
                candidate_scores,
                candidate_reasons,
                await AssetMatchService._find_by_identifier(db, "ip", ip_str),
                "identifier_ip",
                90 * trust_multiplier,
            )
            
            direct_ip_ids, interface_ip_ids = await AssetMatchService._find_by_ip(db, ip_str)
            AssetMatchService._register_matches(
                candidate_scores,
                candidate_reasons,
                direct_ip_ids,
                "asset_ip",
                85 * trust_multiplier,
            )
            AssetMatchService._register_matches(
                candidate_scores,
                candidate_reasons,
                interface_ip_ids,
                "interface_ip",
                55 * trust_multiplier,
            )

        # 3. HOSTNAME / FQDN MATCHING
        hostname_like = signals.fqdn or signals.hostname or signals.asset_hint
        if hostname_like:
            if signals.fqdn:
                AssetMatchService._register_matches(
                    candidate_scores,
                    candidate_reasons,
                    await AssetMatchService._find_by_identifier(db, "fqdn", signals.fqdn),
                    "identifier_fqdn",
                    75 * trust_multiplier,
                )
            
            if signals.hostname or signals.asset_hint:
                AssetMatchService._register_matches(
                    candidate_scores,
                    candidate_reasons,
                    await AssetMatchService._find_by_identifier(db, "hostname", signals.hostname or signals.asset_hint),
                    "identifier_hostname",
                    70 * trust_multiplier,
                )
            
            AssetMatchService._register_matches(
                candidate_scores,
                candidate_reasons,
                await AssetMatchService._find_by_hostname(db, hostname_like),
                "asset_hostname",
                65 * trust_multiplier,
            )

        # 4. TENANT FILTERING (Security Constraint)
        if signals.tenant and candidate_scores:
            tenant_candidate_ids = await AssetMatchService._filter_candidates_by_tenant(
                db,
                candidate_ids=set(candidate_scores.keys()),
                tenant=signals.tenant,
            )
            
            # Keep only candidates matching the tenant
            candidate_scores = {
                asset_id: score
                for asset_id, score in candidate_scores.items()
                if asset_id in tenant_candidate_ids
            }
            candidate_reasons = {
                asset_id: reasons
                for asset_id, reasons in candidate_reasons.items()
                if asset_id in tenant_candidate_ids
            }

        if not candidate_scores:
            return AssetMatchResult(asset=None, status="unresolved", confidence=0, reason="no_candidate_found")

        # RANKING & DECISION
        ranked = sorted(candidate_scores.items(), key=lambda item: item[1], reverse=True)
        best_asset_id, best_score = ranked[0]
        
        # Check for ambiguity (ties)
        tie_break_reason: str | None = None
        if len(ranked) > 1 and ranked[1][1] == best_score:
            top_ids = [asset_id for asset_id, score in ranked if score == best_score]
            tied_asset_id, tie_break_reason = await AssetMatchService._break_score_tie(
                db,
                top_asset_ids=top_ids,
                signals=signals,
            )
            if tied_asset_id is None:
                return AssetMatchResult(
                    asset=None,
                    status="ambiguous",
                    confidence=int(best_score),
                    reason="multiple_candidates_same_score",
                    metadata={"candidates": ranked}
                )
            best_asset_id = tied_asset_id

        # FETCH RESULT
        asset = (await db.execute(select(Asset).where(Asset.id == best_asset_id))).scalar_one()
        reasons = ",".join(sorted(candidate_reasons.get(best_asset_id, set())))
        if tie_break_reason:
            reasons = f"{reasons},tie_breaker:{tie_break_reason}" if reasons else f"tie_breaker:{tie_break_reason}"
        
        return AssetMatchResult(
            asset=asset,
            status="matched",
            confidence=int(min(best_score, 99)),
            reason=f"matched_by:{reasons}",
            metadata={
                "source_trust": trust_multiplier,
                "all_scores": ranked[:5]
            }
        )

    @staticmethod
    async def _find_by_identifier(db: AsyncSession, identifier_type: str, value: str | None) -> set[int]:
        normalized = _normalize_text(value)
        if normalized is None:
            return set()
        rows = await db.execute(
            select(AssetIdentifier.asset_id).where(
                AssetIdentifier.identifier_type == identifier_type,
                AssetIdentifier.identifier_value_normalized == normalized,
                AssetIdentifier.is_active.is_(True),
            )
        )
        return set(rows.scalars().all())

    @staticmethod
    async def _find_by_ip(db: AsyncSession, value: str) -> tuple[set[int], set[int]]:
        direct_ids: set[int] = set()
        interface_ids: set[int] = set()

        rows = await db.execute(select(Asset.id).where(Asset.ip == value))
        direct_ids.update(rows.scalars().all())

        rows = await db.execute(
            select(AssetInterface.asset_id)
            .join(AssetInterfaceIP, AssetInterface.id == AssetInterfaceIP.interface_id)
            .where(AssetInterfaceIP.ip == value)
        )
        interface_ids.update(rows.scalars().all())
        return direct_ids, interface_ids

    @staticmethod
    async def _find_by_asset_mac(db: AsyncSession, value: str | None) -> tuple[set[int], set[int]]:
        if not value:
            return set(), set()
            
        direct_ids: set[int] = set()
        interface_ids: set[int] = set()

        rows = await db.execute(
            select(Asset.id).where(_normalized_mac_sql(Asset.mac_address) == value)
        )
        direct_ids.update(rows.scalars().all())

        rows = await db.execute(
            select(AssetInterface.asset_id).where(_normalized_mac_sql(AssetInterface.mac_address) == value)
        )
        interface_ids.update(rows.scalars().all())
        return direct_ids, interface_ids

    @staticmethod
    async def _find_by_hostname(db: AsyncSession, value: str) -> set[int]:
        normalized = _normalize_lower(value)
        if normalized is None:
            return set()

        rows = await db.execute(
            select(Asset.id).where(
                or_(
                    func.lower(Asset.hostname) == normalized,
                    func.lower(Asset.name) == normalized,
                )
            )
        )
        return set(rows.scalars().all())

    @staticmethod
    async def _filter_candidates_by_tenant(
        db: AsyncSession,
        *,
        candidate_ids: set[int],
        tenant: str | None,
    ) -> set[int]:
        normalized_tenant = _normalize_lower(tenant)
        if normalized_tenant is None or not candidate_ids:
            return set()
        rows = await db.execute(
            select(Asset.id).where(
                Asset.id.in_(list(candidate_ids)),
                func.lower(func.trim(Asset.tenant)) == normalized_tenant,
            )
        )
        return set(int(asset_id) for asset_id in rows.scalars().all())

    @staticmethod
    async def _break_score_tie(
        db: AsyncSession,
        *,
        top_asset_ids: list[int],
        signals: AssetMatchSignals,
    ) -> tuple[int | None, str | None]:
        if not top_asset_ids:
            return None, None
        if len(top_asset_ids) == 1:
            return int(top_asset_ids[0]), "single_candidate"

        def _ordered_pick(query):
            return query.order_by(Asset.last_seen.desc().nullslast(), Asset.id.asc()).limit(1)

        if signals.primary_ip:
            ip_str = str(signals.primary_ip)
            row = (
                await db.execute(
                    _ordered_pick(
                        select(Asset.id).where(
                            Asset.id.in_(top_asset_ids),
                            Asset.ip == ip_str,
                        )
                    )
                )
            ).scalar_one_or_none()
            if row is not None:
                return int(row), "exact_primary_ip_last_seen"

        if signals.mac_address:
            normalized_mac = signals.normalized_mac
            row = (
                await db.execute(
                    _ordered_pick(
                        select(Asset.id).where(
                            Asset.id.in_(top_asset_ids),
                            _normalized_mac_sql(Asset.mac_address) == normalized_mac,
                        )
                    )
                )
            ).scalar_one_or_none()
            if row is not None:
                return int(row), "exact_mac_last_seen"

        hostname_like = _normalize_lower(signals.fqdn or signals.hostname or signals.asset_hint)
        if hostname_like:
            row = (
                await db.execute(
                    _ordered_pick(
                        select(Asset.id).where(
                            Asset.id.in_(top_asset_ids),
                            or_(
                                func.lower(Asset.hostname) == hostname_like,
                                func.lower(Asset.name) == hostname_like,
                            ),
                        )
                    )
                )
            ).scalar_one_or_none()
            if row is not None:
                return int(row), "exact_hostname_last_seen"

        # Fallback to last seen
        row = (
            await db.execute(
                _ordered_pick(select(Asset.id).where(Asset.id.in_(top_asset_ids)))
            )
        ).scalar_one_or_none()
        if row is not None:
            return int(row), "last_seen_fallback"

        return None, None

    @staticmethod
    def _register_matches(
        candidate_scores: dict[int, float],
        candidate_reasons: dict[int, set[str]],
        asset_ids: set[int],
        reason: str,
        score: float,
    ) -> None:
        for asset_id in asset_ids:
            candidate_scores[asset_id] = candidate_scores.get(asset_id, 0.0) + score
            candidate_reasons.setdefault(asset_id, set()).add(reason)
