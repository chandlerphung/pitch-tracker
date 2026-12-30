"""Every color and size the window uses. Sizes are in pixels."""

BACKGROUND = "#0d1220"
PANEL = "#161d30"
GRID = "#1f2840"
TEXT = "#eef2fb"
QUIET_TEXT = "#8d99b5"
ACCENT = "#5cc8ff"
VOICE = "#5cc8ff"
NOW_LINE = "#dfe7fb"
ERROR = "#ff8a96"

UPCOMING = "#46547a"
WAITING = "#93a5d6"  # sung, but the result has not arrived yet
# Green is much lighter than red, so they still differ for someone who can't tell them apart.
HIT = "#5fe8a4"
MISS = "#c93a50"

FONT = "Segoe UI"
SMALL_TEXT = 13
BODY_TEXT = 15
CARD_NUMBER = 28
TITLE_TEXT = 26
NOTE_TEXT = 80
COUNTDOWN_TEXT = 118
END_NUMBER = 52

WINDOW = (1280, 720)
MARGIN = 24
GAP = 12
CARD = (160, 66)
END_CARD = (220, 96)
CARD_RADIUS = 14
PANEL_RADIUS = 18
PROGRESS_HEIGHT = 6
NOTE_HEIGHT = 92
FOOTER_HEIGHT = 132  # the same for the note and the final scores

GRAPH_PADDING = 16
AXIS_WIDTH = 42        # room for the note names
LABEL_SPACE = 14       # least height per semitone before some note names are left out
VOICE_WIDTH = 3
VOICE_EDGE_WIDTH = 5   # dark edge that keeps the voice visible on top of a green bar
VOICE_GLOW_WIDTH = 10
GLOW_STRENGTH = 60     # out of 255
DOT_RADIUS = 7
DOT_GLOW_RADIUS = 14
COUNTDOWN_RADIUS = 88

STYLE_SHEET = f"""
QWidget {{ background: {BACKGROUND}; color: {TEXT}; font-family: "{FONT}"; }}
QLabel {{ background: transparent; }}
#title {{ font-size: {TITLE_TEXT}px; font-weight: 600; }}
#quiet {{ font-size: {BODY_TEXT}px; color: {QUIET_TEXT}; }}
#small {{ font-size: {SMALL_TEXT}px; color: {QUIET_TEXT}; }}
#note {{ font-size: {NOTE_TEXT}px; font-weight: 600; }}
#error {{ font-size: {BODY_TEXT}px; color: {ERROR}; }}
#card {{ background: {PANEL}; border-radius: {CARD_RADIUS}px; }}
#cardNumber {{ font-size: {CARD_NUMBER}px; font-weight: 600; }}
#endNumber {{ font-size: {END_NUMBER}px; font-weight: 600; }}
"""
