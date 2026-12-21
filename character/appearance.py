import re
from dataclasses import asdict, dataclass, field
from typing import Any


_COLOR_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")
_HEAD_SHAPES = {"square", "soft", "wide"}
_EYE_STYLES = {"round", "square", "sleepy"}
_MOUTH_STYLES = {"smile", "flat", "open"}
_ACCESSORIES = {"none", "glasses", "bow", "antenna"}
_DEFAULT_PALETTE = [
    "#f7f4fb",
    "#eeeaf4",
    "#a98bdb",
    "#17151d",
    "#d8b8ff",
    "#ed9ec4",
    "#ffffff",
]


@dataclass
class Appearance:
    name: str = "Bertrand"
    head_shape: str = "square"
    eye_style: str = "round"
    mouth_style: str = "smile"
    accessory: str = "antenna"
    casing_color: str = "#fffaff"
    trim_color: str = "#9c69e8"
    screen_color: str = "#100d18"
    eye_color: str = "#dfbdff"
    cheek_color: str = "#ed9ec4"
    cheeks: bool = True
    palette: list[str] = field(default_factory=lambda: list(_DEFAULT_PALETTE))
    pixels: dict[str, str | None] = field(default_factory=dict)
    schema_version: int = 1

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError(f"Version de personnage non prise en charge : {self.schema_version}")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Le personnage doit avoir un nom.")
        if len(self.name.strip()) > 64:
            raise ValueError("Le nom du personnage ne peut pas dépasser 64 caractères.")
        if not isinstance(self.head_shape, str) or self.head_shape not in _HEAD_SHAPES:
            raise ValueError("Forme de tête inconnue.")
        if not isinstance(self.eye_style, str) or self.eye_style not in _EYE_STYLES:
            raise ValueError("Style d'yeux inconnu.")
        if not isinstance(self.mouth_style, str) or self.mouth_style not in _MOUTH_STYLES:
            raise ValueError("Style de bouche inconnu.")
        if not isinstance(self.accessory, str) or self.accessory not in _ACCESSORIES:
            raise ValueError("Accessoire inconnu.")
        if not isinstance(self.cheeks, bool):
            raise ValueError("Le réglage des joues doit être un booléen.")
        if not isinstance(self.palette, list) or not self.palette or not all(
            isinstance(color, str) for color in self.palette
        ):
            raise ValueError("La palette du personnage est invalide.")
        if not isinstance(self.pixels, dict):
            raise ValueError("La grille de pixels du personnage est invalide.")

        for color in (
            self.casing_color,
            self.trim_color,
            self.screen_color,
            self.eye_color,
            self.cheek_color,
            *self.palette,
        ):
            if not isinstance(color, str) or not _COLOR_PATTERN.fullmatch(color):
                raise ValueError(f"Couleur invalide : {color}")

        for key, color in self.pixels.items():
            if not isinstance(key, str):
                raise ValueError("Coordonnée de pixel invalide.")
            try:
                x_text, y_text = key.split(",", maxsplit=1)
                x, y = int(x_text), int(y_text)
            except (ValueError, AttributeError) as error:
                raise ValueError(f"Coordonnée de pixel invalide : {key}") from error
            if not (0 <= x < 32 and 0 <= y < 32):
                raise ValueError(f"Coordonnée de pixel hors grille : {key}")
            if color is not None and (
                not isinstance(color, str) or not _COLOR_PATTERN.fullmatch(color)
            ):
                raise ValueError(f"Couleur de pixel invalide : {color}")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Appearance":
        if not isinstance(data, dict):
            raise ValueError("Le profil de personnage doit être un objet JSON.")

        fields = cls.__dataclass_fields__
        unknown = set(data) - set(fields)
        if unknown:
            raise ValueError(f"Champs de profil inconnus : {', '.join(sorted(unknown))}")

        try:
            return cls(**data)
        except TypeError as error:
            raise ValueError("Le profil de personnage est incomplet ou invalide.") from error
