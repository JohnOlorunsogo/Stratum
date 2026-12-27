"""A company's SAML system, as small as it can be: it signs what it is told to say."""

import base64
import hashlib
import zlib
from datetime import UTC, datetime, timedelta
from html import escape, unescape
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509.oid import NameOID

_NS = "urn:oasis:names:tc:SAML:2.0"
_DS = "http://www.w3.org/2000/09/xmldsig#"
_C14N = "http://www.w3.org/2001/10/xml-exc-c14n#"
PERSISTENT = f"{_NS}:nameid-format:persistent"
TRANSIENT = f"{_NS}:nameid-format:transient"


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


class SamlSystem:
    """Everything is written in canonical form right away, so signing needs no XML library."""

    def __init__(self, name: str) -> None:
        self.entity = f"https://{name}/saml"
        self.login = f"https://{name}/login"
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name[:60])])
        now = datetime.now(UTC)
        made = (
            x509.CertificateBuilder()
            .subject_name(who)
            .issuer_name(who)
            .public_key(self.key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=30))
            .sign(self.key, hashes.SHA256())
        )
        self.cert = _b64(made.public_bytes(Encoding.DER))

    def metadata(self, *, login: str | None = None) -> str:
        return (
            f'<EntityDescriptor xmlns="{_NS}:metadata" entityID="{escape(self.entity)}">'
            f'<IDPSSODescriptor protocolSupportEnumeration="{_NS}:protocol">'
            f'<KeyDescriptor use="signing"><KeyInfo xmlns="{_DS}"><X509Data><X509Certificate>'
            f"{self.cert}</X509Certificate></X509Data></KeyInfo></KeyDescriptor>"
            f'<SingleSignOnService Binding="{_NS}:bindings:HTTP-Redirect"'
            f' Location="{escape(login or self.login)}"/></IDPSSODescriptor></EntityDescriptor>'
        )

    @staticmethod
    def asked(url: str) -> tuple[str, str]:
        """The request that came along, and the relay state."""
        query = parse_qs(urlsplit(url).query)
        raw = zlib.decompress(base64.b64decode(query["SAMLRequest"][0]), -15).decode()
        return raw, query["RelayState"][0]

    def answer(
        self, url: str, name_id: str, *, name_format: str = PERSISTENT, audience: str,
        acs: str, issuer: str | None = None, age: timedelta = timedelta(), **attributes: str,
    ) -> dict[str, str]:  # fmt: skip
        """The form that the browser posts back."""
        request, relay = self.asked(url)
        to = unescape(request.split(' ID="')[1].split('"')[0])
        now = datetime.now(UTC) - age
        at, until = f"{now:%Y-%m-%dT%H:%M:%SZ}", f"{now + timedelta(minutes=5):%Y-%m-%dT%H:%M:%SZ}"
        before = f"{now - timedelta(minutes=1):%Y-%m-%dT%H:%M:%SZ}"
        mark = f"_{uuid4()}"
        said = "".join(
            f'<saml:Attribute Name="{escape(k)}"><saml:AttributeValue>{escape(v)}'
            "</saml:AttributeValue></saml:Attribute>"
            for k, v in attributes.items()
        )
        head = (
            f'<saml:Assertion xmlns:saml="{_NS}:assertion" ID="{mark}" IssueInstant="{at}"'
            f' Version="2.0"><saml:Issuer>{escape(issuer or self.entity)}</saml:Issuer>'
        )
        rest = (
            f'<saml:Subject><saml:NameID Format="{name_format}">{escape(name_id)}</saml:NameID>'
            f'<saml:SubjectConfirmation Method="{_NS}:cm:bearer"><saml:SubjectConfirmationData'
            f' InResponseTo="{to}" NotOnOrAfter="{until}" Recipient="{acs}">'
            "</saml:SubjectConfirmationData></saml:SubjectConfirmation></saml:Subject>"
            f'<saml:Conditions NotBefore="{before}" NotOnOrAfter="{until}">'
            f"<saml:AudienceRestriction><saml:Audience>{escape(audience)}</saml:Audience>"
            f"</saml:AudienceRestriction></saml:Conditions>"
            f'<saml:AuthnStatement AuthnInstant="{at}">'
            f"<saml:AuthnContext><saml:AuthnContextClassRef>{_NS}:ac:classes:Password"
            "</saml:AuthnContextClassRef></saml:AuthnContext></saml:AuthnStatement>"
            f"<saml:AttributeStatement>{said}</saml:AttributeStatement></saml:Assertion>"
        )
        digest = _b64(hashlib.sha256((head + rest).encode()).digest())
        info = (
            f'<ds:SignedInfo xmlns:ds="{_DS}"><ds:CanonicalizationMethod Algorithm="{_C14N}">'
            "</ds:CanonicalizationMethod><ds:SignatureMethod"
            ' Algorithm="http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"></ds:SignatureMethod>'
            f'<ds:Reference URI="#{mark}"><ds:Transforms><ds:Transform'
            f' Algorithm="{_DS}enveloped-signature"></ds:Transform><ds:Transform'
            f' Algorithm="{_C14N}"></ds:Transform></ds:Transforms><ds:DigestMethod'
            ' Algorithm="http://www.w3.org/2001/04/xmlenc#sha256"></ds:DigestMethod>'
            f"<ds:DigestValue>{digest}</ds:DigestValue></ds:Reference></ds:SignedInfo>"
        )
        value = _b64(self.key.sign(info.encode(), padding.PKCS1v15(), hashes.SHA256()))
        signature = (
            f'<ds:Signature xmlns:ds="{_DS}">{info.replace(f' xmlns:ds="{_DS}"', "", 1)}'
            f"<ds:SignatureValue>{value}</ds:SignatureValue><ds:KeyInfo><ds:X509Data>"
            f"<ds:X509Certificate>{self.cert}</ds:X509Certificate></ds:X509Data></ds:KeyInfo>"
            "</ds:Signature>"
        )
        whole = (
            f'<samlp:Response xmlns:samlp="{_NS}:protocol" xmlns:saml="{_NS}:assertion"'
            f' Destination="{acs}" ID="_{uuid4()}" InResponseTo="{to}" IssueInstant="{at}"'
            f' Version="2.0"><saml:Issuer>{escape(issuer or self.entity)}</saml:Issuer>'
            f'<samlp:Status><samlp:StatusCode Value="{_NS}:status:Success"></samlp:StatusCode>'
            f"</samlp:Status>{head}{signature}{rest}</samlp:Response>"
        )
        return {"SAMLResponse": _b64(whole.encode()), "RelayState": relay}
