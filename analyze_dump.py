#!/usr/bin/env python3
import argparse
import csv
import json
import re
import time
from pathlib import Path


BASE_DIR_RE = re.compile(r"^(https?)___(.+)_([0-9]+)$")
STATUS_RE = re.compile(r"^HTTP/\\S+\\s+(\\d{3})\\b")
HOST_PORT_RE = re.compile(r"^[^:\\s]+:\\d+$")


def decode_base_dir(name):
    match = BASE_DIR_RE.match(name)
    if not match:
        return name
    scheme, host, port = match.groups()
    return f"{scheme}://{host}:{port}"


def read_text(path):
    return path.read_bytes().decode("utf-8", errors="replace")


def get_nested(obj, keys, default=None):
    cur = obj
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def as_number(value):
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return value
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def redact_value(value, keep_start=4, keep_end=3):
    if value is None:
        return None
    text = str(value)
    if len(text) <= keep_start + keep_end:
        return "*" * len(text)
    return text[:keep_start] + "***" + text[-keep_end:]


def redact_email(value):
    if value is None:
        return None
    text = str(value)
    if "@" not in text:
        return redact_value(text)
    local, domain = text.split("@", 1)
    if len(local) <= 2:
        local = local[:1] + "*"
    else:
        local = local[0] + "***" + local[-1]
    return f"{local}@{domain}"


def stringify_proxy(value):
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if isinstance(value.get("url"), str):
            return value["url"]
        host = value.get("host") or value.get("hostname")
        port = value.get("port")
        if host and port:
            return f"{host}:{port}"
    return None


def extract_proxy_values(obj, collector):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if "proxy" in key.lower():
                proxy_value = stringify_proxy(value)
                if proxy_value:
                    collector.add(proxy_value)
            extract_proxy_values(value, collector)
    elif isinstance(obj, list):
        for item in obj:
            extract_proxy_values(item, collector)


def parse_headers(path):
    status_code = None
    headers = {}
    for line in read_text(path).splitlines():
        if status_code is None:
            match = STATUS_RE.match(line.strip())
            if match:
                status_code = int(match.group(1))
                continue
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip().lower()] = value.strip()
    return status_code, headers


def new_host(host_key):
    return {
        "host_key": host_key,
        "base_url": decode_base_dir(host_key),
        "meta": {},
        "stats": {"bodies": 0, "headers": 0, "errors": 0},
        "endpoints": {},
        "proxies": set(),
        "api_keys": [],
        "accounts": [],
        "refresh_tokens": [],
        "users_count": 0,
        "dashboard": None,
        "errors": [],
    }


def parse_meta(path):
    meta = {}
    for line in read_text(path).splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        meta[key.strip()] = value.strip().strip('"')
    return meta


def parse_proxy_file(path, include_sensitive):
    lines = [line.strip() for line in read_text(path).splitlines() if line.strip()]
    entries = []
    if len(lines) % 3 == 0 and lines and HOST_PORT_RE.match(lines[0]):
        for idx in range(0, len(lines), 3):
            host = lines[idx]
            user = lines[idx + 1] if idx + 1 < len(lines) else ""
            password = lines[idx + 2] if idx + 2 < len(lines) else ""
            entry = {
                "host": host,
                "username": user if include_sensitive else redact_value(user),
                "password": password if include_sensitive else redact_value(password),
            }
            entries.append(entry)
    else:
        for line in lines:
            entry = {"raw": line if include_sensitive else redact_value(line)}
            entries.append(entry)
    return entries


def summarize_errors(host, endpoint, status_code, payload, path):
    error = None
    message = None
    if isinstance(payload, dict):
        error = payload.get("error")
        message = payload.get("message")
        if payload.get("success") is False and not error:
            error = "success=false"
    elif isinstance(payload, str):
        error = "invalid_json"
        message = payload[:200]
    if status_code and status_code >= 400 and not error:
        error = f"http_{status_code}"
    if error or message:
        host["stats"]["errors"] += 1
        host["errors"].append(
            {
                "host": host["host_key"],
                "endpoint": endpoint,
                "status": status_code,
                "error": error,
                "message": message,
                "body_path": str(path),
            }
        )


def extract_api_keys(items, host_key, endpoint, include_sensitive):
    rows = []
    for item in items:
        if not isinstance(item, dict):
            continue
        usage_total = get_nested(item, ["usage", "total"], {})
        total_cost = usage_total.get("cost")
        if total_cost is None:
            total_cost = item.get("totalCost")
        row = {
            "host": host_key,
            "endpoint": endpoint,
            "id": item.get("id"),
            "name": item.get("name"),
            "is_active": item.get("isActive"),
            "permissions": item.get("permissions"),
            "expires_at": item.get("expiresAt"),
            "last_used_at": item.get("lastUsedAt"),
            "created_at": item.get("createdAt"),
            "owner_display_name": item.get("ownerDisplayName"),
            "total_cost": as_number(total_cost),
            "total_requests": as_number(usage_total.get("requests")),
            "total_tokens": as_number(usage_total.get("tokens") or usage_total.get("allTokens")),
        }
        if not include_sensitive:
            row["name"] = redact_value(row["name"])
        rows.append(row)
    return rows


def extract_accounts(items, host_key, endpoint, include_sensitive):
    rows = []
    for item in items:
        if not isinstance(item, dict):
            continue
        usage_total = get_nested(item, ["usage", "total"], {})
        email = item.get("email")
        if not email:
            email = get_nested(item, ["subscriptionInfo", "email"])
        proxy_value = stringify_proxy(item.get("proxy"))
        row = {
            "host": host_key,
            "endpoint": endpoint,
            "id": item.get("id"),
            "name": item.get("name"),
            "platform": item.get("platform"),
            "account_type": item.get("accountType"),
            "status": item.get("status"),
            "is_active": item.get("isActive"),
            "email": email if include_sensitive else redact_email(email),
            "proxy": proxy_value,
            "error_message": item.get("errorMessage"),
            "last_used_at": item.get("lastUsedAt"),
            "last_refresh_at": item.get("lastRefreshAt"),
            "expires_at": item.get("expiresAt"),
            "rate_limited": get_nested(item, ["rateLimitStatus", "isRateLimited"]),
            "total_cost": as_number(usage_total.get("cost")),
            "total_requests": as_number(usage_total.get("requests")),
            "total_tokens": as_number(usage_total.get("tokens") or usage_total.get("allTokens")),
        }
        if not include_sensitive:
            row["name"] = redact_value(row["name"])
        rows.append(row)
    return rows


def sanitize_meta(meta, include_sensitive):
    if include_sensitive:
        return dict(meta)
    sanitized = dict(meta)
    if "TOKEN" in sanitized:
        sanitized["TOKEN"] = redact_value(sanitized["TOKEN"])
    return sanitized


def sanitize_tokens(tokens, include_sensitive):
    if include_sensitive:
        return list(tokens)
    return [redact_value(token) for token in tokens]


def render_summary(hosts, global_proxies, proxy_file_entries, include_sensitive):
    lines = []
    lines.append(f"GeneratedAtUTC: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}")
    lines.append(f"Hosts: {len(hosts)}")
    lines.append(f"UniqueProxies: {len(global_proxies)}")
    if proxy_file_entries:
        lines.append(f"ProxyFileEntries: {len(proxy_file_entries)}")
    for host_key, host in sorted(hosts.items()):
        lines.append("")
        lines.append(f"Host: {host['base_url']}")
        lines.append(
            f"  Bodies: {host['stats']['bodies']} Headers: {host['stats']['headers']} Errors: {host['stats']['errors']}"
        )
        if host.get("meta"):
            token = host["meta"].get("TOKEN")
            token_display = token if include_sensitive else redact_value(token)
            lines.append(
                f"  Meta: BASE_URL={host['meta'].get('BASE_URL')} TOKEN={token_display} GENERATED_AT={host['meta'].get('GENERATED_AT')}"
            )
        if host["refresh_tokens"]:
            token_display = host["refresh_tokens"][0]
            if not include_sensitive:
                token_display = redact_value(token_display)
            lines.append(f"  RefreshToken: {token_display}")
        if host["dashboard"]:
            overview = host["dashboard"].get("overview", {})
            total_tokens = overview.get("totalTokensUsed")
            total_requests = overview.get("totalRequestsUsed")
            lines.append(f"  Dashboard: totalTokensUsed={total_tokens} totalRequestsUsed={total_requests}")
        if host["api_keys"]:
            active = sum(1 for item in host["api_keys"] if item.get("is_active"))
            lines.append(f"  ApiKeys: {len(host['api_keys'])} active={active}")
        if host["accounts"]:
            platforms = {}
            for item in host["accounts"]:
                key = item.get("platform") or "unknown"
                platforms[key] = platforms.get(key, 0) + 1
            platform_summary = ", ".join(f"{k}={v}" for k, v in sorted(platforms.items()))
            lines.append(f"  Accounts: {len(host['accounts'])} ({platform_summary})")
        if host["errors"]:
            lines.append(f"  Errors: {len(host['errors'])}")
    lines.append("")
    return "\n".join(lines)


def write_csv(path, fieldnames, rows):
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def main():
    parser = argparse.ArgumentParser(description="Extract useful signals from dump files.")
    parser.add_argument("--root", default=None, help="Root directory containing dump files.")
    parser.add_argument("--out", default="out", help="Output directory.")
    parser.add_argument("--include-sensitive", action="store_true", help="Include tokens/emails in outputs.")
    args = parser.parse_args()

    script_dir = Path(__file__).resolve().parent
    default_root = script_dir / "data"
    root = Path(args.root) if args.root else (default_root if default_root.is_dir() else Path.cwd())
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    hosts = {}
    global_proxies = set()

    proxy_file_entries = []
    proxy_file = root / "proxy"
    if proxy_file.is_file():
        proxy_file_entries = parse_proxy_file(proxy_file, args.include_sensitive)
        for entry in proxy_file_entries:
            if "host" in entry:
                global_proxies.add(entry["host"])
            elif "raw" in entry and isinstance(entry["raw"], str) and HOST_PORT_RE.match(entry["raw"]):
                global_proxies.add(entry["raw"])

    for path in root.rglob("meta.txt"):
        rel = path.relative_to(root)
        if len(rel.parts) < 2:
            continue
        host_key = rel.parts[0]
        host = hosts.setdefault(host_key, new_host(host_key))
        host["meta"].update(parse_meta(path))

    for path in root.rglob("*.headers.txt"):
        rel = path.relative_to(root)
        if len(rel.parts) < 2:
            continue
        host_key = rel.parts[0]
        endpoint = "/".join(rel.parts[1:])
        if endpoint.endswith(".headers.txt"):
            endpoint = endpoint[: -len(".headers.txt")]
        host = hosts.setdefault(host_key, new_host(host_key))
        host["stats"]["headers"] += 1
        status_code, headers = parse_headers(path)
        endpoint_info = host["endpoints"].setdefault(endpoint, {})
        endpoint_info["status"] = status_code
        endpoint_info["headers"] = headers

    for path in root.rglob("*.body"):
        rel = path.relative_to(root)
        if len(rel.parts) < 2:
            continue
        host_key = rel.parts[0]
        endpoint = "/".join(rel.parts[1:])
        if endpoint.endswith(".body"):
            endpoint = endpoint[: -len(".body")]
        host = hosts.setdefault(host_key, new_host(host_key))
        host["stats"]["bodies"] += 1

        endpoint_info = host["endpoints"].setdefault(endpoint, {})
        status_code = endpoint_info.get("status")

        text = read_text(path)
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            payload = text

        summarize_errors(host, endpoint, status_code, payload, path)

        if isinstance(payload, dict):
            extract_proxy_values(payload, host["proxies"])

        if endpoint.startswith("admin/api-keys"):
            data = payload.get("data") if isinstance(payload, dict) else None
            if isinstance(data, list):
                host["api_keys"].extend(extract_api_keys(data, host_key, endpoint, args.include_sensitive))
        elif endpoint.startswith("admin/") and endpoint.endswith("-accounts"):
            data = payload.get("data") if isinstance(payload, dict) else None
            if isinstance(data, list):
                host["accounts"].extend(extract_accounts(data, host_key, endpoint, args.include_sensitive))
        elif endpoint == "admin/dashboard":
            if isinstance(payload, dict):
                host["dashboard"] = payload.get("data") or {}
        elif endpoint == "web/refresh":
            if isinstance(payload, dict) and payload.get("token"):
                token = payload.get("token")
                host["refresh_tokens"].append(token)
        elif endpoint.startswith("users/"):
            if isinstance(payload, dict) and isinstance(payload.get("users"), list):
                host["users_count"] += len(payload["users"])

        global_proxies.update(host["proxies"])

    summary = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "root": str(root),
        "hosts": {},
        "proxies": sorted(global_proxies),
        "proxy_file_entries": proxy_file_entries,
    }

    for host_key, host in hosts.items():
        summary["hosts"][host_key] = {
            "base_url": host["base_url"],
            "meta": sanitize_meta(host["meta"], args.include_sensitive),
            "stats": host["stats"],
            "proxies": sorted(host["proxies"]),
            "api_keys": host["api_keys"],
            "accounts": host["accounts"],
            "refresh_tokens": sanitize_tokens(host["refresh_tokens"], args.include_sensitive),
            "users_count": host["users_count"],
            "dashboard": host["dashboard"],
            "errors": host["errors"],
        }

    (out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=True, indent=2),
        encoding="utf-8",
    )
    (out_dir / "summary.txt").write_text(
        render_summary(hosts, global_proxies, proxy_file_entries, args.include_sensitive),
        encoding="utf-8",
    )
    (out_dir / "proxies.txt").write_text(
        "\n".join(sorted(global_proxies)) + ("\n" if global_proxies else ""),
        encoding="utf-8",
    )

    all_api_keys = []
    all_accounts = []
    all_errors = []
    for host in hosts.values():
        all_api_keys.extend(host["api_keys"])
        all_accounts.extend(host["accounts"])
        all_errors.extend(host["errors"])

    write_csv(
        out_dir / "api_keys.csv",
        [
            "host",
            "endpoint",
            "id",
            "name",
            "is_active",
            "permissions",
            "expires_at",
            "last_used_at",
            "created_at",
            "owner_display_name",
            "total_cost",
            "total_requests",
            "total_tokens",
        ],
        all_api_keys,
    )
    write_csv(
        out_dir / "accounts.csv",
        [
            "host",
            "endpoint",
            "id",
            "name",
            "platform",
            "account_type",
            "status",
            "is_active",
            "email",
            "proxy",
            "error_message",
            "last_used_at",
            "last_refresh_at",
            "expires_at",
            "rate_limited",
            "total_cost",
            "total_requests",
            "total_tokens",
        ],
        all_accounts,
    )
    write_csv(
        out_dir / "errors.csv",
        ["host", "endpoint", "status", "error", "message", "body_path"],
        all_errors,
    )


if __name__ == "__main__":
    main()
