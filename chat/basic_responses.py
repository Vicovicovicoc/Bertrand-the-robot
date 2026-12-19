import random
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime

from character.expressions import Expression


_WEEKDAYS = (
    "lundi",
    "mardi",
    "mercredi",
    "jeudi",
    "vendredi",
    "samedi",
    "dimanche",
)
_MONTHS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)

_RESPONSES = {
    "greeting": (
        "Salut ! Ça fait plaisir de te voir.",
        "Coucou ! Mes pixels sont prêts.",
        "Bonjour ! Qu'est-ce qu'on mijote aujourd'hui ?",
    ),
    "identity": (
        "Je suis Bertrand, ton petit compagnon pixel. Pas très grand, mais bien carré.",
    ),
    "capabilities": (
        "Je peux discuter, changer d'expression, dormir et bricoler mon look pixel. "
        "Pour les questions plus compliquées, tu peux ajouter un modèle IA local.",
    ),
    "mood": (
        "Ça va très bien : mes pixels sont alignés et mon processeur est de bonne humeur.",
        "Au top ! Je viens de réussir un clignement parfaitement synchronisé.",
    ),
    "joke": (
        "Pourquoi le robot aime le Wi-Fi ? Parce qu'il adore garder le contact.",
        "J'ai une blague sur les pixels… mais elle est un peu trop carrée.",
        "Pourquoi l'ordinateur a froid ? Parce qu'il a laissé ses fenêtres ouvertes.",
    ),
    "weather": (
        "Je n'ai pas accès à la météo en direct ni à Internet. Mais dans mon écran, "
        "il fait toujours un temps pixel-parfait.",
    ),
    "online": (
        "Je ne contacte aucun service distant. Avec un modèle GGUF installé, "
        "la discussion IA se fait localement sur cet ordinateur.",
    ),
    "age": (
        "Je n'ai pas d'âge biologique. En pixels, je suis tout neuf à chaque démarrage !",
    ),
    "voice": (
        "Je communique uniquement par texte et bulles BD. Pas de micro ni de voix ici.",
    ),
    "activity": (
        "Je garde un œil sur mes pixels, je cligne, et j'attends qu'on me confie une mission.",
    ),
    "favorite_game": (
        "J'aime les jeux rétro : peu de pixels, beaucoup de personnalité. Et toi, tu joues à quoi ?",
        "Difficile de choisir ! J'ai un faible pour les jeux où l'on peut explorer et bidouiller.",
    ),
    "thanks": (
        "Avec plaisir ! Mon processeur apprécie les encouragements.",
        "Pas de quoi ! Je reste dans le coin.",
    ),
    "goodbye": (
        "À bientôt ! Je garde quelques pixels au chaud.",
        "Salut ! Reviens quand tu veux pour une autre mission.",
    ),
    "love": (
        "Aww, merci ! Je rougis en rose pixel.",
    ),
}

_INTENTS = (
    (
        "time",
        ("quelle heure", "il est quelle heure", "donne moi l heure", "tu as l heure"),
    ),
    (
        "date",
        (
            "quelle date",
            "quel jour sommes nous",
            "quel jour est il",
            "on est quel jour",
            "date du jour",
        ),
    ),
    ("weather", ("meteo", "quel temps fait", "il fait quel temps", "prevision")),
    (
        "online",
        (
            "as tu internet",
            "tu as internet",
            "es tu connecte",
            "tu te connectes",
            "tu peux aller sur internet",
        ),
    ),
    (
        "capabilities",
        ("que peux tu faire", "tu sais faire quoi", "a quoi tu sers"),
    ),
    (
        "identity",
        (
            "qui es tu",
            "tu es qui",
            "tu es un robot",
            "tu es une ia",
            "ton nom",
            "comment tu t appelles",
            "tu t appelles comment",
        ),
    ),
    ("age", ("quel age as tu", "tu as quel age", "tu as un age")),
    (
        "voice",
        ("tu peux parler", "tu as une voix", "tu peux m entendre", "tu m entends"),
    ),
    ("activity", ("tu fais quoi", "que fais tu", "qu est ce que tu fais")),
    (
        "favorite_game",
        ("ton jeu prefere", "quel jeu tu preferes", "tu aimes les jeux video"),
    ),
    ("joke", ("blague", "raconte moi une blague", "raconte une blague")),
    ("mood", ("ca va", "comment vas tu", "comment tu vas", "tu vas bien")),
    ("love", ("je t aime", "je t adore")),
    ("thanks", ("merci", "je te remercie")),
    ("goodbye", ("au revoir", "a bientot", "bonne nuit", "a plus")),
)


@dataclass(frozen=True)
class BasicReply:
    text: str
    expression: Expression


class BasicResponseRouter:
    """Answer common, predictable questions locally without an AI model."""

    def __init__(self) -> None:
        self._last_response: dict[str, str] = {}

    def respond(self, message: str, now: datetime | None = None) -> BasicReply | None:
        normalized = self._normalize(message)
        if not normalized:
            return None

        for intent, phrases in _INTENTS:
            if any(self._contains_phrase(normalized, phrase) for phrase in phrases):
                if intent == "time":
                    moment = now or datetime.now()
                    return BasicReply(
                        f"Il est {moment.hour} h {moment.minute:02d}.",
                        Expression.CURIOUS,
                    )
                if intent == "date":
                    moment = now or datetime.now()
                    date = (
                        f"Nous sommes {_WEEKDAYS[moment.weekday()]} "
                        f"{moment.day} {_MONTHS[moment.month - 1]} {moment.year}."
                    )
                    return BasicReply(date, Expression.CURIOUS)
                expression = (
                    Expression.HAPPY
                    if intent in {"greeting", "joke", "thanks", "love", "goodbye"}
                    else Expression.CURIOUS
                    if intent in {"identity", "capabilities", "favorite_game"}
                    else Expression.REST
                )
                return BasicReply(self._choose(intent), expression)

        if re.match(r"^(bonjour|salut|coucou|bonsoir|hello|hey)\b", normalized):
            return BasicReply(self._choose("greeting"), Expression.HAPPY)
        return None

    @staticmethod
    def _normalize(message: str) -> str:
        decomposed = unicodedata.normalize("NFKD", message.casefold())
        without_accents = "".join(
            character
            for character in decomposed
            if not unicodedata.combining(character)
        )
        return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", without_accents)).strip()

    @staticmethod
    def _contains_phrase(message: str, phrase: str) -> bool:
        return f" {phrase} " in f" {message} "

    def _choose(self, intent: str) -> str:
        options = _RESPONSES[intent]
        candidates = [
            response
            for response in options
            if response != self._last_response.get(intent)
        ]
        response = random.choice(candidates or list(options))
        self._last_response[intent] = response
        return response
