"""HTTPS para os aparelhos da rede.
Navegadores só entregam a localização (GPS do celular) para páginas seguras: https:// ou o próprio computador.
O S.S.D. funciona sem internet, então não há como obter um certificado "oficial": ele cria o próprio
(autoassinado). Na primeira vez o celular mostra um aviso; basta tocar em "Avançado → continuar"."""
import datetime
import ipaddress
import socket

from . import config

DIR = config.DATA / "tls"
CERT, KEY = DIR / "cert.pem", DIR / "key.pem"


def _names():
    from .modules import system
    ips = sorted({"127.0.0.1", *system.lan_ips()})
    dns = sorted({"localhost", "ssd.local", socket.gethostname()})
    return ips, dns


def _covers(ips, dns) -> bool:
    try:
        from cryptography import x509
        cert = x509.load_pem_x509_certificate(CERT.read_bytes())
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        have_ips = {str(i) for i in san.get_values_for_type(x509.IPAddress)}
        left = cert.not_valid_after_utc - datetime.datetime.now(datetime.timezone.utc)
        return set(ips) <= have_ips and left.days > 30
    except Exception:
        return False


def ensure_cert():
    """Devolve (cert, key). Cria de novo só se não existir, estiver vencendo ou não cobrir o IP atual."""
    ips, dns = _names()
    if CERT.exists() and KEY.exists() and _covers(ips, dns):
        return str(CERT), str(KEY)
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    DIR.mkdir(parents=True, exist_ok=True)
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "S.S.D."),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "SSD (certificado local)")])
    now = datetime.datetime.now(datetime.timezone.utc)
    san = [x509.DNSName(d) for d in dns] + [x509.IPAddress(ipaddress.ip_address(i)) for i in ips]
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=825))
            .add_extension(x509.SubjectAlternativeName(san), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(key, hashes.SHA256()))
    KEY.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption()))
    CERT.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return str(CERT), str(KEY)


def start_https(app, host, port):
    """Sobe um segundo servidor (HTTPS) na mesma aplicação, numa thread. Sem o pacote cryptography, segue só HTTP."""
    import threading
    import uvicorn
    try:
        certfile, keyfile = ensure_cert()
    except Exception as e:  # noqa
        __import__("logging").getLogger("ssd").warning("HTTPS indisponível (%s); seguindo só com HTTP.", e)
        return None
    # lifespan="off": a inicialização dos módulos (malha, mDNS…) já roda no servidor HTTP principal
    srv = uvicorn.Server(uvicorn.Config(app, host=host, port=port, ssl_certfile=certfile, ssl_keyfile=keyfile,
                                       log_level="warning", access_log=False, lifespan="off", timeout_keep_alive=5))
    threading.Thread(target=srv.run, daemon=True, name="https").start()
    return srv
