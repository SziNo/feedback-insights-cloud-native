"""The real client IP behind proxies.

X-Forwarded-For is a header the client can write itself. Each proxy appends the
address it received the request from, so only the right end of the list was added
by our own infrastructure. We walk from the right and stop at the first address
that is not one of our trusted proxies: that is the client. If the direct peer is
not trusted, the header is ignored completely, so it cannot be forged.
"""

from collections.abc import Iterable
from ipaddress import IPv4Address, IPv6Address, ip_address

from feedback_insights.settings import Network

type Address = IPv4Address | IPv6Address


def _is_trusted(addr: Address, trusted: Iterable[Network]) -> bool:
    return any(addr.version == net.version and addr in net for net in trusted)


def _parse(value: str) -> Address | None:
    try:
        return ip_address(value.strip())
    except ValueError:
        return None


def client_ip(peer: str | None, forwarded_for: str | None, trusted: Iterable[Network]) -> str:
    """Return the client address as a string ("unknown" if there is none)."""
    trusted = tuple(trusted)
    peer_addr = _parse(peer) if peer else None
    if peer_addr is None:
        return peer or "unknown"
    if not forwarded_for or not _is_trusted(peer_addr, trusted):
        return str(peer_addr)

    current = peer_addr
    for part in reversed(forwarded_for.split(",")):
        hop = _parse(part)
        if hop is None:
            # A garbage entry: everything left of it is unreliable; the last
            # good address is the best we know.
            break
        current = hop
        if not _is_trusted(hop, trusted):
            break
    return str(current)
