"""Tone only. It builds an opening line and a notice line. The answer text, the policy wording, the
Sources and the refusal wording are never changed: apply_tone adds a line in front and nothing else."""

MESSAGES = {
    "en": {
        "empathy": "I am sorry for the inconvenience. I will help you resolve this.",
        "thanks": "Thank you for your message.",
        "priority": "I understand this is important, and it is being treated with priority.",
        "composed": "I understand your concern and I am taking it seriously.",
        "on_call": "This has been passed to our on-call team, who will pick it up outside business hours.",
        "next_day": "This has been scheduled for our team on the next working day.",
        "now": "This has been passed to our support team.",
    },
    "hi": {
        "empathy": "असुविधा के लिए हमें खेद है। हम इसे सुलझाने में आपकी मदद करेंगे।",
        "thanks": "आपके संदेश के लिए धन्यवाद।",
        "priority": "हम इसे प्राथमिकता से देख रहे हैं।",
        "composed": "हम आपकी बात गंभीरता से ले रहे हैं।",
        "on_call": "आपका मामला हमारी ऑन-कॉल टीम को भेज दिया गया है।",
        "next_day": "आपका मामला अगले कार्य दिवस के लिए निर्धारित किया गया है।",
        "now": "आपका मामला हमारी सहायता टीम को भेज दिया गया है।",
    },
    "ml": {
        "empathy": "ബുദ്ധിമുട്ടുണ്ടായതിൽ ഖേദിക്കുന്നു. ഇത് പരിഹരിക്കാൻ ഞങ്ങൾ സഹായിക്കാം.",
        "thanks": "നിങ്ങളുടെ സന്ദേശത്തിന് നന്ദി.",
        "priority": "ഞങ്ങൾ ഇത് മുൻഗണനയോടെ പരിശോധിക്കുന്നു.",
        "composed": "നിങ്ങളുടെ കാര്യം ഞങ്ങൾ ഗൗരവമായി എടുക്കുന്നു.",
        "on_call": "നിങ്ങളുടെ അഭ്യർത്ഥന ഞങ്ങളുടെ ഓൺ-കോൾ ടീമിന് കൈമാറി.",
        "next_day": "നിങ്ങളുടെ അഭ്യർത്ഥന അടുത്ത പ്രവൃത്തി ദിവസത്തേക്ക് ഷെഡ്യൂൾ ചെയ്തിട്ടുണ്ട്.",
        "now": "നിങ്ങളുടെ അഭ്യർത്ഥന ഞങ്ങളുടെ സപ്പോർട്ട് ടീമിന് കൈമാറി.",
    },
    "ta": {
        "empathy": "சிரமத்திற்கு வருந்துகிறோம். இதைச் சரிசெய்ய நாங்கள் உதவுவோம்.",
        "thanks": "உங்கள் செய்திக்கு நன்றி.",
        "priority": "இதை முக்கியத்துவத்துடன் பரிசீலித்து வருகிறோம்.",
        "composed": "உங்கள் பிரச்சினையை நாங்கள் தீவிரமாகக் கவனிக்கிறோம்.",
        "on_call": "உங்கள் கோரிக்கை எங்கள் ஆன்-கால் குழுவிற்கு அனுப்பப்பட்டுள்ளது.",
        "next_day": "உங்கள் கோரிக்கை அடுத்த வேலை நாளுக்குத் திட்டமிடப்பட்டுள்ளது.",
        "now": "உங்கள் கோரிக்கை எங்கள் ஆதரவுக் குழுவிற்கு அனுப்பப்பட்டுள்ளது.",
    },
    "te": {
        "empathy": "మీకు కలిగిన అసౌకర్యానికి చింతిస్తున్నాము. దీనిని పరిష్కరించడంలో మేము సహాయం చేస్తాము.",
        "thanks": "మీ సందేశానికి ధన్యవాదాలు.",
        "priority": "మేము దీనిని ప్రాధాన్యతతో పరిశీలిస్తున్నాము.",
        "composed": "మీ సమస్యను మేము సీరియస్‌గా తీసుకుంటున్నాము.",
        "on_call": "మీ అభ్యర్థన మా ఆన్-కాల్ బృందానికి పంపబడింది.",
        "next_day": "మీ అభ్యర్థన తదుపరి పని దినానికి షెడ్యూల్ చేయబడింది.",
        "now": "మీ అభ్యర్థన మా సపోర్ట్ బృందానికి పంపబడింది.",
    },
    "kn": {
        "empathy": "ತೊಂದರೆಗೆ ವಿಷಾದಿಸುತ್ತೇವೆ. ಇದನ್ನು ಪರಿಹರಿಸಲು ನಾವು ಸಹಾಯ ಮಾಡುತ್ತೇವೆ.",
        "thanks": "ನಿಮ್ಮ ಸಂದೇಶಕ್ಕೆ ಧನ್ಯವಾದಗಳು.",
        "priority": "ನಾವು ಇದನ್ನು ಆದ್ಯತೆಯ ಮೇರೆಗೆ ಪರಿಶೀಲಿಸುತ್ತಿದ್ದೇವೆ.",
        "composed": "ನಿಮ್ಮ ಸಮಸ್ಯೆಯನ್ನು ನಾವು ಗಂಭೀರವಾಗಿ ಪರಿಗಣಿಸುತ್ತಿದ್ದೇವೆ.",
        "on_call": "ನಿಮ್ಮ ವಿನಂತಿಯನ್ನು ನಮ್ಮ ಆನ್-ಕಾಲ್ ತಂಡಕ್ಕೆ ಕಳುಹಿಸಲಾಗಿದೆ.",
        "next_day": "ನಿಮ್ಮ ವಿನಂತಿಯನ್ನು ಮುಂದಿನ ಕೆಲಸದ ದಿನಕ್ಕೆ ನಿಗದಿಪಡಿಸಲಾಗಿದೆ.",
        "now": "ನಿಮ್ಮ ವಿನಂತಿಯನ್ನು ನಮ್ಮ ಬೆಂಬಲ ತಂಡಕ್ಕೆ ಕಳುಹಿಸಲಾಗಿದೆ.",
    },
}


def detect_language(text):
    """en, hi, ml, ta, te or kn by script. Romanized text stays en for tone templates."""
    value = str(text or "")
    counts = {
        "hi": sum(1 for c in value if "\u0900" <= c <= "\u097f"),
        "ml": sum(1 for c in value if "\u0d00" <= c <= "\u0d7f"),
        "ta": sum(1 for c in value if "\u0b80" <= c <= "\u0bff"),
        "te": sum(1 for c in value if "\u0c00" <= c <= "\u0c7f"),
        "kn": sum(1 for c in value if "\u0c80" <= c <= "\u0cff"),
    }
    best_lang, best_count = max(counts.items(), key=lambda item: item[1])
    return best_lang if best_count > 0 else "en"


def profile_for(result, risks=()):
    flags = set(result.get("flags", []))
    if risks:
        return "priority"
    if "sarcastic" in flags:
        return "composed"
    if flags & {"frustrated", "negative"}:
        return "empathy"
    if "urgent" in flags:
        return "priority"
    if "positive" in flags:
        return "thanks"
    return "neutral"


def opening_line(profile, language="en"):
    return MESSAGES.get(language, MESSAGES["en"]).get(profile, "")


def notice_line(key, language="en"):
    return MESSAGES.get(language, MESSAGES["en"]).get(key, "")


def apply_tone(text, opening):
    """The original text, unchanged, with the opening line in front of it."""
    text = str(text or "")
    return f"{opening}\n\n{text}" if opening else text