"""Research address codec. The active ledger still uses legacy hex addresses."""

from hashlib import sha256

HRP = "msv"
ED25519 = 1
ML_DSA_65 = 2
PUBLIC_KEY_SIZES = {ED25519: 32, ML_DSA_65: 1952}
CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
BECH32M = 0x2BC830A3
GENERATORS = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
DOMAIN = b"MAXSAVE-ADDRESS\x00"


def _polymod(values):
    checksum = 1
    for value in values:
        top = checksum >> 25
        checksum = ((checksum & 0x1FFFFFF) << 5) ^ value
        for index, generator in enumerate(GENERATORS):
            if (top >> index) & 1:
                checksum ^= generator
    return checksum


def _expand_hrp(hrp):
    return [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]


def _convert_bits(values, from_bits, to_bits, *, pad):
    accumulator = bits = 0
    mask = (1 << to_bits) - 1
    output = []
    for value in values:
        accumulator = ((accumulator << from_bits) | value) & ((1 << (from_bits + to_bits - 1)) - 1)
        bits += from_bits
        while bits >= to_bits:
            bits -= to_bits
            output.append((accumulator >> bits) & mask)
    if bits:
        remainder = (accumulator << (to_bits - bits)) & mask
        if pad:
            output.append(remainder)
        elif bits >= from_bits or remainder:
            raise ValueError("noncanonical address padding")
    return output


def _public_key_hash(version, public_key):
    if type(version) is not int or version not in PUBLIC_KEY_SIZES:
        raise ValueError("unsupported address key type")
    if not isinstance(public_key, bytes) or len(public_key) != PUBLIC_KEY_SIZES[version]:
        raise ValueError("invalid address public key length")
    return sha256(DOMAIN + bytes([version]) + public_key).digest()


def encode_address(version, public_key):
    data = [version] + _convert_bits(_public_key_hash(version, public_key), 8, 5, pad=True)
    checksum = _polymod(_expand_hrp(HRP) + data + [0] * 6) ^ BECH32M
    check_words = [(checksum >> shift) & 31 for shift in range(25, -1, -5)]
    return HRP + "1" + "".join(CHARSET[word] for word in data + check_words)


def decode_address(address):
    # A 32-byte digest takes 52 words, plus one version word and six checksum words.
    if not isinstance(address, str) or len(address) != len(HRP) + 1 + 1 + 52 + 6 \
            or not address.startswith(HRP + "1") or address != address.lower():
        raise ValueError("invalid MAXSAVE address encoding")
    try:
        words = [CHARSET.index(character) for character in address[len(HRP) + 1:]]
    except ValueError as exc:
        raise ValueError("invalid MAXSAVE address character") from exc
    if _polymod(_expand_hrp(HRP) + words) != BECH32M:
        raise ValueError("invalid Bech32m checksum")
    version = words[0]
    if version not in PUBLIC_KEY_SIZES:
        raise ValueError("unsupported address key type")
    digest = bytes(_convert_bits(words[1:-6], 5, 8, pad=False))
    return version, digest


def check_public_key(address, public_key):
    version, expected = decode_address(address)
    if _public_key_hash(version, public_key) != expected:
        raise ValueError("public key does not match address")
    return version
