"""Central-only Ed25519 adapter; private recovery identities are not used by the worker."""
from cryptography.hazmat.primitives.serialization import load_pem_private_key, load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from sentinel_remote.common import private_file, require


def verify(raw,signature,public_path):
    require(len(signature)==64)
    public=load_pem_public_key(private_file(public_path).read_bytes())
    require(isinstance(public,Ed25519PublicKey))
    public.verify(signature,raw)


def sign(raw,private_path):
    key=load_pem_private_key(private_file(private_path).read_bytes(),password=None)
    require(isinstance(key,Ed25519PrivateKey))
    return key.sign(raw)
