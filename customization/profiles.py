import hashlib
import json
import re
import unicodedata
from pathlib import Path

from character.appearance import Appearance


class ProfileStore:
    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory) / "characters"

    def names(self) -> list[str]:
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise RuntimeError(
                f"Impossible d'accéder au dossier des personnages : {self.directory}"
            ) from error
        profiles: list[str] = []
        for path in self.directory.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("Le contenu doit être un objet JSON.")
                name = data.get("name")
                if not isinstance(name, str) or not name.strip():
                    raise ValueError("Le profil ne contient pas de nom valide.")
                profiles.append(name)
            except (OSError, json.JSONDecodeError, ValueError) as error:
                raise RuntimeError(f"Impossible de lire le profil {path.name}.") from error
        return sorted(profiles, key=str.casefold)

    def save(self, appearance: Appearance) -> Path:
        appearance.validate()
        filename = self._filename(appearance.name)
        destination = self.directory / filename
        temporary = destination.with_suffix(".json.tmp")
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            temporary.write_text(
                json.dumps(appearance.to_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            temporary.replace(destination)
        except OSError as error:
            raise RuntimeError(f"Impossible d'enregistrer le profil « {appearance.name} ».") from error
        return destination

    def load(self, name: str) -> Appearance:
        path = self.directory / self._filename(name)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as error:
            raise RuntimeError(f"Profil introuvable : {name}.") from error
        except (OSError, json.JSONDecodeError) as error:
            raise RuntimeError(f"Impossible de charger le profil « {name} ».") from error

        try:
            appearance = Appearance.from_dict(data)
        except ValueError as error:
            raise RuntimeError(f"Le profil « {name} » est invalide : {error}") from error
        if appearance.name.casefold() != name.casefold():
            raise RuntimeError("Le nom enregistré dans le profil ne correspond pas au fichier.")
        return appearance

    @staticmethod
    def _filename(name: str) -> str:
        normalized = unicodedata.normalize("NFKD", name.strip())
        ascii_name = normalized.encode("ascii", "ignore").decode("ascii")
        safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "-", ascii_name).strip("-_")[:40]
        if not safe_name:
            raise ValueError("Le nom du profil doit contenir au moins une lettre ou un chiffre.")
        digest = hashlib.sha256(name.strip().casefold().encode("utf-8")).hexdigest()[:12]
        return f"{safe_name.casefold()}-{digest}.json"
