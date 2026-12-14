from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app.config import Settings


class TokenCipher:
    def __init__(self, key: str) -> None:
        self._fernet = Fernet(key.encode() if isinstance(key, str) else key)

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode()).decode()

    def decrypt(self, value: str) -> str:
        try:
            return self._fernet.decrypt(value.encode()).decode()
        except InvalidToken as exc:
            raise ValueError("Não foi possível ler o token armazenado.") from exc


def load_cipher(settings: Settings) -> TokenCipher:
    key = settings.token_encryption_key
    if not key:
        if not settings.database_url.startswith("sqlite"):
            raise RuntimeError(
                "Defina TOKEN_ENCRYPTION_KEY. Gere uma com: "
                "python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            )
        path = Path(settings.data_dir) / "fernet.key"
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            key = path.read_text(encoding="utf-8").strip()
        else:
            key = Fernet.generate_key().decode()
            path.write_text(key, encoding="utf-8")
    return TokenCipher(key)
