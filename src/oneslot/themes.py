from __future__ import annotations

from textual.theme import Theme

# Material Design 3 / Google Dark (Gemini & Google Cloud Dark aesthetic)
GOOGLE_DARK_THEME = Theme(
    name="google-dark",
    primary="#8AB4F8",       # Google Blue 300
    secondary="#7FCFB6",     # Material Teal
    accent="#A8C7FA",        # M3 Primary
    warning="#FDD663",       # Google Yellow 300
    error="#F28B82",         # Google Red 300
    success="#81C995",       # Google Green 300
    foreground="#E3E3E3",    # M3 On-Surface
    background="#131314",    # Google Dark Surface
    surface="#1E1F20",       # M3 Surface Container Low
    panel="#282A2C",         # M3 Surface Container High
    boost="#333537",
    dark=True,
    variables={
        "outline": "#444746",
        "outline-subtle": "#333537",
        "text-secondary": "#C4C7C5",
        "text-muted": "#8E918F",
        "chip-primary-bg": "#004A77",
        "chip-primary-fg": "#C2E7FF",
        "chip-output-bg": "#2B3A4E",
        "chip-output-fg": "#D3E3FD",
        "btn-filled-bg": "#8AB4F8",
        "btn-filled-fg": "#062E6F",
        "btn-tonal-bg": "#333537",
        "btn-tonal-fg": "#E3E3E3",
        "btn-success-bg": "#81C995",
        "btn-success-fg": "#0A3818",
        "btn-error-bg": "#601410",
        "btn-error-fg": "#F9DEDC",
        "notice-bg": "#332B14",
        "notice-fg": "#FDD663",
        "input-bg": "#131314",
    },
)

# Material Design 3 / Google Light (Google Workspace & Material You Light aesthetic)
GOOGLE_LIGHT_THEME = Theme(
    name="google-light",
    primary="#1A73E8",       # Google Blue 600
    secondary="#00796B",     # Material Teal 700
    accent="#0B57D0",        # M3 Primary Light
    warning="#E37400",       # Google Amber/Yellow Dark
    error="#D93025",         # Google Red 600
    success="#1E8E3E",       # Google Green 600
    foreground="#1F1F1F",    # M3 On-Surface Light
    background="#FFFFFF",    # Pure White Surface
    surface="#F0F4F9",       # Google Workspace / Gemini Light Container
    panel="#FFFFFF",         # Elevated White Card
    boost="#E8F0FE",
    dark=False,
    variables={
        "outline": "#C4C7C5",
        "outline-subtle": "#DDE3EA",
        "text-secondary": "#444746",
        "text-muted": "#5F6368",
        "chip-primary-bg": "#D3E3FD",
        "chip-primary-fg": "#041E49",
        "chip-output-bg": "#E8F0FE",
        "chip-output-fg": "#1967D2",
        "btn-filled-bg": "#1A73E8",
        "btn-filled-fg": "#FFFFFF",
        "btn-tonal-bg": "#E1E5EA",
        "btn-tonal-fg": "#1F1F1F",
        "btn-success-bg": "#1E8E3E",
        "btn-success-fg": "#FFFFFF",
        "btn-error-bg": "#FCE8E6",
        "btn-error-fg": "#A50E0E",
        "notice-bg": "#FEF7E0",
        "notice-fg": "#B06000",
        "input-bg": "#FFFFFF",
    },
)
