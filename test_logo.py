
from pyfiglet import Figlet
from rich.console import Console
from rich.text import Text

console = Console()

figlet = Figlet(font="Rebel")


def create_logo(word, base_color, stripe_color, shadow_color):
    raw_logo = figlet.renderText(word)
    result = Text()

    for y, line in enumerate(raw_logo.splitlines()):
        for x, char in enumerate(line):

            if char == "█":
                # Garis vertikal yang sangat tipis
                if x % 5 == 0:
                    result.append(char, style=stripe_color)
                else:
                    result.append(char, style=base_color)

            elif char == "▒":
                result.append(char, style=shadow_color)

            else:
                result.append(char)

        result.append("\n")

    return result


kriwil = create_logo(
    "Kriwil",
    "#C9D4E5",
    "#DCE4F0",
    "#64748B"
)

ai = create_logo(
    "AI",
    "#4C9DFF",
    "#72B4FF",
    "#174A85"
)

kriwil_lines = str(kriwil).splitlines()
ai_lines = str(ai).splitlines()

logo = Text()

max_lines = max(len(kriwil_lines), len(ai_lines))

for i in range(max_lines):
    left = kriwil_lines[i] if i < len(kriwil_lines) else ""
    right = ai_lines[i] if i < len(ai_lines) else ""

    logo.append(left, style="#F7FAFE")
    logo.append("  ")
    logo.append(right, style="#3A8BEF")
    logo.append("\n")

console.print(logo)
