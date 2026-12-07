"""Isolated spend authentication experiments using the cryptography backend."""

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from maxsave.hashed_address import ED25519, ML_DSA_65, check_public_key

DOMAIN = b"MAXSAVE-RESEARCH-HASHED-SPEND-v1\x00"
SIGNATURE_SIZES = {ED25519: 64, ML_DSA_65: 3309}


def ensure_ml_dsa_backend():
    """Fail early on nodes configured to validate ML-DSA-65."""
    try:
        from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey
        MLDSA65PrivateKey.generate()
    except (ImportError, UnsupportedAlgorithm) as exc:
        raise RuntimeError(
            "ML-DSA-65 memerlukan Python dan backend cryptography yang mendukungnya."
        ) from exc


def signing_message(genesis, version, encoded_spend):
    if not isinstance(genesis, bytes) or len(genesis) != 32:
        raise ValueError("invalid genesis identifier")
    if type(version) is not int or version not in SIGNATURE_SIZES:
        raise ValueError("unsupported spend key type")
    return DOMAIN + genesis + bytes([version]) + encoded_spend


def verify_spend(address, public_key, signature, genesis, encoded_spend):
    version = check_public_key(address, public_key)
    if not isinstance(signature, bytes) or len(signature) != SIGNATURE_SIZES[version]:
        raise ValueError("invalid signature length")
    if version == ED25519:
        verifier = Ed25519PublicKey.from_public_bytes(public_key)
    else:
        from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PublicKey
        verifier = MLDSA65PublicKey.from_public_bytes(public_key)

    try:
        verifier.verify(signature, signing_message(genesis, version, encoded_spend))
    except InvalidSignature as exc:
        raise ValueError("invalid spend signature") from exc
