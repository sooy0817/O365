import os

from cryptography.fernet import Fernet
from dotenv import load_dotenv

load_dotenv()


def _get_fernet() -> Fernet:
    key = os.getenv("TOKEN_ENCRYPTION_KEY")

    if not key:
        raise RuntimeError("TOKEN_ENCRYPTION_KEY is not set in .env")

    return Fernet(key.encode("utf-8"))


def encrypt_token_cache(serialized_cache: str) -> str:
    return _get_fernet().encrypt(serialized_cache.encode("utf-8")).decode("utf-8")


def decrypt_token_cache(encrypted_cache: str) -> str:
    return _get_fernet().decrypt(encrypted_cache.encode("utf-8")).decode("utf-8")
