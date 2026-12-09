from __future__ import annotations
import ipaddress, secrets, socket
from urllib.parse import urlparse

ALLOWED_HOSTS = frozenset({'127.0.0.1', 'localhost', '[::1]'})

def generate_token() -> str:
    return secrets.token_urlsafe(32)

def is_valid_host(host_header: str | None, expected_port: int | None = None) -> bool:
    if not host_header:
        return False
    raw = host_header.strip().lower()
    if raw.startswith('['):
        end = raw.find(']')
        if end < 0:
            return False
        host, rest = raw[: end + 1], raw[end + 1 :]
        port_s = rest[1:] if rest.startswith(':') else ''
    elif ':' in raw:
        host, port_s = raw.rsplit(':', 1)
    else:
        host, port_s = raw, ''
    if host not in ALLOWED_HOSTS:
        return False
    if port_s:
        if not port_s.isdigit():
            return False
        if expected_port is not None and int(port_s) != expected_port:
            return False
    return True

def is_valid_origin(origin_header: str | None, expected_port: int | None = None) -> bool:
    if not origin_header:
        return True
    parsed = urlparse(origin_header.strip())
    if parsed.scheme not in ('http', 'https'):
        return False
    host = (parsed.hostname or '').lower()
    if host not in ('127.0.0.1', 'localhost', '::1'):
        return False
    if expected_port is not None and parsed.port is not None and parsed.port != expected_port:
        return False
    return True

def verify_csrf_token(provided: str | None, expected: str) -> bool:
    if not provided or not expected:
        return False
    return secrets.compare_digest(provided.strip(), expected)

def safe_int(value: str | int | None, default: int, *, min_val: int = 0, max_val: int = 1000) -> int:
    if value is None or value == '':
        return default
    try:
        n = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'Invalid integer parameter: {value!r}') from exc
    if n < min_val or n > max_val:
        raise ValueError(f'Parameter out of bounds [{min_val}, {max_val}]: {n}')
    return n

def check_safe_remote_url(url: str) -> tuple[bool, str]:
    try:
        parsed = urlparse(url.strip())
    except Exception:
        return False, 'malformed URL'
    if parsed.scheme not in ('http', 'https'):
        return False, f'disallowed scheme: {parsed.scheme}'
    host = (parsed.hostname or '').strip().lower()
    if not host or host in ('localhost', 'localhost.localdomain') or host.endswith('.local'):
        return False, f'blocked host: {host}'
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == 'https' else 80), type=socket.SOCK_STREAM)
    except socket.gaierror:
        return False, f'DNS resolution failed (fail-closed): {host}'
    if not infos:
        return False, 'no resolved addresses'
    for info in infos:
        ip_str = info[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            return False, f'invalid IP: {ip_str}'
        if not ip.is_global or ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
            return False, f'non-public IP blocked: {ip_str}'
    return True, 'ok'
