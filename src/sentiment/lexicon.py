"""Cue lists for the rule-based sentiment classifier (English, Hindi, Malayalam, Tamil, Telugu, Kannada).

Every list holds English, Hindi (Devanagari + Roman), Malayalam (native + Roman),
Tamil (native + Roman), Telugu (native + Roman), and Kannada (native + Roman).
A phrase ending in * matches any word that starts with it. Latin phrases match
whole words only; non-Latin phrases match as substrings.
"""
import re
import unicodedata

NEGATIVE = (
    "disappointed", "disappointing", "unhappy", "terrible", "awful", "horrible", "worst", "useless",
    "unacceptable", "ridiculous", "disgusting", "pathetic", "poor service", "bad service", "not happy",
    "not satisfied", "dissatisfied", "angry", "upset", "annoyed", "annoying", "scam", "rubbish", "garbage",
    "furious", "outraged", "worthless", "never again",
    # Hindi
    "बहुत खराब", "खराब", "बेकार", "निराश", "नाराज", "परेशान", "घटिया", "धोखा",
    "bahut kharab", "bahut kharaab", "kharab", "kharaab", "bekar", "bekaar", "nirash", "naraz", "pareshan",
    "ghatiya", "dhokha",
    # Malayalam
    "വളരെ മോശം", "മോശം", "നിരാശ", "ദേഷ്യം", "ശല്യം", "പ്രയോജനമില്ല",
    "valare mosham", "mosham", "nirasha", "deshyam", "upayogamilla",
    # Tamil
    "மிகவும் மோசம்", "മോசம்", "மோசமான", "கோபம்", "ஏமாற்றம்", "பயனில்லை", "வேஸ்ட்",
    "romba mosam", "mosam", "mosamana", "kovam", "romba kovam", "kopathil", "emattram", "payanillai",
    # Telugu
    "చాలా చెత్త", "చెత్త", "కోపం", "నిరాశ", "దారుణం", "పనికిరాదు",
    "chala chetta", "chettaga", "kopam", "nirasa", "darunam", "panikiradu",
    # Kannada
    "ತುಂಬಾ ಕೆಟ್ಟ", "ಕೆಟ್ಟ", "ಕೋಪ", "ನಿರಾಸೆ", "ಪ್ರಯೋಜನವಿಲ್ಲ", "ದಾರಿದ್ರ್ಯ",
    "tumba ketta", "ketta", "kopa", "tumba kopa", "nirase", "prayojanavilla",
)

FRUSTRATED = (
    "frustrated", "frustrating", "fed up", "sick of", "tired of", "had enough", "how many times",
    "waste of time", "nobody is helping", "no one is helping", "no one helps", "nobody helps",
    "not listening", "no one is listening", "still not", "still no", "still doesn't", "still hasn't",
    "still haven't", "still waiting", "yet again", "once again", "every time", "third time", "second time",
    "again and again", "i already told", "i have already", "i have asked",
    # Hindi
    "तंग आ गया", "तंग आ गई", "थक गया", "थक गई", "कब तक", "बार बार", "कोई सुन नहीं रहा", "अभी तक नहीं",
    "tang aa gaya", "tang aa gayi", "thak gaya", "thak gayi", "kab tak", "baar baar", "koi sun nahi raha",
    "abhi tak nahi",
    # Malayalam
    "മടുത്തു", "എത്ര തവണ", "വീണ്ടും വീണ്ടും", "ആരും ശ്രദ്ധിക്കുന്നില്ല",
    "madutthu", "madutu", "ethra thavana", "veendum veendum",
    # Tamil
    "வெறுத்துவிட்டது", "எத்தனை முறை", "மீண்டும் மீண்டும்", "யாரும் கேட்கவில்லை", "இன்னும் வரவில்லை",
    "innum varala", "innum varavillai", "ethana murai", "yarum kekkala", "veruthupochu",
    # Telugu
    "విసిగిపోయాను", "ఎన్ని సార్లు", "మళ్ళీ మళ్ళీ", "ఎవరూ పట్టించుకోవట్లేదు", "ఇంకా రాలేదు",
    "inkaa raledu", "inka raledu", "enni sarlu", "visigipoyanu", "evaru pattinchukovatledu",
    # Kannada
    "ಬೇಸತ್ತು ಹೋಗಿದ್ದೇನೆ", "ಎಷ್ಟು ಸಾರಿ", "ಮತ್ತೆ ಮತ್ತೆ", "ಯಾರೂ ಕೇಳುತ್ತಿಲ್ಲ", "ಇನ್ನೂ ಬಂದಿಲ್ಲ",
    "innu bandilla", "eshtu sari", "besattu hogiddene", "yaru keluttilla",
)

URGENT = (
    "urgent", "urgently", "immediately", "asap", "right now", "right away", "emergency",
    "as soon as possible", "critical", "need help now", "this instant",
    # Hindi
    "जल्दी", "तुरंत", "फौरन", "ज़रूरी", "जरूरी", "आपातकाल",
    "jaldi", "turant", "foran", "zaruri", "zaroori", "jaruri",
    # Malayalam
    "അടിയന്തരം", "അടിയന്തര", "ഉടൻ", "പെട്ടെന്ന്",
    "adiyanthiram", "udane", "udan", "pettannu",
    # Tamil
    "அவசரம்", "உடனடியாக", "உடனே", "சீக்கிரம்",
    "avasaram", "udanadiyaga", "udane", "seekiram",
    # Telugu
    "అత్యవసరం", "వెంటనే", "తక్షణమే", "త్వరగా",
    "atyavasaram", "ventane", "thakshaname", "twaraga",
    # Kannada
    "ತುರ್ತು", "ತಕ್ಷಣ", "ಬೇಗ", "ಅತ್ಯವಸರ",
    "turtu", "taksana", "takshana", "bega",
)

THANKS = (
    "thank you", "thanks", "thank u", "thx", "much appreciated", "appreciat*",
    "धन्यवाद", "शुक्रिया", "dhanyavad", "shukriya", "shukria",
    "നന്ദി", "nanni",
    "நன்றி", "nandri",
    "ధన్యవాదాలు", "dhanyavadalu",
    "ಧನ್ಯವಾದಗಳು", "dhanyavadagalu",
)

PRAISE = (
    "great", "excellent", "wonderful", "fantastic", "amazing", "brilliant", "perfect", "awesome", "lovely",
    "nice", "good job", "well done", "so helpful", "very helpful", "love how", "love that", "bravo", "genius",
    "congratulations",
    "बहुत बढ़िया", "बढ़िया", "शाबाश", "वाह", "bahut badhiya", "badhiya", "bahut accha", "shabash", "wah",
    "കൊള്ളാം", "ഭേഷ്", "kollam",
    "அருமை", "சூப்பர்", "நல்லது", "aruma*", "nalla",
    "అద్భుతం", "బాగుంది", "adbhutam", "bagundi",
    "ಅದ್ಭುತ", "ಚೆನ್ನಾಗಿದೆ", "adbhuta", "chennagide",
)

FAILURE = (
    "again and again", "yet again", "once again", "another", "not working", "doesn't work", "does not work",
    "didn't work", "did not work", "stopped working", "broken", "failed", "failure", "charged twice",
    "duplicate", "lost", "delayed", "delay", "ignored", "ignoring", "ignore", "wrong", "waiting",
    "no response", "never arrived", "didn't arrive", "did not arrive", "not arrived", "not received",
    "haven't received", "crashed", "stuck", "error", "missing", "damaged", "defective",
    "exploded", "explode", "caught fire", "melted", "shattered", "ruined", "spoiled", "dead on arrival",
    # Hindi
    "फिर से", "दोबारा", "काम नहीं", "नहीं आया", "अभी तक नहीं", "देर",
    "phir se", "dobara", "kaam nahi", "nahi aaya", "abhi tak nahi",
    # Malayalam
    "വീണ്ടും", "പ്രവർത്തിക്കുന്നില്ല", "വന്നില്ല", "താമസം",
    "veendum", "pravarthikkunnilla", "vannilla", "thamasam",
    # Tamil
    "வேலை செய்யவில்லை", "வரவில்லை", "தாமதம்", "உடைந்துவிட்டது", "புறக்கணிக்கிறீர்கள்",
    "velai seiyavilla", "varala", "varavillai", "thamatham", "odanjiduchu",
    # Telugu
    "పని చేయడం లేదు", "రాలేదు", "ఆలస్యం", "పగిలిపోయింది",
    "pani cheyatledu", "raledu", "alasyam", "pagilipoyindi",
    # Kannada
    "ಕೆಲಸ ಮಾಡುತ್ತಿಲ್ಲ", "ಬಂದಿಲ್ಲ", "ತಡವಾಗಿದೆ", "ಒಡೆದುಹೋಗಿದೆ",
    "kelasa maduttilla", "bandilla", "tadavagide", "odeduhogide",
)

SARCASM_STRONG = (
    "thanks for nothing", "thank you for nothing", "yeah right", "oh great", "just great", "oh wonderful",
    "just wonderful", "oh perfect", "oh brilliant", "what a joke", "nice going", "/s", "🙄", "😒",
    "wah kya service", "वाह क्या सर्विस", "സൂപ്പർ സർവീസ്", "அருமையான சேவை",
)

# Catches extreme-delay or unaddressed harm descriptions that often accompany sarcastic praise
DELAY_OR_HARM_RES = (
    re.compile(r"\btook\s+(?:a\s+month|months|\d+\s+(?:weeks?|months?))\b"),
    re.compile(r"\b(?:for|after)\s+(?:a\s+month|months|weeks|\d+\s+(?:days|weeks|months))\b"),
    re.compile(r"\b(?:exploded|caught\s+fire|melted|shattered|burned|burnt|broke\s+apart|stopped\s+working)\b"),
    re.compile(r"\b(?:ignoring|ignored)\s+(?:me|us|my|messages?|tickets?|emails?)\b"),
)

RESOLVED = (
    "has been resolved", "been resolved", "is resolved", "was resolved", "got resolved", "been solved",
    "is solved", "was solved", "got solved", "been fixed", "is fixed", "was fixed", "got fixed", "it works now",
    "works now", "working now", "works fine now", "problem is gone", "issue is gone", "all good now",
    "got my refund", "received my refund", "refund received",
    "hal ho gaya", "solve ho gaya", "theek ho gaya", "thik ho gaya", "हल हो गया", "ठीक हो गया",
    "समाधान हो गया", "ശരിയായി", "പരിഹരിച്ചു", "shariyayi", "pariharichu",
    "சரியாகிவிட்டது", "சரி செய்யப்பட்டது", "sariyagivittathu",
    "పరిష్కారమైంది", "సరిపోయింది", "saripoyindi",
    "ಸರಿಯಾಗಿದೆ", "ಪರಿಹಾರವಾಗಿದೆ", "sariyagide",
)
NOT_RESOLVED_RE = re.compile(
    r"(?:\bnot|n't|\bnever|\bnahi|\bnahin|\billa|\billai|\bledu)\s+(?:\w+\s+){0,2}"
    r"(?:resolved|solved|fixed|working|works|arrived|received)\b"
)

SOFTENERS = ("not bad", "no problem", "not a problem", "no worries")

_cache = {}


def _pattern(phrase):
    pattern = _cache.get(phrase)
    if pattern is None:
        prefix = phrase.endswith("*")
        core = unicodedata.normalize("NFC", phrase[:-1] if prefix else phrase).lower()
        if core.isascii():
            body = r"(?<![a-z0-9])" + re.escape(core) + ("" if prefix else r"(?![a-z0-9])")
        else:
            body = re.escape(core)
        pattern = _cache[phrase] = re.compile(body)
    return pattern


def normalize(text):
    value = unicodedata.normalize("NFC", str(text or "")).lower()
    value = value.replace("\u2019", "'").replace("\u2018", "'")
    for phrase in SOFTENERS:
        value = value.replace(phrase, " okay ")
    return value


def hits(text, phrases):
    """The distinct phrases from the list that appear in the already normalised text."""
    return sorted({phrase for phrase in phrases if _pattern(phrase).search(text)})


def has_any(text, phrases):
    return bool(hits(text, phrases))


def has_delay_or_harm(text):
    return any(rx.search(text) for rx in DELAY_OR_HARM_RES)
