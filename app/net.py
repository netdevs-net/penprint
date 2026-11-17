"""Guard for URLs the service is asked to fetch (server-side request forgery)."""
import ipaddress
import os
import socket
from urllib.parse import urlparse


class BlockedURL(ValueError):
    pass


def check_url(url: str) -> str:
    u = urlparse(url)
    allow_http = os.environ.get("VE_ALLOW_HTTP") == "1"
    if u.scheme not in ("https",) + (("http",) if allow_http else ()):
        raise BlockedURL("only https URLs are allowed")
    if not u.hostname:
        raise BlockedURL("missing host")
    if os.environ.get("VE_ALLOW_PRIVATE_HOSTS") == "1":
        return url
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80))
    except socket.gaierror:
        raise BlockedURL("host does not resolve")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise BlockedURL("host resolves to a private address")
    return url
