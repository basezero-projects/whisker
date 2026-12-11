"""Domain vocabulary tuning for Whisper.

Whisper hallucinates common words in place of rare proper nouns — "Claude"
becomes "Cloud", "Anthropic" becomes "entropic", etc. Two levers fix this:

1. `INITIAL_PROMPT` — seeded into the decoder so the model is primed to expect
   these tokens. Small nudge, runtime-free.
2. `CORRECTIONS` — regex sweep over the final text. Catches the obvious ones
   the prompt misses (case-sensitive context, acoustic near-homophones).

Both are intentionally conservative: false positives degrade the transcript,
so we only list mappings that are safe across virtually all contexts.
"""
from __future__ import annotations

import re

# Primed into Whisper's decoder as `initial_prompt`. The first ~224 tokens are
# seen by the model; keep this tight and high-signal. Surround proper nouns with
# plausible context so the model locks onto the word forms, not just the glyphs.
INITIAL_PROMPT = (
    "Topics include Claude, Anthropic, Claude Code, Sonnet, Opus, Haiku, "
    "Whisker, Tauri, Vite, React, TypeScript, Rust, Cargo, Python, FastAPI, "
    "uvicorn, Convex, Vercel, Next.js, Node.js, OpenAI, GPT, Gemini, Google, "
    "Cursor, Windsurf, GitHub, Copilot, Ollama, Hugging Face, Whisper, "
    "faster-whisper, yt-dlp, Tailwind, shadcn, SQLite, Postgres, Supabase, "
    "Cloudflare, Workers, R2, KV, Hetzner, Railway, Docker."
)


# Pattern, replacement. Order matters — earlier rules feed later ones.
# Use word boundaries aggressively; Whisper outputs CamelCase rarely, so match
# case-insensitively and reapply canonical casing in the replacement.
_RULES: list[tuple[re.Pattern[str], str]] = [
    # "Cloud Code" / "cloud code" → Claude Code (strongest false-positive risk
    # is real AWS content, but in that context the next word is rarely "Code").
    (re.compile(r"\bCloud Code\b", re.IGNORECASE), "Claude Code"),
    # "Anthropic Cloud" → "Anthropic Claude" (never makes sense as-written).
    (
        re.compile(r"\bAnthropic(?:'s)? Cloud\b", re.IGNORECASE),
        lambda m: re.sub(r"cloud$", "Claude", m.group(0), flags=re.IGNORECASE),
    ),
    # Model names: Whisper often splits "Sonnet 4.6" into "Sonic 4.6" or
    # "Sonnet forty six". Only the former is safe to rewrite unconditionally.
    (re.compile(r"\bClaude Sonic\b", re.IGNORECASE), "Claude Sonnet"),
    # "N-tropic" / "entropic" when it precedes "API" or "Claude" is very
    # likely the company name. Keep this narrow to avoid rewriting real uses
    # of "entropic" in physics/ML content.
    (re.compile(r"\b(?:N[- ]tropic|entropic)(?=\s+(?:AI|API|Claude))\b", re.IGNORECASE), "Anthropic"),
]


def apply_corrections(text: str) -> str:
    """Run the ordered rewrite rules. Safe on already-correct text."""
    for pat, repl in _RULES:
        text = pat.sub(repl, text)  # type: ignore[arg-type]
    return text
