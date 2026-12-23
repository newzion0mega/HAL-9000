"""Portable self-signed TLS certificate generator for HAL 9000 LAN / Mobile HTTPS.

Mobile browsers (iOS Safari, Android Chrome) strictly require a Secure Context (HTTPS)
before granting Microphone, Camera, Web Speech, or Motion/Orientation sensor permissions
over LAN or Tailscale. This module generates a portable X.509 certificate with SANs
for localhost, all active local IPv4 addresses, Tailscale IPs, and hostnames inside
HAL_ROOT/data/certs/.
"""
from __future__ import annotations

import ipaddress
import socket
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def discover_local_ips_and_hosts() -> tuple[list[str], list[str]]:
    ips: set[str] = {"127.0.0.1"}
    hosts: set[str] = {"localhost"}

    hostname = socket.gethostname()
    if hostname:
        hosts.add(hostname)
        hosts.add(f"{hostname}.local")

    # Collect all local IPv4 addresses via socket + psutil
    try:
        import psutil

        for _iface, addrs in psutil.net_if_addrs().items():
            for addr in addrs:
                if addr.family == socket.AF_INET and addr.address:
                    if not addr.address.startswith("169.254."):
                        ips.add(addr.address)
    except Exception:
        pass

    # Detect Tailscale DNS name if installed
    try:
        out = subprocess.check_output(
            ["tailscale", "status", "--self", "--peers=false", "--json"],
            stderr=subprocess.DEVNULL,
            timeout=2.0,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).decode("utf-8", errors="ignore")
        import json

        data = json.loads(out)
        self_node = data.get("Self") or {}
        dns = str(self_node.get("DNSName") or "").rstrip(".")
        if dns:
            hosts.add(dns)
        for tip in self_node.get("TailscaleIPs") or []:
            if "." in tip:
                ips.add(tip)
    except Exception:
        pass

    return sorted(ips), sorted(hosts)


def ensure_tls_cert(cert_dir: Path, force_regen: bool = False) -> tuple[Path, Path]:
    """Ensure portable cert.pem & key.pem exist and include current LAN/Tailscale SANs."""
    cert_dir.mkdir(parents=True, exist_ok=True)
    cert_path = cert_dir / "hal_cert.pem"
    key_path = cert_dir / "hal_key.pem"
    meta_path = cert_dir / "hal_sans.txt"

    ips, hosts = discover_local_ips_and_hosts()
    san_signature = ",".join(ips) + "|" + ",".join(hosts)

    if (
        not force_regen
        and cert_path.exists()
        and key_path.exists()
        and meta_path.exists()
        and meta_path.read_text(encoding="utf-8").strip() == san_signature
    ):
        return cert_path, key_path

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Discovery One"),
            x509.NameAttribute(NameOID.COMMON_NAME, "HAL 9000 Local Hub"),
        ]
    )

    san_entries: list[x509.GeneralName] = []
    for h in hosts:
        san_entries.append(x509.DNSName(h))
    for ip_str in ips:
        try:
            san_entries.append(x509.IPAddress(ipaddress.ip_address(ip_str)))
        except ValueError:
            pass

    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=825))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )

    key_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    meta_path.write_text(san_signature, encoding="utf-8")
    return cert_path, key_path
