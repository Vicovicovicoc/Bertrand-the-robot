from dataclasses import dataclass, replace

from character.appearance import Appearance


@dataclass(frozen=True)
class Theme:
    name: str
    background: str
    panel: str
    text: str
    accent: str
    casing: str
    trim: str
    screen: str
    eyes: str
    cheeks: str


THEMES: dict[str, Theme] = {
    "pastel": Theme(
        "Pastel", "#211d2b", "#302b3b", "#f5eefc", "#a98bdb",
        "#f7f4fb", "#a98bdb", "#17151d", "#d8b8ff", "#ed9ec4",
    ),
    "monochrome": Theme(
        "Rétro monochrome", "#171717", "#292929", "#f0f0f0", "#bcbcbc",
        "#d9d9d9", "#777777", "#101010", "#eeeeee", "#a0a0a0",
    ),
    "neon": Theme(
        "Néon", "#0c1020", "#171e35", "#e7fbff", "#19f2e5",
        "#f1f5ff", "#b533ff", "#080b17", "#29fff1", "#ff4fa3",
    ),
}

DIALOG_STYLESHEET = """
    QDialog, QWidget {
        background-color: #211d2b;
        color: #f5eefc;
        font-family: Consolas, monospace;
    }
    QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {
        background-color: #302b3b;
        color: #f5eefc;
        border: 2px solid #a98bdb;
        border-radius: 0;
        padding: 5px;
    }
    QPushButton {
        background-color: #302b3b;
        color: #f5eefc;
        border: 2px solid #a98bdb;
        border-radius: 0;
        padding: 6px 10px;
    }
    QPushButton:hover, QComboBox:hover { background-color: #514266; }
    QMenu {
        background-color: #302b3b;
        color: #f5eefc;
        border: 2px solid #a98bdb;
        padding: 3px;
    }
    QMenu::item { padding: 5px 24px; }
    QMenu::item:selected { background-color: #514266; }
    QMenu::separator { height: 2px; background: #a98bdb; margin: 3px 4px; }
    QComboBox QAbstractItemView {
        background-color: #302b3b;
        color: #f5eefc;
        border: 2px solid #a98bdb;
        selection-background-color: #514266;
    }
    QTabWidget::pane { border: 2px solid #a98bdb; }
    QTabBar::tab {
        background-color: #302b3b;
        color: #f5eefc;
        border: 1px solid #a98bdb;
        padding: 7px 10px;
    }
    QTabBar::tab:selected { background-color: #514266; }
    QCheckBox { color: #f5eefc; }
"""


def themed_appearance(appearance: Appearance, name: str) -> Appearance:
    theme = THEMES.get(name)
    if theme is None:
        return replace(appearance)
    return replace(
        appearance,
        casing_color=theme.casing,
        trim_color=theme.trim,
        screen_color=theme.screen,
        eye_color=theme.eyes,
        cheek_color=theme.cheeks,
    )


def theme_stylesheet(name: str, appearance: Appearance) -> str:
    theme = THEMES.get(name)
    background = theme.background if theme else appearance.screen_color
    panel = theme.panel if theme else appearance.trim_color
    text = theme.text if theme else appearance.casing_color
    accent = theme.accent if theme else appearance.eye_color
    return f"""
        QMainWindow, QWidget#mainContainer {{
            background-color: {background};
            color: {text};
            font-family: Consolas, monospace;
        }}
        QPushButton {{
            background-color: {panel};
            color: {text};
            border: 2px solid {accent};
            border-radius: 0;
            padding: 6px 10px;
        }}
        QPushButton:hover {{ background-color: {accent}; }}
        QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {{
            background-color: {panel};
            color: {text};
            border: 2px solid {accent};
            border-radius: 0;
            padding: 5px;
        }}
        QMenu {{
            background-color: {panel};
            color: {text};
            border: 2px solid {accent};
            padding: 3px;
        }}
        QMenu::item {{ padding: 5px 24px; }}
        QMenu::item:selected {{ background-color: {accent}; }}
        QMenu::separator {{ height: 2px; background: {accent}; margin: 3px 4px; }}
        QSlider::groove:horizontal {{ background: {panel}; height: 5px; }}
        QSlider::handle:horizontal {{
            background: {accent}; width: 12px; margin: -5px 0; border-radius: 0;
        }}
        QTabWidget::pane {{ border: 1px solid {accent}; }}
        QCheckBox, QLabel {{ color: {text}; }}
    """
