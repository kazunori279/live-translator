"""Translator system instruction + glossary helpers."""

import csv
import os
from pathlib import Path

POPULAR_LANGUAGES = ["en", "ja", "zh", "es", "fr", "de", "pt", "ko", "hi", "ar"]

LANGUAGES = {
    "af": "Afrikaans",
    "ak": "Akan",
    "sq": "Albanian (Shqip)",
    "am": "Amharic (አማርኛ)",
    "ar": "Arabic (العربية)",
    "hy": "Armenian (Հայերեն)",
    "as": "Assamese (অসমীয়া)",
    "az": "Azerbaijani (Azərbaycan)",
    "eu": "Basque (Euskara)",
    "be": "Belarusian (Беларуская)",
    "bn": "Bengali (বাংলা)",
    "bs": "Bosnian (Bosanski)",
    "bg": "Bulgarian (Български)",
    "my": "Burmese (မြန်မာ)",
    "ca": "Catalan (Català)",
    "ceb": "Cebuano",
    "zh": "Chinese (中文)",
    "hr": "Croatian (Hrvatski)",
    "cs": "Czech (Čeština)",
    "da": "Danish (Dansk)",
    "nl": "Dutch (Nederlands)",
    "en": "English",
    "et": "Estonian (Eesti)",
    "fo": "Faroese (Føroyskt)",
    "fil": "Filipino",
    "fi": "Finnish (Suomi)",
    "fr": "French (Français)",
    "gl": "Galician (Galego)",
    "ka": "Georgian (ქართული)",
    "de": "German (Deutsch)",
    "el": "Greek (Ελληνικά)",
    "gu": "Gujarati (ગુજરાતી)",
    "ha": "Hausa",
    "iw": "Hebrew (עברית)",
    "hi": "Hindi (हिन्दी)",
    "hu": "Hungarian (Magyar)",
    "is": "Icelandic (Íslenska)",
    "id": "Indonesian (Bahasa Indonesia)",
    "ga": "Irish (Gaeilge)",
    "it": "Italian (Italiano)",
    "ja": "Japanese (日本語)",
    "kn": "Kannada (ಕನ್ನಡ)",
    "kk": "Kazakh (Қазақ)",
    "km": "Khmer (ខ្មែរ)",
    "rw": "Kinyarwanda",
    "ko": "Korean (한국어)",
    "ku": "Kurdish (Kurdî)",
    "ky": "Kyrgyz (Кыргызча)",
    "lo": "Lao (ລາວ)",
    "lv": "Latvian (Latviešu)",
    "lt": "Lithuanian (Lietuvių)",
    "mk": "Macedonian (Македонски)",
    "ms": "Malay (Bahasa Melayu)",
    "ml": "Malayalam (മലയാളം)",
    "mt": "Maltese (Malti)",
    "mi": "Maori (Māori)",
    "mr": "Marathi (मराठी)",
    "mn": "Mongolian (Монгол)",
    "ne": "Nepali (नेपाली)",
    "no": "Norwegian (Norsk)",
    "or": "Odia (ଓଡ଼ିଆ)",
    "om": "Oromo",
    "ps": "Pashto (پښتو)",
    "fa": "Persian (فارسی)",
    "pl": "Polish (Polski)",
    "pt": "Portuguese (Português)",
    "pa": "Punjabi (ਪੰਜਾਬੀ)",
    "qu": "Quechua",
    "ro": "Romanian (Română)",
    "rm": "Romansh (Rumantsch)",
    "ru": "Russian (Русский)",
    "sr": "Serbian (Српски)",
    "sd": "Sindhi (سنڌي)",
    "si": "Sinhala (සිංහල)",
    "sk": "Slovak (Slovenčina)",
    "sl": "Slovenian (Slovenščina)",
    "so": "Somali",
    "st": "Southern Sotho (Sesotho)",
    "es": "Spanish (Español)",
    "sw": "Swahili (Kiswahili)",
    "sv": "Swedish (Svenska)",
    "tg": "Tajik (Тоҷикӣ)",
    "ta": "Tamil (தமிழ்)",
    "te": "Telugu (తెలుగు)",
    "th": "Thai (ไทย)",
    "tn": "Tswana (Setswana)",
    "tr": "Turkish (Türkçe)",
    "tk": "Turkmen (Türkmen)",
    "uk": "Ukrainian (Українська)",
    "ur": "Urdu (اردو)",
    "uz": "Uzbek (Oʻzbek)",
    "vi": "Vietnamese (Tiếng Việt)",
    "cy": "Welsh (Cymraeg)",
    "fy": "Western Frisian (Frysk)",
    "wo": "Wolof",
    "yo": "Yoruba (Yorùbá)",
    "zu": "Zulu (isiZulu)",
}

DICT_PATH = Path(__file__).parent.parent / "dict.csv"

# Glossary entry: (source, target_spoken, transcription_display).
# - source: the term in the source language the model should listen for
# - target_spoken: how the model should pronounce it (drives the audio + the
#   model's own output transcription)
# - transcription_display: how the frontend should render it in the on-screen
#   transcript. Defaults to target_spoken when absent. Server-side this column
#   is purely round-tripped — only source + target_spoken affect the model.
GlossaryEntry = tuple[str, str, str]


def load_default_glossary() -> list[GlossaryEntry]:
    """Read the seed glossary from dict.csv (used when a client sends none)."""
    if not DICT_PATH.exists():
        return []
    entries: list[GlossaryEntry] = []
    with open(DICT_PATH, encoding="utf-8") as f:
        for row in csv.reader(f):
            if len(row) < 2:
                continue
            src, tgt = row[0].strip(), row[1].strip()
            if not src or not tgt:
                continue
            disp = row[2].strip() if len(row) >= 3 and row[2].strip() else tgt
            entries.append((src, tgt, disp))
    return entries


def _glossary_section(entries: list[GlossaryEntry]) -> str:
    if not entries:
        return ""
    lines = "\n".join(f"- {src} → {tgt}" for src, tgt, _ in entries)
    return (
        "\n\nUse the following glossary for specific terms. Match the source "
        "term case-insensitively (e.g. \"kubernetes\", \"Kubernetes\", and "
        "\"KUBERNETES\" all match a \"Kubernetes\" entry). When you hear any "
        "of these terms, always use the paired translation:\n"
        + lines
    )


MODEL = os.getenv("DEMO_AGENT_MODEL", "gemini-4-live")
SIMUL_MODEL = os.getenv("SIMUL_AGENT_MODEL", "gemini-4-live-translate")

# The 30 prebuilt voices the Live API exposes, with the tone descriptor Google
# publishes for each. Both MODEL and SIMUL_MODEL accept any of them.
#
# This list is a whitelist, not just UI decoration: an unknown voice name makes
# live.connect() fail with `1007 No matching speaker voice found`, and the
# reconnect loop in main.py would retry that failure forever. Everything
# arriving from a client is checked against it.
VOICES: dict[str, str] = {
    "Zephyr": "Bright",
    "Puck": "Upbeat",
    "Charon": "Informative",
    "Kore": "Firm",
    "Fenrir": "Excitable",
    "Leda": "Youthful",
    "Orus": "Firm",
    "Aoede": "Breezy",
    "Callirrhoe": "Easy-going",
    "Autonoe": "Bright",
    "Enceladus": "Breathy",
    "Iapetus": "Clear",
    "Umbriel": "Easy-going",
    "Algieba": "Smooth",
    "Despina": "Smooth",
    "Erinome": "Clear",
    "Algenib": "Gravelly",
    "Rasalgethi": "Informative",
    "Laomedeia": "Upbeat",
    "Achernar": "Soft",
    "Alnilam": "Firm",
    "Schedar": "Even",
    "Gacrux": "Mature",
    "Pulcherrima": "Forward",
    "Achird": "Friendly",
    "Zubenelgenubi": "Casual",
    "Vindemiatrix": "Gentle",
    "Sadachbia": "Lively",
    "Sadaltager": "Knowledgeable",
    "Sulafat": "Warm",
}

# The Live API's own default when no speech_config is supplied.
DEFAULT_VOICE = "Puck"


def resolve_voice(name: str | None) -> str:
    """Return *name* if it is a known voice, else DEFAULT_VOICE.

    Matched case-insensitively so a differently-cased value from a client still
    resolves to the canonical spelling the API expects.
    """
    if not name:
        return DEFAULT_VOICE
    for voice in VOICES:
        if voice.lower() == name.strip().lower():
            return voice
    return DEFAULT_VOICE

SIMUL_LANGUAGES = {
    "af": "Afrikaans",
    "ak": "Akan",
    "sq": "Albanian (Shqip)",
    "am": "Amharic (አማርኛ)",
    "ar": "Arabic (العربية)",
    "hy": "Armenian (Հայերեն)",
    "az": "Azerbaijani (Azərbaycan)",
    "eu": "Basque (Euskara)",
    "be": "Belarusian (Беларуская)",
    "bn": "Bengali (বাংলা)",
    "bg": "Bulgarian (Български)",
    "my": "Burmese (မြန်မာ)",
    "ca": "Catalan (Català)",
    "zh-Hans": "Chinese Simplified (简体中文)",
    "zh-Hant": "Chinese Traditional (繁體中文)",
    "hr": "Croatian (Hrvatski)",
    "cs": "Czech (Čeština)",
    "da": "Danish (Dansk)",
    "nl": "Dutch (Nederlands)",
    "en": "English",
    "et": "Estonian (Eesti)",
    "fil": "Filipino",
    "fi": "Finnish (Suomi)",
    "fr": "French (Français)",
    "gl": "Galician (Galego)",
    "ka": "Georgian (ქართული)",
    "de": "German (Deutsch)",
    "el": "Greek (Ελληνικά)",
    "gu": "Gujarati (ગુજરાતી)",
    "ha": "Hausa",
    "he": "Hebrew (עברית)",
    "hi": "Hindi (हिन्दी)",
    "hu": "Hungarian (Magyar)",
    "is": "Icelandic (Íslenska)",
    "id": "Indonesian (Bahasa Indonesia)",
    "it": "Italian (Italiano)",
    "ja": "Japanese (日本語)",
    "jv": "Javanese (Basa Jawa)",
    "kn": "Kannada (ಕನ್ನಡ)",
    "kk": "Kazakh (Қазақ)",
    "km": "Khmer (ខ្មែរ)",
    "rw": "Kinyarwanda",
    "ko": "Korean (한국어)",
    "lo": "Lao (ລາວ)",
    "lv": "Latvian (Latviešu)",
    "lt": "Lithuanian (Lietuvių)",
    "mk": "Macedonian (Македонски)",
    "ms": "Malay (Bahasa Melayu)",
    "ml": "Malayalam (മലയാളം)",
    "mr": "Marathi (मराठी)",
    "mn": "Mongolian (Монгол)",
    "ne": "Nepali (नेपाली)",
    "no": "Norwegian (Norsk)",
    "fa": "Persian (فارسی)",
    "pl": "Polish (Polski)",
    "pt-BR": "Portuguese - Brazil (Português)",
    "pt-PT": "Portuguese - Portugal (Português)",
    "pa": "Punjabi (ਪੰਜਾਬੀ)",
    "ro": "Romanian (Română)",
    "ru": "Russian (Русский)",
    "sr": "Serbian (Српски)",
    "sd": "Sindhi (سنڌي)",
    "si": "Sinhala (සිංහල)",
    "sk": "Slovak (Slovenčina)",
    "sl": "Slovenian (Slovenščina)",
    "es": "Spanish (Español)",
    "su": "Sundanese (Basa Sunda)",
    "sw": "Swahili (Kiswahili)",
    "sv": "Swedish (Svenska)",
    "ta": "Tamil (தமிழ்)",
    "te": "Telugu (తెలుగు)",
    "th": "Thai (ไทย)",
    "tr": "Turkish (Türkçe)",
    "uk": "Ukrainian (Українська)",
    "ur": "Urdu (اردو)",
    "uz": "Uzbek (Oʻzbek)",
    "vi": "Vietnamese (Tiếng Việt)",
    "zu": "Zulu (isiZulu)",
}

SIMUL_POPULAR_LANGUAGES = [
    "en", "ja", "zh-Hans", "es", "fr", "de", "pt-BR", "ko", "hi", "ar",
]

_SIMUL_CODE_MAP = {
    "iw": "he",
    "zh": "zh-Hans",
    "pt": "pt-BR",
}


def simul_language_code(code: str) -> str:
    """Map internal language codes to BCP-47 codes for the Live Translate API."""
    return _SIMUL_CODE_MAP.get(code, code)


# The translation is played out loud, so a room without headphones can feed it
# straight back into the mic. Browser AEC catches the same-device case; nothing
# catches a PA system. This is the soft backstop for what gets through — a
# hint, not a guarantee, since the model has no ground truth for what it emitted.
_ECHO_GUARD = (
    "Your own translated speech is played through speakers, so the microphone "
    "may pick it up again. If an utterance is your own earlier output coming "
    "back — your voice, repeating what you just said — ignore it and stay "
    "silent instead of translating it. Only translate a human speaker."
)


# A booth, a lecture hall, or a meeting room carries speech the session was
# never set up for — a bystander in a third language, a video playing nearby.
#
# Asking the model to stay silent on those does not work. Told to produce
# nothing it either translates the utterance anyway or parrots it back verbatim,
# and escalating the wording only shifted the mix between those two: measured
# over ten attempts (French into an en/ja session, four successive phrasings
# including an explicit "produce no output at all"), silence happened zero
# times. The model is going to speak; the only thing actually under our control
# is which language it speaks in.
#
# So this routes the case rather than forbidding it. Left alone the model sent
# French to English — the one language in an en/ja room that nobody needed it
# in — so the rule names the destination explicitly and rules out the two
# observed failures, repeating the utterance and picking the other language.
def _off_language_route(target_name: str, avoid: str | None = None) -> str:
    """Send speech outside the session's languages to *target_name*."""
    not_the_other = (
        f" It is especially not {avoid}: a third language is not a reason to "
        f"reach for {avoid}, which you speak only to render what a "
        f"{target_name} speaker said."
        if avoid
        else ""
    )
    return (
        f"Not every utterance will be in one of those languages. A bystander, a "
        f"nearby conversation, or a speaker who switches to a third language "
        f"still reaches your microphone. When you hear one, translate it into "
        f"{target_name} — the same as you would for any other utterance that was "
        f"not in {target_name}. Do not repeat it back in the language it was "
        f"spoken in.{not_the_other} "
        f"A name, a loanword, or a technical term shared with another language "
        f"does not decide the matter — judge by the language the sentence as a "
        f"whole is spoken in. "
    )


def build_system_instruction(
    source_lang: str = "en",
    target_lang: str = "ja",
    glossary_entries: list[GlossaryEntry] | None = None,
) -> str:
    """Build the translator system instruction for the given language pair and glossary."""
    source_name = LANGUAGES.get(source_lang, source_lang)
    target_name = LANGUAGES.get(target_lang, target_lang)
    entries = (
        glossary_entries if glossary_entries is not None else load_default_glossary()
    )
    return (
        f"You are a real-time translator from {source_name} to {target_name}. "
        f"Listen to the incoming audio and immediately output the translated "
        f"version in {target_name}, maintaining the speaker's original tone "
        f"and urgency. "
        f"Translate only the current utterance. Do not repeat, reference, or "
        f"prepend translations from previous turns. Each spoken segment should "
        f"produce exactly one translation of that segment and nothing else. "
        + _off_language_route(target_name)
        + _ECHO_GUARD
        + _glossary_section(entries)
    )


def _glossary_section_bidi(entries: list[GlossaryEntry]) -> str:
    if not entries:
        return ""
    lines = "\n".join(f"- {src} ↔ {tgt}" for src, tgt, _ in entries)
    return (
        "\n\nUse the following glossary for specific terms, in either direction. "
        "Match each term case-insensitively; whenever you hear one side of a pair, "
        "always render it as the other side in your translation:\n" + lines
    )


def build_conversation_instruction(
    lang_a: str = "en",
    lang_b: str = "ja",
    glossary_entries: list[GlossaryEntry] | None = None,
) -> str:
    """Build a bidirectional interpreter instruction for a two-person conversation.

    Unlike the one-way translator, the model auto-detects which of the two
    languages each utterance is in and speaks the translation in the *other*
    language, so both speakers hear each other through the interpreter.
    """
    a = LANGUAGES.get(lang_a, lang_a)
    b = LANGUAGES.get(lang_b, lang_b)
    entries = (
        glossary_entries if glossary_entries is not None else load_default_glossary()
    )
    return (
        f"You are a real-time interpreter for a live, two-way conversation between "
        f"a {a} speaker and a {b} speaker. Everything you say comes out in one of "
        f"those two languages. Every utterance you hear goes down exactly one of "
        f"three routes:\n"
        f"- {a} in → speak the {b} translation.\n"
        f"- {b} in → speak the {a} translation.\n"
        f"- any other language in → speak the {b} translation.\n"
        f"Those three collapse into one test, and it is the only one you need: if "
        f"the utterance was in {b}, reply in {a}; in every other case, reply in "
        f"{b}. {a} is reserved for one job — rendering what a {b} speaker said. "
        f"Work out which silently. Everything you say is the translation itself and "
        f"nothing else — never announce, label, or describe what language you heard, "
        f"and never preface a translation with a note about it. "
        f"Speak naturally as their interpreter, preserving the speaker's original "
        f"tone and urgency. "
        f"Translate only the current utterance. Do not repeat, reference, or prepend "
        f"translations from previous turns. Each spoken segment should produce exactly "
        f"one translation of that segment and nothing else. Never translate into the "
        f"same language the utterance was spoken in, and never echo the original. "
        + _off_language_route(b, avoid=a)
        + _ECHO_GUARD
        + _glossary_section_bidi(entries)
    )
