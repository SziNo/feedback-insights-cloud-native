from ipaddress import ip_network

import pytest

from feedback_insights.client_ip import client_ip

TRUSTED = (ip_network("10.0.0.0/8"), ip_network("::1/128"))


@pytest.mark.parametrize(
    ("peer", "forwarded_for", "expected"),
    [
        # No proxy: the peer is the client.
        ("203.0.113.10", None, "203.0.113.10"),
        # An untrusted peer cannot set its address with the header.
        ("203.0.113.10", "198.51.100.7", "203.0.113.10"),
        # Through our load balancer.
        ("10.0.0.5", "203.0.113.10", "203.0.113.10"),
        # Two of our proxies in a row.
        ("10.0.0.5", "203.0.113.10, 10.0.1.9", "203.0.113.10"),
        # The client forged an entry on the left; the right-most untrusted one wins.
        ("10.0.0.5", "198.51.100.66, 203.0.113.10", "203.0.113.10"),
        # Garbage in the chain: stop at the last good address.
        ("10.0.0.5", "not-an-ip, 203.0.113.10", "203.0.113.10"),
        ("10.0.0.5", "203.0.113.10, not-an-ip", "10.0.0.5"),
        # Only trusted addresses: the left-most one is the best we know.
        ("10.0.0.5", "10.0.3.3", "10.0.3.3"),
        # IPv6 peer and an IPv4 client.
        ("::1", "203.0.113.10", "203.0.113.10"),
        # The test client's non-IP peer name.
        ("testclient", "203.0.113.10", "testclient"),
        (None, None, "unknown"),
    ],
)
def test_client_ip(peer: str | None, forwarded_for: str | None, expected: str) -> None:
    assert client_ip(peer, forwarded_for, TRUSTED) == expected
