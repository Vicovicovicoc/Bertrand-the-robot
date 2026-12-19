from enum import Enum


class Expression(str, Enum):
    REST = "rest"
    HAPPY = "happy"
    SURPRISED = "surprised"
    SAD = "sad"
    CURIOUS = "curious"
    THINKING = "thinking"
    SLEEP = "sleep"
    WAKE = "wake"
    FOCUSED = "focused"
    GAMER = "gamer"
    DANCE = "dance"


def expression_for_application(executable: str) -> Expression | None:
    name = executable.casefold()
    if name in {
        "code.exe",
        "code - insiders.exe",
        "devenv.exe",
        "pycharm64.exe",
        "idea64.exe",
        "sublime_text.exe",
    }:
        return Expression.FOCUSED
    if name in {
        "chrome.exe",
        "firefox.exe",
        "msedge.exe",
        "brave.exe",
        "opera.exe",
        "vivaldi.exe",
    }:
        return Expression.CURIOUS
    if name in {"spotify.exe", "music.ui.exe", "vlc.exe", "foobar2000.exe"}:
        return Expression.DANCE
    if name in {
        "steam.exe",
        "steamwebhelper.exe",
        "robloxplayerbeta.exe",
        "minecraft.windows.exe",
        "fortniteclient-win64-shipping.exe",
        "valorant-win64-shipping.exe",
        "gta5.exe",
        "eldenring.exe",
        "baldursgate3.exe",
    } or "game" in name:
        return Expression.GAMER
    return None
