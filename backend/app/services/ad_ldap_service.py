from __future__ import annotations

import ast
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable

from ldap3 import BASE, NONE, SUBTREE, Connection, Server, Tls
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.identity import Group, Identity


AD_USER_ATTRIBUTES = [
    "sAMAccountName",
    "userPrincipalName",
    "displayName",
    "mail",
    "distinguishedName",
    "adminCount",
    "lastLogonTimestamp",
    "pwdLastSet",
    "lockoutTime",
    "badPwdCount",
    "logonCount",
    "badPasswordTime",
    "accountExpires",
    "userAccountControl",
    "servicePrincipalName",
]

AD_GROUP_ATTRIBUTES = [
    "cn",
    "distinguishedName",
]


@dataclass
class DirectoryEntry:
    dn: str
    attributes: dict[str, Any]


class ActiveDirectoryLDAPService:
    ACCOUNTDISABLE = 0x0002
    SERVICE_ACCOUNT_PREFIXES = (
        "usrsvc",
        "svc_",
        "svc-",
        "sqlsvc",
        "appsvc",
        "gmsa",
    )
    SERVICE_ACCOUNT_DN_MARKERS = (
        "ou=t2-service accounts",
        "ou=service accounts",
        "ou=usuarios de servico",
        "ou=service-accounts",
    )

    @staticmethod
    def _build_tls() -> Tls:
        validate = ssl.CERT_REQUIRED if settings.AD_LDAP_VERIFY_TLS else ssl.CERT_NONE
        ca_cert_file = settings.AD_LDAP_CA_CERT_FILE.strip() or None
        return Tls(
            validate=validate,
            version=ssl.PROTOCOL_TLS_CLIENT,
            ca_certs_file=ca_cert_file,
        )

    @staticmethod
    def _build_server() -> Server:
        host = settings.AD_LDAP_HOST.strip()
        if not host:
            raise RuntimeError("AD_LDAP_HOST is required")

        return Server(
            host,
            port=int(settings.AD_LDAP_PORT),
            use_ssl=bool(settings.AD_LDAP_USE_SSL),
            tls=ActiveDirectoryLDAPService._build_tls(),
            # Avoid schema/bootstrap lookups that break rootDSE reads for some AD bind formats.
            get_info=NONE,
            connect_timeout=int(settings.AD_LDAP_CONNECT_TIMEOUT_SECONDS),
        )

    @staticmethod
    def _connection(*, require_directory_bind: bool) -> Connection:
        server = ActiveDirectoryLDAPService._build_server()
        bind_user = settings.AD_LDAP_BIND_USER.strip()
        bind_password = settings.AD_LDAP_BIND_PASSWORD

        if require_directory_bind and (not bind_user or not bind_password):
            raise RuntimeError(
                "Authenticated directory search requires AD_LDAP_BIND_USER and AD_LDAP_BIND_PASSWORD"
            )

        conn = Connection(
            server,
            user=bind_user or None,
            password=bind_password or None,
            receive_timeout=int(settings.AD_LDAP_RECEIVE_TIMEOUT_SECONDS),
            raise_exceptions=False,
        )

        if not conn.bind():
            raise RuntimeError(f"LDAP bind failed: {conn.result}")

        if settings.AD_LDAP_START_TLS and not settings.AD_LDAP_USE_SSL:
            if not conn.start_tls():
                raise RuntimeError(f"LDAP StartTLS failed: {conn.result}")

        return conn

    @staticmethod
    def _normalize_multi(value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return [ActiveDirectoryLDAPService._first_text(item) for item in value if ActiveDirectoryLDAPService._first_text(item)]
        text = str(value).strip()
        if text.startswith("[") and text.endswith("]"):
            try:
                parsed = ast.literal_eval(text)
            except Exception:
                parsed = None
            if isinstance(parsed, (list, tuple)):
                return [ActiveDirectoryLDAPService._first_text(item) for item in parsed if ActiveDirectoryLDAPService._first_text(item)]
        return [text] if text else []

    @staticmethod
    def _first_text(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, (list, tuple)):
            for item in value:
                text = ActiveDirectoryLDAPService._first_text(item)
                if text:
                    return text
            return ""
        text = str(value).strip()
        if not text:
            return ""
        if text.startswith("[") and text.endswith("]"):
            try:
                parsed = ast.literal_eval(text)
            except Exception:
                parsed = None
            if isinstance(parsed, (list, tuple)):
                return ActiveDirectoryLDAPService._first_text(parsed)
        return text

    @staticmethod
    def _normalized_key(value: Any) -> str:
        return ActiveDirectoryLDAPService._first_text(value).lower()

    @staticmethod
    def _pick_primary_identity(left: Identity, right: Identity) -> tuple[Identity, Identity]:
        if bool(left.glpi_id) != bool(right.glpi_id):
            return (left, right) if left.glpi_id else (right, left)
        if bool(left.dn) != bool(right.dn):
            return (left, right) if left.dn else (right, left)
        return (left, right) if left.id <= right.id else (right, left)

    @staticmethod
    def _merge_identity_records(target: Identity, source: Identity) -> None:
        target.tenant = target.tenant or source.tenant
        target.glpi_id = target.glpi_id or source.glpi_id
        target.username = ActiveDirectoryLDAPService._first_text(target.username) or ActiveDirectoryLDAPService._first_text(source.username)
        target.display_name = ActiveDirectoryLDAPService._first_text(source.display_name) or ActiveDirectoryLDAPService._first_text(target.display_name) or None
        target.email = ActiveDirectoryLDAPService._first_text(source.email) or ActiveDirectoryLDAPService._first_text(target.email) or None
        target.dn = ActiveDirectoryLDAPService._first_text(source.dn) or ActiveDirectoryLDAPService._first_text(target.dn) or None

        for field in (
            "admin_count",
            "last_logon_timestamp",
            "pwd_last_set",
            "lockout_time",
            "bad_pwd_count",
            "logon_count",
            "bad_password_time",
            "account_expires",
            "password_expiry",
            "risk_score",
        ):
            source_value = getattr(source, field, None)
            target_value = getattr(target, field, None)
            if source_value not in (None, 0):
                setattr(target, field, source_value)
            elif target_value is None:
                setattr(target, field, source_value)

        target.logon_workstation = source.logon_workstation or target.logon_workstation
        target.is_active = bool(source.is_active) if source.is_active is not None else bool(target.is_active)
        target.is_service_account = bool(target.is_service_account or source.is_service_account)
        target.requires_monitor = bool(target.requires_monitor if target.requires_monitor is not None else source.requires_monitor)
        if source.last_seen and (not target.last_seen or source.last_seen > target.last_seen):
            target.last_seen = source.last_seen

    @staticmethod
    async def _repair_legacy_wrapped_directory_values(db: AsyncSession, tenant: str) -> dict[str, int]:
        repaired_identities = 0
        merged_identities = 0
        repaired_groups = 0
        merged_groups = 0
        identities_to_delete: set[int] = set()
        groups_to_delete: set[int] = set()

        existing_identities = (
            await db.execute(select(Identity).where(Identity.tenant == tenant))
        ).scalars().all()
        primary_by_username: dict[str, Identity] = {}
        primary_by_dn: dict[str, Identity] = {}

        for identity in sorted(existing_identities, key=lambda item: (0 if item.glpi_id else 1, item.id)):
            if identity.id in identities_to_delete:
                continue

            raw_username = identity.username
            raw_display_name = identity.display_name
            raw_email = identity.email
            raw_dn = identity.dn

            clean_username = ActiveDirectoryLDAPService._first_text(identity.username) or str(identity.username or "").strip()
            clean_display_name = ActiveDirectoryLDAPService._first_text(identity.display_name) or None
            clean_email = ActiveDirectoryLDAPService._first_text(identity.email) or None
            clean_dn = ActiveDirectoryLDAPService._first_text(identity.dn) or None

            key_username = ActiveDirectoryLDAPService._normalized_key(clean_username)
            key_dn = ActiveDirectoryLDAPService._normalized_key(clean_dn)
            primary = primary_by_username.get(key_username) if key_username else None
            if primary is None and key_dn:
                primary = primary_by_dn.get(key_dn)

            if primary is not None and primary.id != identity.id:
                identity.username = raw_username
                identity.display_name = raw_display_name
                identity.email = raw_email
                identity.dn = raw_dn
                target, source = ActiveDirectoryLDAPService._pick_primary_identity(primary, identity)
                source.username = raw_username if source.id == identity.id else source.username
                source.display_name = raw_display_name if source.id == identity.id else source.display_name
                source.email = raw_email if source.id == identity.id else source.email
                source.dn = raw_dn if source.id == identity.id else source.dn
                if target.id == identity.id:
                    target.username = clean_username
                    target.display_name = clean_display_name
                    target.email = clean_email
                    target.dn = clean_dn
                ActiveDirectoryLDAPService._merge_identity_records(target, source)
                identities_to_delete.add(source.id)
                primary_by_username[ActiveDirectoryLDAPService._normalized_key(target.username)] = target
                if target.dn:
                    primary_by_dn[ActiveDirectoryLDAPService._normalized_key(target.dn)] = target
                merged_identities += 1
                continue

            identity.username = clean_username
            identity.display_name = clean_display_name
            identity.email = clean_email
            identity.dn = clean_dn

            if (
                clean_username != (str(raw_username or "").strip())
                or clean_display_name != (str(raw_display_name or "").strip() or None)
                or clean_email != (str(raw_email or "").strip() or None)
                or clean_dn != (str(raw_dn or "").strip() or None)
            ):
                repaired_identities += 1

            if key_username:
                primary_by_username[key_username] = identity
            if key_dn:
                primary_by_dn[key_dn] = identity

        if identities_to_delete:
            await db.execute(delete(Identity).where(Identity.id.in_(identities_to_delete)))

        existing_groups = (await db.execute(select(Group))).scalars().all()
        primary_groups_by_dn: dict[str, Group] = {}
        for group in sorted(existing_groups, key=lambda item: item.id):
            if group.id in groups_to_delete:
                continue

            raw_name = group.name
            raw_dn = group.dn
            clean_name = ActiveDirectoryLDAPService._first_text(group.name) or str(group.name or "").strip()
            clean_dn = ActiveDirectoryLDAPService._first_text(group.dn) or str(group.dn or "").strip()
            group.name = clean_name
            group.dn = clean_dn

            key_dn = ActiveDirectoryLDAPService._normalized_key(clean_dn)
            primary_group = primary_groups_by_dn.get(key_dn) if key_dn else None
            if primary_group is not None and primary_group.id != group.id:
                primary_group.name = clean_name or primary_group.name
                groups_to_delete.add(group.id)
                merged_groups += 1
                continue

            if clean_name != (str(raw_name or "").strip()) or clean_dn != (str(raw_dn or "").strip()):
                repaired_groups += 1

            if key_dn:
                primary_groups_by_dn[key_dn] = group

        if groups_to_delete:
            await db.execute(delete(Group).where(Group.id.in_(groups_to_delete)))

        await db.flush()
        return {
            "repaired_identities": repaired_identities,
            "merged_identities": merged_identities,
            "repaired_groups": repaired_groups,
            "merged_groups": merged_groups,
        }

    @staticmethod
    def _to_int(value: Any) -> int:
        if value in (None, "", [], {}):
            return 0
        if isinstance(value, list):
            return ActiveDirectoryLDAPService._to_int(value[0] if value else 0)
        try:
            return int(value)
        except Exception:
            return 0

    @staticmethod
    def _filetime_to_unix_seconds(value: Any) -> int:
        raw = ActiveDirectoryLDAPService._to_int(value)
        if raw <= 0 or raw >= 9223372036854775807:
            return 0
        return max(0, int((raw - 116444736000000000) // 10000000))

    @staticmethod
    def _is_account_enabled(user_account_control: Any) -> bool:
        return (ActiveDirectoryLDAPService._to_int(user_account_control) & ActiveDirectoryLDAPService.ACCOUNTDISABLE) == 0

    @staticmethod
    def _is_service_account(
        username: str,
        service_principal_names: Iterable[str],
        dn: str | None = None,
    ) -> bool:
        uname = str(username or "").strip().lower()
        if uname.endswith("$"):
            return True
        if any(uname.startswith(prefix) for prefix in ActiveDirectoryLDAPService.SERVICE_ACCOUNT_PREFIXES):
            return True
        normalized_dn = str(dn or "").strip().lower()
        if any(marker in normalized_dn for marker in ActiveDirectoryLDAPService.SERVICE_ACCOUNT_DN_MARKERS):
            return True
        return len([spn for spn in service_principal_names if str(spn).strip()]) > 0

    @staticmethod
    def _entry_attr(entry: dict[str, Any], key: str, default: Any = None) -> Any:
        attrs = entry.get("attributes") or {}
        return attrs.get(key, default)

    @staticmethod
    def _to_directory_entries(raw_entries: Iterable[dict[str, Any]]) -> list[DirectoryEntry]:
        entries: list[DirectoryEntry] = []
        for row in raw_entries:
            if row.get("type") != "searchResEntry":
                continue
            dn = str(row.get("dn") or "").strip()
            attrs = row.get("attributes") or {}
            if not dn:
                continue
            entries.append(DirectoryEntry(dn=dn, attributes=attrs))
        return entries

    @staticmethod
    def discover_root_dse() -> dict[str, Any]:
        conn = ActiveDirectoryLDAPService._connection(require_directory_bind=False)
        try:
            ok = conn.search(
                search_base="",
                search_filter="(objectClass=*)",
                search_scope=BASE,
                attributes=[
                    "defaultNamingContext",
                    "configurationNamingContext",
                    "rootDomainNamingContext",
                    "dnsHostName",
                    "supportedLDAPVersion",
                ],
            )
            if not ok or not conn.entries:
                raise RuntimeError(f"LDAP rootDSE read failed: {conn.result}")
            attrs = conn.entries[0].entry_attributes_as_dict
            return {
                "default_naming_context": attrs.get("defaultNamingContext"),
                "configuration_naming_context": attrs.get("configurationNamingContext"),
                "root_domain_naming_context": attrs.get("rootDomainNamingContext"),
                "dns_host_name": attrs.get("dnsHostName"),
                "supported_ldap_version": attrs.get("supportedLDAPVersion"),
            }
        finally:
            conn.unbind()

    @staticmethod
    def _resolve_base_dn(root_dse: dict[str, Any] | None = None) -> str:
        explicit = settings.AD_LDAP_BASE_DN.strip()
        if explicit:
            return explicit
        if root_dse and root_dse.get("default_naming_context"):
            return str(root_dse["default_naming_context"])
        raise RuntimeError("AD_LDAP_BASE_DN is empty and defaultNamingContext could not be discovered")

    @staticmethod
    def _resolve_group_base_dn(base_dn: str) -> str:
        explicit = settings.AD_LDAP_GROUP_BASE_DN.strip()
        return explicit or base_dn

    @staticmethod
    def probe_access(sample_limit: int | None = None) -> dict[str, Any]:
        root_dse = ActiveDirectoryLDAPService.discover_root_dse()
        base_dn = ActiveDirectoryLDAPService._resolve_base_dn(root_dse)
        group_base_dn = ActiveDirectoryLDAPService._resolve_group_base_dn(base_dn)
        limit = int(sample_limit or settings.AD_LDAP_SAMPLE_LIMIT or 10)

        summary: dict[str, Any] = {
            "host": settings.AD_LDAP_HOST,
            "port": int(settings.AD_LDAP_PORT),
            "use_ssl": bool(settings.AD_LDAP_USE_SSL),
            "start_tls": bool(settings.AD_LDAP_START_TLS),
            "verify_tls": bool(settings.AD_LDAP_VERIFY_TLS),
            "bind_mode": "simple" if settings.AD_LDAP_BIND_USER.strip() else "anonymous",
            "tenant": settings.AD_LDAP_TENANT,
            "base_dn": base_dn,
            "group_base_dn": group_base_dn,
            "root_dse": root_dse,
        }

        conn = ActiveDirectoryLDAPService._connection(
            require_directory_bind=bool(settings.AD_LDAP_BIND_USER.strip())
        )
        try:
            user_ok = conn.search(
                search_base=base_dn,
                search_filter=settings.AD_LDAP_USER_FILTER,
                search_scope=SUBTREE,
                attributes=AD_USER_ATTRIBUTES,
                size_limit=limit,
            )
            summary["user_search_ok"] = bool(user_ok)
            summary["user_search_result"] = dict(conn.result or {})
            summary["user_sample_count"] = len(conn.entries)
            summary["user_samples"] = [
                {
                    "dn": entry.entry_dn,
                    "sAMAccountName": ActiveDirectoryLDAPService._first_text(
                        entry.entry_attributes_as_dict.get("sAMAccountName")
                    ),
                    "displayName": ActiveDirectoryLDAPService._first_text(
                        entry.entry_attributes_as_dict.get("displayName")
                    ),
                }
                for entry in conn.entries[:limit]
            ]

            group_ok = conn.search(
                search_base=group_base_dn,
                search_filter=settings.AD_LDAP_GROUP_FILTER,
                search_scope=SUBTREE,
                attributes=AD_GROUP_ATTRIBUTES,
                size_limit=limit,
            )
            summary["group_search_ok"] = bool(group_ok)
            summary["group_search_result"] = dict(conn.result or {})
            summary["group_sample_count"] = len(conn.entries)
            summary["group_samples"] = [
                {
                    "dn": entry.entry_dn,
                    "cn": ActiveDirectoryLDAPService._first_text(entry.entry_attributes_as_dict.get("cn")),
                }
                for entry in conn.entries[:limit]
            ]
        finally:
            conn.unbind()

        return summary

    @staticmethod
    def _paged_search(conn: Connection, base_dn: str, search_filter: str, attributes: list[str]) -> list[DirectoryEntry]:
        raw_entries = conn.extend.standard.paged_search(
            search_base=base_dn,
            search_filter=search_filter,
            search_scope=SUBTREE,
            attributes=attributes,
            paged_size=max(50, int(settings.AD_LDAP_PAGE_SIZE)),
            generator=False,
            size_limit=max(0, int(settings.AD_LDAP_SIZE_LIMIT)),
        )
        return ActiveDirectoryLDAPService._to_directory_entries(raw_entries)

    @staticmethod
    async def sync_directory(db: AsyncSession, *, dry_run: bool = False) -> dict[str, Any]:
        conn = ActiveDirectoryLDAPService._connection(require_directory_bind=True)
        try:
            root_dse = ActiveDirectoryLDAPService.discover_root_dse()
            base_dn = ActiveDirectoryLDAPService._resolve_base_dn(root_dse)
            group_base_dn = ActiveDirectoryLDAPService._resolve_group_base_dn(base_dn)
            repair_stats = await ActiveDirectoryLDAPService._repair_legacy_wrapped_directory_values(db, settings.AD_LDAP_TENANT.strip().lower() or "dtic")

            user_entries = ActiveDirectoryLDAPService._paged_search(
                conn,
                base_dn,
                settings.AD_LDAP_USER_FILTER,
                AD_USER_ATTRIBUTES,
            )
            group_entries = ActiveDirectoryLDAPService._paged_search(
                conn,
                group_base_dn,
                settings.AD_LDAP_GROUP_FILTER,
                AD_GROUP_ATTRIBUTES,
            )

            tenant = settings.AD_LDAP_TENANT.strip().lower() or "dtic"
            now = datetime.now(timezone.utc)

            existing_identities = (
                await db.execute(select(Identity).where(Identity.tenant == tenant))
            ).scalars().all()
            by_username = {
                ActiveDirectoryLDAPService._normalized_key(identity.username): identity
                for identity in existing_identities
                if ActiveDirectoryLDAPService._normalized_key(identity.username)
            }
            by_dn = {
                ActiveDirectoryLDAPService._normalized_key(identity.dn): identity
                for identity in existing_identities
                if ActiveDirectoryLDAPService._normalized_key(identity.dn)
            }

            existing_groups = (await db.execute(select(Group))).scalars().all()
            groups_by_dn = {
                ActiveDirectoryLDAPService._normalized_key(group.dn): group
                for group in existing_groups
                if ActiveDirectoryLDAPService._normalized_key(group.dn)
            }

            created_identities = 0
            updated_identities = 0
            skipped_users = 0

            for entry in user_entries:
                username = ActiveDirectoryLDAPService._first_text(entry.attributes.get("sAMAccountName"))
                dn = ActiveDirectoryLDAPService._first_text(entry.attributes.get("distinguishedName") or entry.dn)
                if not username or not dn:
                    skipped_users += 1
                    continue

                uac = entry.attributes.get("userAccountControl")
                is_active = ActiveDirectoryLDAPService._is_account_enabled(uac)
                if not settings.AD_LDAP_INCLUDE_DISABLED and not is_active:
                    skipped_users += 1
                    continue

                identity = (
                    by_username.get(ActiveDirectoryLDAPService._normalized_key(username))
                    or by_dn.get(ActiveDirectoryLDAPService._normalized_key(dn))
                )
                if identity is None:
                    identity = Identity(
                        tenant=tenant,
                        username=username,
                    )
                    db.add(identity)
                    created_identities += 1
                else:
                    updated_identities += 1

                service_principal_names = ActiveDirectoryLDAPService._normalize_multi(
                    entry.attributes.get("servicePrincipalName")
                )
                identity.tenant = tenant
                identity.username = username
                identity.display_name = ActiveDirectoryLDAPService._first_text(entry.attributes.get("displayName")) or None
                identity.email = ActiveDirectoryLDAPService._first_text(entry.attributes.get("mail")) or None
                identity.dn = dn
                identity.admin_count = ActiveDirectoryLDAPService._to_int(entry.attributes.get("adminCount"))
                identity.last_logon_timestamp = ActiveDirectoryLDAPService._filetime_to_unix_seconds(
                    entry.attributes.get("lastLogonTimestamp")
                )
                identity.pwd_last_set = ActiveDirectoryLDAPService._filetime_to_unix_seconds(
                    entry.attributes.get("pwdLastSet")
                )
                identity.is_active = is_active
                identity.lockout_time = ActiveDirectoryLDAPService._filetime_to_unix_seconds(
                    entry.attributes.get("lockoutTime")
                )
                identity.bad_pwd_count = ActiveDirectoryLDAPService._to_int(entry.attributes.get("badPwdCount"))
                identity.logon_count = ActiveDirectoryLDAPService._to_int(entry.attributes.get("logonCount"))
                identity.bad_password_time = ActiveDirectoryLDAPService._filetime_to_unix_seconds(
                    entry.attributes.get("badPasswordTime")
                )
                identity.account_expires = ActiveDirectoryLDAPService._filetime_to_unix_seconds(
                    entry.attributes.get("accountExpires")
                )
                identity.is_service_account = ActiveDirectoryLDAPService._is_service_account(
                    username,
                    service_principal_names,
                    dn,
                )
                identity.last_seen = now

                by_username[ActiveDirectoryLDAPService._normalized_key(username)] = identity
                by_dn[ActiveDirectoryLDAPService._normalized_key(dn)] = identity

            created_groups = 0
            updated_groups = 0
            for entry in group_entries:
                dn = ActiveDirectoryLDAPService._first_text(entry.attributes.get("distinguishedName") or entry.dn)
                name = ActiveDirectoryLDAPService._first_text(entry.attributes.get("cn"))
                if not dn or not name:
                    continue
                group = groups_by_dn.get(ActiveDirectoryLDAPService._normalized_key(dn))
                if group is None:
                    group = Group(dn=dn, name=name)
                    db.add(group)
                    groups_by_dn[ActiveDirectoryLDAPService._normalized_key(dn)] = group
                    created_groups += 1
                else:
                    group.name = name
                    updated_groups += 1

            if dry_run:
                await db.rollback()
            else:
                await db.commit()

            return {
                "tenant": tenant,
                "host": settings.AD_LDAP_HOST,
                "port": int(settings.AD_LDAP_PORT),
                "base_dn": base_dn,
                "group_base_dn": group_base_dn,
                "dry_run": dry_run,
                "users_seen": len(user_entries),
                "users_created": created_identities,
                "users_updated": updated_identities,
                "users_skipped": skipped_users,
                "groups_seen": len(group_entries),
                "groups_created": created_groups,
                "groups_updated": updated_groups,
                "repair_stats": repair_stats,
            }
        finally:
            conn.unbind()
