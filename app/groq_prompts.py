"""Build short, data-grounded prompts for optional Groq summaries."""


# Combine a short scouting instruction with labeled context.
def scouting_prompt(instruction: str, *sections: tuple[str, str]) -> str:
    # Separate instructions from the stats and model output supplied as context.
    context = [f"# {label}\n{value}" for label, value in sections]
    return "\n\n".join([instruction + " Use only the supplied facts.", *context])
