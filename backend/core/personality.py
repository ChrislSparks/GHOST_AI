# G.H.O.S.T. - Personality settings
# The choices offered on the settings page, and how each one changes G.H.O.S.T.'s replies.

# Gemini text-to-speech voices offered on the settings page (name -> description)
VOICES = {
    "Puck": "Upbeat",
    "Achird": "Friendly",
    "Zephyr": "Bright",
    "Sadachbia": "Lively",
    "Laomedeia": "Upbeat",
    "Aoede": "Breezy",
    "Iapetus": "Clear",
    "Charon": "Informative",
    "Sulafat": "Warm",
    "Algieba": "Smooth",
    "Kore": "Firm",
    "Fenrir": "Excitable",
}

# Personality -> instruction added to Gemini's system prompt
STYLES = {
    "balanced": ("Balanced", "Helpful and natural, a mix of friendly and to the point."),
    "friendly": ("Friendly", "Warm, encouraging and conversational, like a supportive companion."),
    "professional": ("Professional", "Clear, precise and polite. No jokes or slang."),
    "playful": ("Playful", "Witty and upbeat, with light humor where it fits."),
}

# Reply length -> instruction added to Gemini's system prompt
LENGTHS = {
    "short": ("Short", "Answer in one or two sentences unless the user asks for more."),
    "medium": ("Medium", "Keep answers to a short paragraph unless the user asks for more."),
    "long": ("Detailed", "Give thorough, detailed answers when the question calls for it."),
}

MIN_RATE, MAX_RATE = 0.75, 1.5


def build_instructions(settings) -> str:
    """Extra system-prompt text that applies the user's settings to Gemini's replies."""

    lines = []
    name = (getattr(settings, "display_name", "") or "").strip()
    if name and name.lower() != "user":
        lines.append(f"The user's name is {name}. Use it occasionally, naturally.")

    style = STYLES.get(getattr(settings, "response_style", ""), STYLES["balanced"])
    lines.append(f"Personality: {style[1]}")

    length = LENGTHS.get(getattr(settings, "response_length", ""), LENGTHS["medium"])
    lines.append(f"Length: {length[1]}")

    return "\n".join(lines)
