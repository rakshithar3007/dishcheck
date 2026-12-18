from __future__ import annotations

import logging
import os
import re
from typing import Any

logger = logging.getLogger("dishcheck.i18n")

SUPPORTED_LANGUAGES = ("en", "kn", "hi", "mr")
LANGUAGE_NAMES = {
    "en": "English",
    "kn": "ಕನ್ನಡ",
    "hi": "हिन्दी",
    "mr": "मराठी",
}

_QUERY_TRANS_CACHE: dict[tuple[str, str], str] = {}
_RESP_TRANS_CACHE: dict[tuple[str, str], str] = {}

_KANNADA_RE = re.compile(r"[\u0C80-\u0CFF]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")

_MARATHI_MARKERS = (
    "आहे", "आहेत", "नाही", "हवे", "हवी", "हवा", "करा", "सांगा", "कोणते", "कोणती", "कोणता",
    "घटक", "जेवण", "तिखट", "शाकाहारी", "मांसाहारी", "आम्हा", "तुम्हाला", "रेस्टॉरंटमध्ये",
    "पदार्थात", "पदार्थ", "चांगले", "चांगल्या", "वापरले", "दोघांसाठी", "च्या आत", "तेच ठेवा",
    "कमी तिखट", "येथे", "काय", "मिळेल", "मला", "माझे", "तुमचे",
)

_HINDI_MARKERS = (
    "है", "हैं", "नहीं", "चाहिए", "बताइए", "सुझाइए", "कौन", "क्या", "लोगों", "खाना",
    "अंदर", "के लिए", "में", "से", "मसालेदार", "हल्का", "शाकाहारी", "मांसाहारी",
    "मूंगफली", "तैयार", "करें", "रेस्टोरेंट", "अच्छे", "अच्छा", "मेरा", "मेरी", "मुझे",
)

# Deterministic multilingual culinary & dining glossary for instant zero-API cross-lingual retrieval & parsing
_PHRASE_MAP: tuple[tuple[str, str], ...] = (
    # Kannada phrases & dish/ingredient terms
    ("ಪನೀರ್ ಬಟರ್ ಮಸಾಲಾ", "paneer butter masala"),
    ("ಪನೀರ್", "paneer"),
    ("ಚಿಕನ್ ಬಿರಿಯಾನಿ", "chicken biryani"),
    ("ಬಿರಿಯಾನಿ", "biryani"),
    ("ಚಿಕನ್", "chicken"),
    ("ಮಟನ್", "mutton"),
    ("ಸಸ್ಯಾಹಾರಿ", "vegetarian"),
    ("ಮಾಂಸಾಹಾರಿ", "non-vegetarian"),
    ("ಕಡಿಮೆ ಖಾರ", "mild"),
    ("ಖಾರವಿರುವ", "spicy"),
    ("ಖಾರವಾಗಿವೆ", "mild spicy"),
    ("ಖಾರ", "spicy"),
    ("ಪದಾರ್ಥಗಳು", "ingredients"),
    ("ಪದಾರ್ಥಗಳನ್ನು", "ingredients"),
    ("ಪದಾರ್ಥ", "ingredient"),
    ("ಬಳಸುತ್ತಾರೆ", "used"),
    ("ಕಡಲೆಕಾಯಿ", "peanuts"),
    ("ಬೀಜಗಳು", "nuts"),
    ("ಹಾಲು", "dairy milk"),
    ("ನಮ್ಮಿಬ್ಬರಿಗೆ", "for 2 people"),
    ("ಇಬ್ಬರಿಗೆ", "for 2 people"),
    ("ಒಳಗೆ", "under"),
    ("ಊಟವನ್ನು ತಯಾರಿಸಿ", "build meal dinner"),
    ("ಊಟ", "meal dinner"),
    ("ತಯಾರಿಸಿ", "build"),
    ("ಚೆನ್ನಾಗಿವೆ", "good"),
    ("ವಿಮರ್ಶೆಗಳು", "reviews"),
    ("ಬೆಲೆ", "price"),
    ("ಲಭ್ಯವಿದೆ", "available"),
    ("ಖಾದ್ಯಗಳು", "dishes"),
    ("ಖಾದ್ಯದಲ್ಲಿ", "in this dish"),
    ("ಖಾದ್ಯ", "dish"),
    # Hindi phrases & dish/ingredient terms
    ("पनीर बटर मसाला", "paneer butter masala"),
    ("पनीर", "paneer"),
    ("बिरयानी", "biryani"),
    ("चिकन", "chicken"),
    ("मटन", "mutton"),
    ("शाकाहारी", "vegetarian"),
    ("मांसाहारी", "non-vegetarian"),
    ("हल्का मसालेदार", "mild"),
    ("कम तीखा", "mild"),
    ("तीखा", "spicy"),
    ("मसालेदार", "spicy"),
    ("दो लोगों के लिए", "for 2 people"),
    ("दो लोगों", "for 2 people"),
    ("के अंदर", "under"),
    ("मूंगफली", "peanuts"),
    ("काजू", "cashews nuts"),
    ("मेवे", "nuts"),
    ("दूध", "dairy milk"),
    ("सामग्री", "ingredients"),
    ("पूरा खाना तैयार करें", "build full meal dinner starter main course"),
    ("तैयार करें", "build"),
    ("सुझाइए", "recommend suggest"),
    ("खाना", "meal food"),
    ("व्यंजन", "dishes"),
    ("अच्छे हैं", "good"),
    ("समीक्षा", "reviews"),
    ("कीमत", "price"),
    ("डिश में", "in this dish"),
    ("डिश", "dish"),
    # Marathi phrases & dish/ingredient terms
    ("पनीर बटर मसाला", "paneer butter masala"),
    ("शाकाहारी", "vegetarian"),
    ("मांसाहारी", "non-vegetarian"),
    ("कमी तिखट", "mild"),
    ("तिखट", "spicy"),
    ("आम्हा दोघांसाठी", "for 2 people"),
    ("दोघांसाठी", "for 2 people"),
    ("च्या आत", "under"),
    ("जेवण तयार करा", "build meal dinner"),
    ("जेवण", "meal dinner"),
    ("घटक वापरले आहेत", "ingredients used"),
    ("घटक", "ingredients"),
    ("शेंगदाणे", "peanuts"),
    ("काजू", "cashews nuts"),
    ("दूध", "dairy milk"),
    ("पदार्थात", "in this dish"),
    ("पदार्थ", "dishes"),
    ("चांगले आहेत", "good"),
    ("मुख्य पदार्थ", "main course"),
    ("तेच ठेवा", "keep same budget"),
    ("बजेट", "budget"),
    ("किंमत", "price"),
    ("पुनरावलोकने", "reviews"),
)


def normalize_language_code(lang: str | None) -> str:
    code = (lang or "en").strip().lower()[:2]
    return code if code in SUPPORTED_LANGUAGES else "en"


def detect_language(text: str | None, preferred_language: str | None = None) -> str:
    """Detect language from Unicode script & Marathi/Hindi markers, respecting explicit preference for Latin/code-mixed text."""
    q = (text or "").strip()
    pref = normalize_language_code(preferred_language) if preferred_language else None

    if q:
        q_low = q.lower()
        if "in kannada" in q_low or "ಕನ್ನಡದಲ್ಲಿ" in q:
            return "kn"
        if "in hindi" in q_low or "हिंदी में" in q or "हिन्दी में" in q:
            return "hi"
        if "in marathi" in q_low or "मराठीत" in q or "मराठीमध्ये" in q:
            return "mr"
        if "in english" in q_low:
            return "en"

        if _KANNADA_RE.search(q):
            return "kn"

        if _DEVANAGARI_RE.search(q):
            mr_score = sum(1 for m in _MARATHI_MARKERS if m in q)
            hi_score = sum(1 for m in _HINDI_MARKERS if m in q)
            if mr_score > hi_score:
                return "mr"
            if hi_score > mr_score:
                return "hi"
            if pref in ("mr", "hi"):
                return pref
            return "hi"

    return pref or "en"


def _get_groq_client():
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key or api_key == "your_groq_api_key_here":
        return None
    try:
        from groq import Groq
        return Groq(api_key=api_key, timeout=10.0)
    except Exception:
        return None


def translate_query_to_english(text: str, source_lang: str | None = None) -> str:
    """Translate Kannada/Hindi/Marathi/code-mixed queries into English for ChromaDB retrieval & constraint extraction."""
    raw = (text or "").strip()
    if not raw:
        return ""
    lang = normalize_language_code(source_lang or detect_language(raw))
    if lang == "en" and not _KANNADA_RE.search(raw) and not _DEVANAGARI_RE.search(raw):
        return raw

    cache_key = (lang, raw)
    if cache_key in _QUERY_TRANS_CACHE:
        return _QUERY_TRANS_CACHE[cache_key]

    # Step 1: Deterministic culinary glossary replacement (works 100% offline / without LLM key)
    mapped = raw
    for src_term, en_term in _PHRASE_MAP:
        if src_term in mapped:
            mapped = mapped.replace(src_term, f" {en_term} ")
    # Preserve ASCII/numbers/currency while stripping leftover non-ASCII punctuation
    ascii_tokens = re.findall(r"[A-Za-z0-9₹.,?/-]+", mapped)
    deterministic_en = re.sub(r"\s+", " ", " ".join(ascii_tokens)).strip()

    # Step 2: Refine with Groq LLM if available for full natural phrasing
    client = _get_groq_client()
    if client is not None:
        model = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant").strip() or "llama-3.1-8b-instant"
        try:
            resp = client.chat.completions.create(
                model=model,
                temperature=0.0,
                max_tokens=160,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Translate the customer's restaurant query into concise, literal English for menu search. "
                            "Preserve dish names, numbers, budgets (₹), people counts, dietary terms (vegetarian/non-vegetarian), "
                            "and allergens exactly. Output ONLY the English translation."
                        ),
                    },
                    {"role": "user", "content": raw},
                ],
            )
            llm_out = (resp.choices[0].message.content or "").strip()
            if llm_out:
                _QUERY_TRANS_CACHE[cache_key] = llm_out
                return llm_out
        except Exception as exc:
            logger.warning("Groq query translation fallback used (%s): %s", lang, exc)

    final_en = deterministic_en or raw
    _QUERY_TRANS_CACHE[cache_key] = final_en
    return final_en


_STATIC_MESSAGES: dict[str, dict[str, str]] = {
    "insufficient": {
        "en": "Not enough information available in this restaurant's menu or approved review data to answer that confidently.",
        "kn": "ಈ ರೆಸ್ಟೋರೆಂಟ್‌ನ ಮೆನು ಅಥವಾ ಪರಿಶೀಲಿಸಿದ ಗ್ರಾಹಕ ವಿಮರ್ಶೆಗಳಲ್ಲಿ ಇದಕ್ಕೆ ಉತ್ತರಿಸಲು ಸಾಕಷ್ಟು ಮಾಹಿತಿ ಲಭ್ಯವಿಲ್ಲ.",
        "hi": "इस रेस्टोरेंट के मेनू या सत्यापित ग्राहक समीक्षाओं में इसका उत्तर देने के लिए पर्याप्त जानकारी उपलब्ध नहीं है।",
        "mr": "या रेस्टॉरंटच्या मेनू किंवा प्रमाणित ग्राहक पुनरावलोकनांमध्ये याचे उत्तर देण्यासाठी पुरेशी माहिती उपलब्ध नाही.",
    },
    "off_topic": {
        "en": "I can only help with questions about this restaurant's menu, ingredients, allergens, spice levels, prices, and verified guest reviews.",
        "kn": "ನಾನು ಈ ರೆಸ್ಟೋರೆಂಟ್‌ನ ಮೆನು, ಪದಾರ್ಥಗಳು, ಅಲರ್ಜಿ ಮಾಹಿತಿ, ಖಾರದ ಮಟ್ಟ, ಬೆಲೆಗಳು ಮತ್ತು ವಿಮರ್ಶೆಗಳ ಬಗ್ಗೆ ಮಾತ್ರ ಸಹಾಯ ಮಾಡಬಲ್ಲೆ.",
        "hi": "मैं केवल इस रेस्टोरेंट के मेनू, सामग्री, एलर्जी जानकारी, तीखेपन, कीमतों और समीक्षाओं से जुड़े सवालों में मदद कर सकता हूँ।",
        "mr": "मी फक्त या रेस्टॉरंटच्या मेनू, घटक, अ‍ॅलर्जी माहिती, तिखटपणा, किमती आणि पुनरावलोकनांबाबत मदत करू शकतो.",
    },
    "meal_ready_prefix": {
        "en": "Your meal plan is ready!",
        "kn": "ನಿಮ್ಮ ಊಟದ ಯೋಜನೆ ಸಿದ್ಧವಾಗಿದೆ!",
        "hi": "आपका भोजन प्लान तैयार है!",
        "mr": "तुमचा जेवणाचा प्लॅन तयार आहे!",
    },
    "confirm_prompt": {
        "en": "Would you like me to confirm and add these items to your cart?",
        "kn": "ಈ ಖಾದ್ಯಗಳನ್ನು ದೃಢೀಕರಿಸಿ ನಿಮ್ಮ ಕಾರ್ಟ್‌ಗೆ ಸೇರಿಸಲೇ?",
        "hi": "क्या मैं इन व्यंजनों को कन्फर्म करके आपके कार्ट में जोड़ दूँ?",
        "mr": "मी हे पदार्थ कन्फर्म करून तुमच्या कार्टमध्ये जोडू का?",
    },
    "cart_added": {
        "en": "Done! I've added your confirmed meal to the cart.",
        "kn": "ಸರಿ! ದೃಢೀಕರಿಸಿದ ಊಟವನ್ನು ನಿಮ್ಮ ಕಾರ್ಟ್‌ಗೆ ಸೇರಿಸಲಾಗಿದೆ.",
        "hi": "हो गया! आपका कन्फर्म किया गया भोजन कार्ट में जोड़ दिया गया है।",
        "mr": "झाले! तुमचे कन्फर्म केलेले जेवण कार्टमध्ये जोडले आहे.",
    },
}


def get_localized_static(key: str, lang: str) -> str:
    code = normalize_language_code(lang)
    bucket = _STATIC_MESSAGES.get(key) or {}
    return bucket.get(code) or bucket.get("en") or ""


def localize_response(text_en: str, target_lang: str, context_hint: str = "") -> str:
    """Translate an English grounded response into kn/hi/mr while preserving numbers, prices, and dish names."""
    code = normalize_language_code(target_lang)
    raw = (text_en or "").strip()
    if not raw or code == "en":
        return raw

    # Direct exact static template match first
    for key, bucket in _STATIC_MESSAGES.items():
        if raw == bucket["en"]:
            return bucket.get(code, raw)

    cache_key = (code, raw)
    if cache_key in _RESP_TRANS_CACHE:
        return _RESP_TRANS_CACHE[cache_key]

    lang_label = {"kn": "Kannada (ಕನ್ನಡ)", "hi": "Hindi (हिन्दी)", "mr": "Marathi (मराठी)"}[code]
    client = _get_groq_client()
    if client is not None:
        model = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant").strip() or "llama-3.1-8b-instant"
        try:
            resp = client.chat.completions.create(
                model=model,
                temperature=0.1,
                max_tokens=550,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            f"Translate the following restaurant assistant response into natural, polite {lang_label}. "
                            "CRITICAL RULES: Keep all prices (₹), numbers, quantities, order IDs, ratings, and dish names accurate. "
                            "Do NOT invent any new ingredients, allergens, or dishes. Output ONLY the translated response."
                        ),
                    },
                    {"role": "user", "content": raw},
                ],
            )
            translated = (resp.choices[0].message.content or "").strip()
            if translated:
                _RESP_TRANS_CACHE[cache_key] = translated
                return translated
        except Exception as exc:
            logger.warning("Groq response localization fallback (%s): %s", code, exc)

    # Deterministic prefix/suffix localization fallback when offline/no Groq key
    out = raw
    for key, bucket in _STATIC_MESSAGES.items():
        if bucket["en"] in out:
            out = out.replace(bucket["en"], bucket.get(code, bucket["en"]))
    if out == raw:
        prefix = {
            "kn": "ಮೆನು ಮತ್ತು ಪರಿಶೀಲಿಸಿದ ಮಾಹಿತಿಯ ಆಧಾರದ ಮೇಲೆ: ",
            "hi": "मेनू और सत्यापित जानकारी के आधार पर: ",
            "mr": "मेनू आणि प्रमाणित माहितीच्या आधारे: ",
        }.get(code, "")
        out = f"{prefix}{raw}"
    _RESP_TRANS_CACHE[cache_key] = out
    return out


_SMART_DINING_STRINGS: dict[str, dict[str, Any]] = {
    "en": {
        "greeting": "Hello! Welcome to {restaurant_name}. I'm DishCheck, your AI dining assistant. I can help you find dishes based on your taste, preferences and budget. Would you like me to help you choose something?",
        "questions": {
            "is_veg": ("Are you looking for vegetarian or non-vegetarian food today?", ["Vegetarian", "Non-Vegetarian", "You decide"]),
            "spice_max": ("Do you prefer something spicy or mildly flavoured?", ["Mildly spiced", "Medium spice", "Spicy"]),
            "budget_max": ("Do you have a budget per dish in mind?", ["Below ₹250", "Below ₹350", "No budget limit"]),
            "meal_type": ("Would you prefer a filling meal, a starter, or a dessert?", ["Something filling", "Light / Starter", "Dessert"]),
        },
    },
    "kn": {
        "greeting": "ನಮಸ್ಕಾರ! {restaurant_name} ಗೆ ಸ್ವಾಗತ. ನಾನು ನಿಮ್ಮ DishCheck AI ಡೈನಿಂಗ್ ಸಹಾಯಕ. ನಿಮ್ಮ ರುಚಿ, ಆದ್ಯತೆಗಳು ಮತ್ತು ಬಜೆಟ್‌ಗೆ ತಕ್ಕ ಖಾದ್ಯಗಳನ್ನು ಹುಡುಕಲು ನಾನು ಸಹಾಯ ಮಾಡಬಲ್ಲೆ. ನಿಮಗಾಗಿ ಉತ್ತಮ ಖಾದ್ಯಗಳನ್ನು ಸೂಚಿಸಲೇ?",
        "questions": {
            "is_veg": ("ನಿಮಗೆ ಸಸ್ಯಾಹಾರಿ ಅಥವಾ ಮಾಂಸಾಹಾರಿ ಆಹಾರ ಬೇಕೇ?", ["ಸಸ್ಯಾಹಾರಿ (Vegetarian)", "ಮಾಂಸಾಹಾರಿ (Non-Veg)", "ನೀವೇ ಸೂಚಿಸಿ"]),
            "spice_max": ("ನಿಮಗೆ ಕಡಿಮೆ ಖಾರ ಅಥವಾ ಹೆಚ್ಚು ಖಾರದ ಆಹಾರ ಇಷ್ಟವೇ?", ["ಕಡಿಮೆ ಖಾರ (Mild)", "ಮಧ್ಯಮ ಖಾರ (Medium)", "ಹೆಚ್ಚು ಖಾರ (Spicy)"]),
            "budget_max": ("ಪ್ರತಿ ಖಾದ್ಯಕ್ಕೆ ನಿಮ್ಮ ಬಜೆಟ್ ಎಷ್ಟು?", ["₹250 ಒಳಗೆ", "₹350 ಒಳಗೆ", "ಬಜೆಟ್ ಮಿತಿ ಇಲ್ಲ"]),
            "meal_type": ("ನಿಮಗೆ ಪೂರ್ಣ ಊಟ, ಸ್ಟಾರ್ಟರ್ ಅಥವಾ ಸಿಹಿತಿಂಡಿ ಬೇಕೇ?", ["ಪೂರ್ಣ ಊಟ", "ಸ್ಟಾರ್ಟರ್", "ಸಿಹಿತಿಂಡಿ"]),
        },
    },
    "hi": {
        "greeting": "नमस्ते! {restaurant_name} में आपका स्वागत है। मैं DishCheck हूँ, आपका AI डाइनिंग असिस्टेंट। मैं आपकी पसंद, स्वाद और बजट के अनुसार सही व्यंजन चुनने में मदद कर सकता हूँ। क्या मैं आपके लिए कुछ सुझाऊँ?",
        "questions": {
            "is_veg": ("आपको शाकाहारी या मांसाहारी भोजन चाहिए?", ["शाकाहारी (Vegetarian)", "मांसाहारी (Non-Veg)", "आप तय करें"]),
            "spice_max": ("क्या आपको हल्का मसालेदार या तीखा खाना पसंद है?", ["हल्का मसालेदार (Mild)", "मध्यम (Medium)", "तीखा (Spicy)"]),
            "budget_max": ("प्रति व्यंजन आपका बजट क्या है?", ["₹250 से कम", "₹350 से कम", "कोई बजट सीमा नहीं"]),
            "meal_type": ("क्या आप भरपेट भोजन, स्टार्टर या मिठाई पसंद करेंगे?", ["भरपेट भोजन", "स्टार्टर", "मिठाई"]),
        },
    },
    "mr": {
        "greeting": "नमस्कार! {restaurant_name} मध्ये तुमचे स्वागत आहे. मी DishCheck, तुमचा AI डायनिंग असिस्टंट आहे. तुमच्या चवीनुसार आणि बजेटनुसार योग्य पदार्थ निवडण्यात मी मदत करू शकतो. मी काही पदार्थ सुचवू का?",
        "questions": {
            "is_veg": ("तुम्हाला शाकाहारी की मांसाहारी जेवण हवे आहे?", ["शाकाहारी (Vegetarian)", "मांसाहारी (Non-Veg)", "तुम्ही सुचवा"]),
            "spice_max": ("तुम्हाला कमी तिखट की जास्त तिखट पदार्थ आवडतात?", ["कमी तिखट (Mild)", "मध्यम तिखट (Medium)", "जास्त तिखट (Spicy)"]),
            "budget_max": ("प्रति पदार्थ तुमचे बजेट किती आहे?", ["₹250 च्या आत", "₹350 च्या आत", "बजेट मर्यादा नाही"]),
            "meal_type": ("तुम्हाला पूर्ण जेवण, स्टार्टर की गोड पदार्थ हवा आहे?", ["पूर्ण जेवण", "स्टार्टर", "गोड पदार्थ"]),
        },
    },
}


def get_smart_dining_strings(lang: str) -> dict[str, Any]:
    return _SMART_DINING_STRINGS.get(normalize_language_code(lang), _SMART_DINING_STRINGS["en"])
