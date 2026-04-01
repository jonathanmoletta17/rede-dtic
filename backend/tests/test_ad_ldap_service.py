from app.services.ad_ldap_service import ActiveDirectoryLDAPService


def test_filetime_to_unix_seconds_handles_zero_and_max():
    assert ActiveDirectoryLDAPService._filetime_to_unix_seconds(0) == 0
    assert ActiveDirectoryLDAPService._filetime_to_unix_seconds("0") == 0
    assert ActiveDirectoryLDAPService._filetime_to_unix_seconds(9223372036854775807) == 0


def test_filetime_to_unix_seconds_converts_windows_epoch():
    # 2026-03-17T00:00:00Z in Windows FILETIME
    assert ActiveDirectoryLDAPService._filetime_to_unix_seconds(134181792000000000) == 1773705600


def test_account_enabled_and_service_account_helpers():
    assert ActiveDirectoryLDAPService._is_account_enabled(512) is True
    assert ActiveDirectoryLDAPService._is_account_enabled(514) is False
    assert ActiveDirectoryLDAPService._is_service_account("svc_sql$", []) is True
    assert ActiveDirectoryLDAPService._is_service_account("svc_xdr", ["HTTP/app"]) is True
    assert ActiveDirectoryLDAPService._is_service_account(
        "USRSVCGLPI",
        [],
        "CN=USRSVCGLPI,OU=T2-Service Accounts,OU=Tier 2,OU=Admin,DC=EXAMPLE,DC=ORG",
    ) is True
    assert ActiveDirectoryLDAPService._is_service_account("usuario", []) is False


def test_first_text_and_normalized_key_handle_list_wrappers():
    assert ActiveDirectoryLDAPService._first_text(["administrator"]) == "administrator"
    assert ActiveDirectoryLDAPService._first_text("['administrator']") == "administrator"
    assert ActiveDirectoryLDAPService._normalized_key("['CN=User,DC=EXAMPLE,DC=ORG']") == "cn=user,dc=example,dc=org"
    assert ActiveDirectoryLDAPService._normalize_multi("['HTTP/app', 'HOST/app']") == ["HTTP/app", "HOST/app"]
