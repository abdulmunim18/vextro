"""Language handling for the shopping assistant.

The assistant answers from fixed templates, so it can only follow the
shopper's language if every template exists in that language. This module
detects English, Roman Urdu and Urdu script, normalizes Urdu script into the
Latin vocabulary the parser understands, and renders the reply templates.
"""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

Language = str  # "en", "roman_ur" or "ur"

SUPPORTED_LANGUAGES = ("en", "roman_ur", "ur")
PAKISTAN_TIME = ZoneInfo("Asia/Karachi")

_URDU_LETTER = re.compile(r"[؀-ۿ]")
_URDU_DIGITS = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹"
    "٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)

ROMAN_URDU_WORDS = frozenset(
    {
        "hai", "hain", "kya", "kia", "kaun", "kon", "konsa", "konsi", "kaunsa",
        "kaunsi", "kitna", "kitni", "kitne", "batao", "bataen", "bataein",
        "bata", "btao", "dikhao", "dikha", "dikhaen", "karo", "kro", "krdo",
        "kardo", "chahiye", "chaiye", "chahye", "andar", "ander", "andr",
        "wala", "wali", "wale", "walay", "aur", "nahi", "nhi", "nahin", "acha",
        "achha", "achi", "achhi", "sasta", "sasti", "mehnga", "mehngi",
        "qeemat", "kab", "abhi", "lena", "loon", "lun", "khareed", "kharid",
        "khareedna", "kharidna", "hazar", "hazaar", "lakh", "lac", "tak",
        "mein", "mujhe", "mera", "meri", "mere", "yeh", "ye", "woh", "wo",
        "iska", "iski", "iske", "uska", "uski", "dusra", "doosra", "dusre",
        "pehla", "pehle", "pehlay", "ji", "jee", "theek", "salam", "assalam",
        "bhai", "pe", "par", "se", "ka", "ki", "ke", "ko", "na", "haan", "han",
        "jab", "tab", "sab", "dono", "muqabla", "farq", "behtar", "lagao",
        "lagado", "bana", "banao", "intezar", "scene", "chalti", "chalta",
    }
)
ENGLISH_WORDS = frozenset(
    {
        "the", "what", "which", "is", "are", "was", "price", "show", "me",
        "recommend", "under", "below", "best", "please", "how", "much",
        "compare", "and", "of", "for", "with", "a", "an", "does", "do",
        "can", "should", "i", "it", "this", "that", "one", "has", "have",
        "better", "cheapest", "lowest", "tell", "find", "give", "want",
        "need", "buy", "wait", "history", "alert", "notify", "when", "drops",
        "who", "makes", "world", "between", "than", "or", "my", "you",
        "hello", "hi", "thanks", "thank", "yes", "no", "cancel", "confirm",
    }
)

# Urdu script phrases mapped to the words the parser and the catalog use.
# Longer phrases are replaced first.
URDU_TO_LATIN: dict[str, str] = {
    "آئی فون": "iphone", "آئیفون": "iphone", "ائی فون": "iphone",
    "سام سنگ": "samsung", "سامسنگ": "samsung", "گلیکسی": "galaxy",
    "انفنکس": "infinix", "انفینکس": "infinix", "ٹیکنو": "tecno",
    "ویوو": "vivo", "اوپو": "oppo", "شیاؤمی": "xiaomi", "شاؤمی": "xiaomi",
    "ریڈمی": "redmi", "ریئلمی": "realme", "ریلمی": "realme", "ہواوے": "huawei",
    "نوکیا": "nokia", "موٹرولا": "motorola", "ون پلس": "oneplus", "پکسل": "pixel",
    "ایپل": "apple", "آئی پیڈ": "ipad", "میک بک": "macbook", "ہائیر": "haier",
    "ڈاولینس": "dawlance", "گری": "gree", "اورینٹ": "orient",
    "پرو میکس": "pro max", "پرو": "pro", "میکس": "max", "الٹرا": "ultra",
    "پلس": "plus", "لائٹ": "lite", "نوٹ": "note",
    "موبائل فون": "mobile", "موبائل": "mobile", "فون": "phone",
    "لیپ ٹاپ": "laptop", "لیپٹاپ": "laptop", "ٹیبلٹ": "tablet",
    "سمارٹ واچ": "smartwatch", "اسمارٹ واچ": "smartwatch", "گھڑی": "watch",
    "ائیربڈز": "earbuds", "ایئربڈز": "earbuds", "ہیڈفون": "headphones",
    "ہینڈز فری": "handsfree", "اے سی": "ac", "ٹی وی": "tv", "فریج": "fridge",
    "واشنگ مشین": "washing machine", "مائیکرو ویو": "microwave",
    "مائکروویو": "microwave",
    "ہزار": "hazar", "لاکھ": "lakh", "روپے": "rs", "روپیہ": "rs",
    "کے اندر": "ke andar", "اندر": "andar", "تک": "tak", "سے کم": "se kam",
    "قیمت": "qeemat", "ریٹ": "rate", "ریم": "ram", "سٹوریج": "storage",
    "اسٹوریج": "storage", "بیٹری": "battery", "کیمرہ": "camera",
    "کیمرا": "camera", "پروسیسر": "processor", "ڈسپلے": "display",
    "اسکرین": "screen", "موازنہ": "compare", "مقابلہ": "muqabla",
    "فرق": "farq", "بہترین": "best", "بہتر": "behtar", "سستا": "sasta",
    "سب سے سستا": "cheapest", "اچھا": "acha", "اچھی": "achi",
    "بتائیں": "batao", "بتاؤ": "batao", "بتا دیں": "batao",
    "دکھائیں": "dikhao", "دکھاؤ": "dikhao", "چاہیے": "chahiye",
    "چاہئے": "chahiye", "الرٹ": "alert", "اطلاع": "notify",
    "کب": "kab", "خریدوں": "khareedun", "خریدنا": "khareedna",
    "ابھی": "abhi", "انتظار": "intezar", "ہسٹری": "history",
    "تاریخ": "history", "کیا": "kya", "ہے": "hai", "ہیں": "hain",
    "کی": "ki", "کا": "ka", "کے": "ke", "میں": "mein", "اور": "aur",
    "یہ": "ye", "دوسرا": "dusra", "دوسرے": "dusre", "پہلا": "pehla",
    "پہلے": "pehle", "ہاں": "haan", "جی": "ji", "نہیں": "nahi",
    "شکریہ": "thanks", "سلام": "salam", "السلام علیکم": "assalam",
}
_URDU_PHRASES = sorted(URDU_TO_LATIN, key=len, reverse=True)

AFFIRMATIVE = re.compile(
    r"^\s*(?:yes|yeah|yep|confirm|confirmed|ok|okay|sure|done|haan|han|"
    r"haan ji|ji|jee|ji haan|ji han|theek hai|thik hai|kar do|krdo|kardo|"
    r"bana do|banado|lagao|laga do|lagado)\b[\s.!]*$",
)
NEGATIVE = re.compile(
    r"^\s*(?:no|nope|cancel|stop|nahi|nhi|nahin|mat|mat karo|rehne do|"
    r"rehnay do|chhoro|chodo|nahi chahiye)\b[\s.!]*$",
)


def normalize_for_parsing(message: str) -> str:
    """Return the message with Urdu digits and common Urdu words in Latin.

    Latin-only messages are returned unchanged, so English and Roman Urdu
    parsing behave exactly as before.
    """

    text = message.translate(_URDU_DIGITS)
    if not _URDU_LETTER.search(text):
        return text
    for phrase in _URDU_PHRASES:
        text = text.replace(phrase, f" {URDU_TO_LATIN[phrase]} ")
    # Urdu punctuation that would otherwise stick to words.
    text = text.replace("؟", " ? ").replace("،", " , ").replace("۔", " . ")
    return " ".join(text.split())


def detect_language(message: str) -> Language | None:
    """Return the message's language, or ``None`` when it does not say.

    Short replies such as "ok", "2" or a product name carry no language
    signal; the caller then keeps the conversation's language.
    """

    if len(_URDU_LETTER.findall(message)) >= 2:
        return "ur"
    tokens = re.findall(r"[a-z]+", message.lower())
    roman = sum(token in ROMAN_URDU_WORDS for token in tokens)
    english = sum(token in ENGLISH_WORDS for token in tokens)
    if roman == 0 and english == 0:
        return None
    return "roman_ur" if roman >= english else "en"


def is_affirmative(message: str) -> bool:
    return bool(AFFIRMATIVE.match(normalize_for_parsing(message).lower()))


def is_negative(message: str) -> bool:
    return bool(NEGATIVE.match(normalize_for_parsing(message).lower()))


def format_pkr(value: object) -> str:
    """Format an amount as "PKR 442,395", keeping paisa only when present."""

    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return f"PKR {value}"
    if amount == amount.to_integral_value():
        return f"PKR {int(amount):,}"
    return f"PKR {amount:,.2f}"


def as_datetime(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def format_date(value: object) -> str:
    moment = as_datetime(value)
    if moment is None:
        return str(value)
    if moment.tzinfo is not None:
        moment = moment.astimezone(PAKISTAN_TIME)
    return f"{moment.day} {moment:%b %Y}"


def age_in_days(value: object, *, now: datetime | None = None) -> int | None:
    moment = as_datetime(value)
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=PAKISTAN_TIME)
    current = now or datetime.now(PAKISTAN_TIME)
    return max((current - moment).days, 0)


# Every reply the assistant can give, in each supported language.
TEMPLATES: dict[str, dict[str, str]] = {
    "greeting": {
        "en": "Hello! I can find products, answer specification and price questions, compare models, show price history, recommend options within a budget, give buy/wait guidance, and create price alerts. Try: 'phones under 80k'.",
        "roman_ur": "Assalam o Alaikum! Main products dhoond sakta hoon, specs aur price bata sakta hoon, models compare kar sakta hoon, price history dikha sakta hoon, budget ke andar recommendations de sakta hoon, abhi lena hai ya intezar karna hai bata sakta hoon, aur price alert laga sakta hoon. Misal: '80k ke andar phone recommend karo'.",
        "ur": "السلام علیکم! میں پراڈکٹس ڈھونڈ سکتا ہوں، اسپیکس اور قیمت بتا سکتا ہوں، ماڈلز کا موازنہ کر سکتا ہوں، قیمت کی ہسٹری دکھا سکتا ہوں، بجٹ کے اندر مشورہ دے سکتا ہوں، اور قیمت کا الرٹ لگا سکتا ہوں۔ مثال: '80 ہزار کے اندر موبائل بتائیں'۔",
    },
    "acknowledgement": {
        "en": "Sure. You can ask about a product's price, specifications, a comparison, its price history, or recommendations within your budget.",
        "roman_ur": "Ji. Aap product ki price, specifications, comparison, price history ya apne budget ke andar recommendation pooch sakte hain.",
        "ur": "جی۔ آپ کسی پراڈکٹ کی قیمت، اسپیکس، موازنہ، قیمت کی ہسٹری یا اپنے بجٹ کے اندر مشورہ پوچھ سکتے ہیں۔",
    },
    "out_of_scope": {
        "en": "Sorry, I can't help with that request. I can only help with VEXTRO products, current prices, specifications, comparisons, stored price history, budget recommendations, buy/wait guidance, and price alerts. Try asking: 'best phone under 80k'.",
        "roman_ur": "Maazrat, main is sawal mein madad nahi kar sakta. Main sirf VEXTRO products, un ki current prices, specifications, comparison, price history, budget recommendations, kharidne ke waqt aur price alerts mein madad karta hoon. Misal: '80k ke andar best phone recommend karo'.",
        "ur": "معذرت، میں اس سوال میں مدد نہیں کر سکتا۔ میں صرف VEXTRO کی پراڈکٹس، ان کی موجودہ قیمتوں، اسپیکس، موازنے، قیمت کی ہسٹری، بجٹ کے مشورے اور قیمت کے الرٹس میں مدد کرتا ہوں۔",
    },
    "declined_part": {
        "en": " I can't help with the rest of your message.",
        "roman_ur": " Aap ke message ke baqi hisse mein main madad nahi kar sakta.",
        "ur": " آپ کے پیغام کے باقی حصے میں میں مدد نہیں کر سکتا۔",
    },
    "clarify_scope": {
        "en": "Your request seems to be about the catalog, but I need a product category, brand/model, or budget to answer it. For example: 'gaming laptop under 150k' or 'Samsung Galaxy A55 price'.",
        "roman_ur": "Aap ki request catalog se related lagti hai, lekin mujhe sahi jawab ke liye product category, brand/model, ya budget clear chahiye. Misal: '150k ke andar gaming laptop' ya 'Samsung Galaxy A55 ki price'.",
        "ur": "آپ کا سوال کیٹلاگ سے متعلق لگتا ہے، لیکن صحیح جواب کے لیے مجھے کیٹیگری، برانڈ/ماڈل یا بجٹ چاہیے۔ مثال: '150 ہزار کے اندر لیپ ٹاپ'۔",
    },
    "clarify_product": {
        "en": "Which product do you mean? Please write its name, for example 'Samsung Galaxy A55'.",
        "roman_ur": "Aap kis product ki baat kar rahe hain? Us ka naam likhein, misal: 'Samsung Galaxy A55'.",
        "ur": "آپ کس پراڈکٹ کی بات کر رہے ہیں؟ اس کا نام لکھیں، مثال: 'Samsung Galaxy A55'۔",
    },
    "which_product": {
        "en": "Which product do you mean? {choices}.",
        "roman_ur": "Aap kaunsa product keh rahe hain? {choices}.",
        "ur": "آپ کون سی پراڈکٹ کہہ رہے ہیں؟ {choices}۔",
    },
    "not_found": {
        "en": "I could not find that product in the VEXTRO catalog. Please include a brand and model, for example 'Samsung Galaxy A55'.",
        "roman_ur": "Mujhe ye product VEXTRO catalog mein nahi mila. Brand aur model ka naam likhein, misal: 'Samsung Galaxy A55'.",
        "ur": "مجھے یہ پراڈکٹ VEXTRO کیٹلاگ میں نہیں ملی۔ برانڈ اور ماڈل کا نام لکھیں، مثال: 'Samsung Galaxy A55'۔",
    },
    "not_found_suggestions": {
        "en": "I could not find that exact model in the VEXTRO catalog. Did you mean one of these? {choices}.",
        "roman_ur": "Ye exact model VEXTRO catalog mein nahi mila. Kya aap in mein se koi keh rahe hain? {choices}.",
        "ur": "یہ ماڈل VEXTRO کیٹلاگ میں نہیں ملا۔ کیا آپ ان میں سے کوئی کہہ رہے ہیں؟ {choices}۔",
    },
    "found_products": {
        "en": "I found {names}. Ask me for the lowest price, comparison, price history, buy/wait guidance, alternatives, or a price alert.",
        "roman_ur": "Mujhe ye mile: {names}. Aap lowest price, comparison, price history, abhi lena hai ya nahi, alternatives ya price alert pooch sakte hain.",
        "ur": "مجھے یہ ملیں: {names}۔ آپ قیمت، موازنہ، قیمت کی ہسٹری، متبادل یا الرٹ پوچھ سکتے ہیں۔",
    },
    "spec_unavailable_no_product": {
        "en": "I did not find verified {fields} information for this product in the VEXTRO catalog. I won't guess.",
        "roman_ur": "Mujhe is product ki verified {fields} information VEXTRO catalog mein nahi mili. Main andaza laga kar ghalat jawab nahi dunga.",
        "ur": "مجھے اس پراڈکٹ کی {fields} کی تصدیق شدہ معلومات VEXTRO کیٹلاگ میں نہیں ملیں۔ میں اندازے سے جواب نہیں دوں گا۔",
    },
    "spec_unavailable": {
        "en": "I did not find verified {fields} information for {name} in the VEXTRO catalog. I won't guess.",
        "roman_ur": "Mujhe {name} ki verified {fields} information VEXTRO catalog mein nahi mili. Main andaza laga kar ghalat jawab nahi dunga.",
        "ur": "مجھے {name} کی {fields} کی تصدیق شدہ معلومات VEXTRO کیٹلاگ میں نہیں ملیں۔ میں اندازے سے جواب نہیں دوں گا۔",
    },
    "spec_partly_missing": {
        "en": " {fields} information is not in the catalog.",
        "roman_ur": " Catalog mein {fields} information nahi mili.",
        "ur": " کیٹلاگ میں {fields} کی معلومات نہیں ملیں۔",
    },
    "no_specs": {
        "en": "No structured specifications are stored yet",
        "roman_ur": "Abhi koi structured specifications save nahi",
        "ur": "ابھی کوئی اسپیکس محفوظ نہیں",
    },
    "details": {
        "en": "{name}: {details}.",
        "roman_ur": "{name}: {details}.",
        "ur": "{name}: {details}۔",
    },
    "details_price": {
        "en": " Lowest available price: {price}.",
        "roman_ur": " Sab se kam available price: {price}.",
        "ur": " سب سے کم دستیاب قیمت: {price}۔",
    },
    "details_out_of_stock": {
        "en": " It is currently out of stock on all tracked stores.",
        "roman_ur": " Abhi ye kisi bhi tracked store par stock mein nahi.",
        "ur": " یہ ابھی کسی بھی ٹریک کیے گئے اسٹور پر اسٹاک میں نہیں۔",
    },
    "claim_ram_listed": {
        "en": " You mentioned {claimed}GB RAM; the catalog lists {listed} for {name}.",
        "roman_ur": " Aap ne {claimed}GB RAM kaha; catalog mein {name} ki RAM {listed} listed hai.",
        "ur": " آپ نے {claimed}GB ریم کہا؛ کیٹلاگ میں {name} کی ریم {listed} درج ہے۔",
    },
    "claim_ram_missing": {
        "en": " You mentioned {claimed}GB RAM, but the catalog does not list {name}'s RAM, so I can't confirm it.",
        "roman_ur": " Aap ne {claimed}GB RAM kaha, lekin catalog mein {name} ki RAM listed nahi, is liye main confirm nahi kar sakta.",
        "ur": " آپ نے {claimed}GB ریم کہا، لیکن کیٹلاگ میں {name} کی ریم درج نہیں، اس لیے میں تصدیق نہیں کر سکتا۔",
    },
    "camera_details_missing": {
        "en": "I found {name}, but its catalog records do not contain camera specifications. I cannot judge its camera quality from unrelated details such as color.",
        "roman_ur": "{name} mil gaya, lekin catalog mein is ki camera specifications nahi. Main color jaisi baaton se camera quality ka andaza nahi laga sakta.",
        "ur": "{name} مل گیا، لیکن کیٹلاگ میں اس کے کیمرے کی تفصیل نہیں۔ میں اندازے سے کیمرے کا معیار نہیں بتا سکتا۔",
    },
    "camera_details": {
        "en": "{name}: {evidence}. This is seller-listed specification data, not a camera-quality benchmark; sensor size, OIS and image-processing evidence is unavailable.",
        "roman_ur": "{name}: {evidence}. Ye seller ki listed specification hai, camera quality ka test nahi; sensor size, OIS aur image processing ki maloomat available nahi.",
        "ur": "{name}: {evidence}۔ یہ سیلر کی درج کردہ تفصیل ہے، کیمرے کے معیار کا ٹیسٹ نہیں۔",
    },
    "lowest_available": {
        "en": "The lowest available offer for {name} is {price}, last checked on {date}.",
        "roman_ur": "{name} ki sab se kam available price {price} hai, aakhri dafa {date} ko check hui.",
        "ur": "{name} کی سب سے کم دستیاب قیمت {price} ہے، آخری بار {date} کو چیک ہوئی۔",
    },
    "out_of_stock": {
        "en": "{name} is in the catalog but is out of stock on all tracked stores. Its last recorded price was {price} on {date}.",
        "roman_ur": "{name} catalog mein hai lekin abhi kisi bhi tracked store par stock mein nahi. Aakhri recorded price {price} thi ({date}).",
        "ur": "{name} کیٹلاگ میں ہے لیکن ابھی کسی بھی اسٹور پر اسٹاک میں نہیں۔ آخری ریکارڈ شدہ قیمت {price} تھی ({date})۔",
    },
    "no_offers": {
        "en": "{name} is in the catalog, but no marketplace offer is stored for it yet.",
        "roman_ur": "{name} catalog mein hai, lekin is ki koi marketplace offer abhi save nahi.",
        "ur": "{name} کیٹلاگ میں ہے، لیکن اس کی کوئی آفر ابھی محفوظ نہیں۔",
    },
    "stale_price": {
        "en": " This price was last checked {days} days ago and may have changed.",
        "roman_ur": " Ye price {days} din pehle check hui thi, ab badal chuki ho sakti hai.",
        "ur": " یہ قیمت {days} دن پہلے چیک ہوئی تھی، اب بدل چکی ہو سکتی ہے۔",
    },
    "claim_price_wrong": {
        "en": " You mentioned {claimed}; the catalog shows {actual}.",
        "roman_ur": " Aap ne {claimed} kaha; catalog mein {actual} hai.",
        "ur": " آپ نے {claimed} کہا؛ کیٹلاگ میں {actual} ہے۔",
    },
    "claim_price_right": {
        "en": " That matches the {claimed} you mentioned.",
        "roman_ur": " Ye aap ki batayi hui {claimed} se milti hai.",
        "ur": " یہ آپ کی بتائی ہوئی {claimed} سے ملتی ہے۔",
    },
    "history": {
        "en": "{name} has {points} stored price observations across {listings} listings. The observed low is {low}.",
        "roman_ur": "{name} ki {listings} listings par {points} price records save hain. Sab se kam dekhi gayi price {low} hai.",
        "ur": "{name} کی {listings} لسٹنگز پر قیمت کے {points} ریکارڈ محفوظ ہیں۔ سب سے کم دیکھی گئی قیمت {low} ہے۔",
    },
    "not_available": {"en": "not available", "roman_ur": "available nahi", "ur": "دستیاب نہیں"},
    "buy_or_wait": {
        "en": "{label} for {name}.{personal} Confidence is {confidence}; this uses {observations} stored observations over {days} day(s). {reason}",
        "roman_ur": "{name}: {label}.{personal} Confidence {confidence} hai; is mein {days} din ke {observations} price records use hue. {reason}",
        "ur": "{name}: {label}۔{personal} اعتماد {confidence} ہے؛ اس میں {days} دن کے {observations} ریکارڈ استعمال ہوئے۔ {reason}",
    },
    "personal_applied": {
        "en": " Your saved price target is applied.",
        "roman_ur": " Aap ki save ki hui target price shamil hai.",
        "ur": " آپ کی محفوظ کردہ ہدف قیمت شامل ہے۔",
    },
    "personal_hint": {
        "en": " Create a price alert to personalize this signal.",
        "roman_ur": " Price alert lagayen to ye mashwara aap ke liye personalize ho jayega.",
        "ur": " قیمت کا الرٹ لگائیں تو یہ مشورہ آپ کے لیے بہتر ہو جائے گا۔",
    },
    "label_buy_now": {"en": "Buy now", "roman_ur": "Abhi khareed lein", "ur": "ابھی خرید لیں"},
    "label_wait": {"en": "Wait", "roman_ur": "Intezar karein", "ur": "انتظار کریں"},
    "label_price_stable": {"en": "Price is stable", "roman_ur": "Price stable hai", "ur": "قیمت مستحکم ہے"},
    "label_insufficient_data": {"en": "Insufficient data", "roman_ur": "Data kaafi nahi", "ur": "ڈیٹا ناکافی ہے"},
    "alert_need_target": {
        "en": "Tell me the target price for {name}, for example 'alert me at PKR 110000'.",
        "roman_ur": "{name} ke liye target price batayein, misal: '110000 par alert lagao'.",
        "ur": "{name} کے لیے ہدف قیمت بتائیں، مثال: '110000 پر الرٹ لگاؤ'۔",
    },
    "alert_confirm": {
        "en": "Create a price alert for {name} at {price}? Reply 'yes' to confirm or 'no' to cancel.",
        "roman_ur": "{name} ke liye {price} par price alert laga doon? Confirm karne ke liye 'haan' aur cancel ke liye 'nahi' likhein.",
        "ur": "{name} کے لیے {price} پر قیمت کا الرٹ لگا دوں؟ تصدیق کے لیے 'ہاں' اور منسوخی کے لیے 'نہیں' لکھیں۔",
    },
    "alert_created": {
        "en": "Price alert created for {name} at {price}.",
        "roman_ur": "{name} ke liye {price} par price alert lag gaya.",
        "ur": "{name} کے لیے {price} پر قیمت کا الرٹ لگ گیا۔",
    },
    "alert_exists": {
        "en": "An active price alert already exists for {name}. You can update it from Price Alerts.",
        "roman_ur": "{name} ka price alert pehle se laga hua hai. Aap use Price Alerts page se badal sakte hain.",
        "ur": "{name} کا الرٹ پہلے سے لگا ہوا ہے۔ آپ اسے Price Alerts صفحے سے بدل سکتے ہیں۔",
    },
    "alert_cancelled": {
        "en": "Okay, I did not create the price alert.",
        "roman_ur": "Theek hai, maine price alert nahi lagaya.",
        "ur": "ٹھیک ہے، میں نے الرٹ نہیں لگایا۔",
    },
    "compare_one": {
        "en": "I found only one product. Please name a second product so I can compare verified catalog records.",
        "roman_ur": "Mujhe sirf ek product mila. Compare karne ke liye doosre product ka naam bhi likhein.",
        "ur": "مجھے صرف ایک پراڈکٹ ملی۔ موازنے کے لیے دوسری پراڈکٹ کا نام بھی لکھیں۔",
    },
    "compare_choose": {
        "en": "Please choose two products to compare: {choices}.",
        "roman_ur": "Compare karne ke liye do products chunein: {choices}.",
        "ur": "موازنے کے لیے دو پراڈکٹس چنیں: {choices}۔",
    },
    "compare_none_available": {
        "en": "Compared {total} products, but none has a currently available marketplace offer in VEXTRO. I can compare their stored specifications, but I cannot make a current price comparison yet.",
        "roman_ur": "{total} products compare kiye, lekin kisi ki bhi abhi available offer VEXTRO mein nahi. Specifications compare ho sakti hain, lekin abhi price ka muqabla nahi ho sakta.",
        "ur": "{total} پراڈکٹس کا موازنہ کیا، لیکن کسی کی بھی دستیاب آفر نہیں۔ اسپیکس کا موازنہ ہو سکتا ہے، قیمت کا نہیں۔",
    },
    "compare_one_available": {
        "en": "Compared {total} products. Only {name} has a currently available offer, at {price}. A price gap cannot be calculated until another compared product has an available offer.",
        "roman_ur": "{total} products compare kiye. Sirf {name} ki available offer hai, {price} par. Doosre product ki offer ke baghair price ka farq nahi nikal sakta.",
        "ur": "{total} پراڈکٹس کا موازنہ کیا۔ صرف {name} کی دستیاب آفر ہے، {price} پر۔ قیمت کا فرق نہیں نکالا جا سکتا۔",
    },
    "compare_full": {
        "en": "Compared {total} products. {name} currently has the lowest offer at {price}. The observed price gap is {gap}.",
        "roman_ur": "{total} products compare kiye. {name} ki offer sab se sasti hai, {price}. Price ka farq {gap} hai.",
        "ur": "{total} پراڈکٹس کا موازنہ کیا۔ {name} کی آفر سب سے سستی ہے، {price}۔ قیمت کا فرق {gap} ہے۔",
    },
    "compare_fields": {
        "en": " {field}: {values}.",
        "roman_ur": " {field}: {values}.",
        "ur": " {field}: {values}۔",
    },
    "not_listed": {"en": "not listed", "roman_ur": "listed nahi", "ur": "درج نہیں"},
    "camera_cannot_decide": {
        "en": "I cannot reliably decide which has the better camera because complete camera specifications are not stored for both products. Catalog evidence: {evidence}. I will not guess from brand or price.",
        "roman_ur": "Main pakke tor par nahi keh sakta kis ka camera behtar hai, kyunki dono products ki poori camera specifications save nahi. Catalog evidence: {evidence}. Main brand ya price se andaza nahi lagaunga.",
        "ur": "میں یقین سے نہیں کہہ سکتا کس کا کیمرا بہتر ہے، کیونکہ دونوں کی مکمل تفصیل محفوظ نہیں۔ کیٹلاگ: {evidence}۔",
    },
    "camera_leader": {
        "en": "{name} has the stronger catalog-listed megapixel specification",
        "roman_ur": "{name} ki catalog-listed megapixel specification zyada hai",
        "ur": "{name} کے کیٹلاگ میں درج میگا پکسل زیادہ ہیں",
    },
    "camera_tied": {
        "en": "The catalog-listed megapixel specifications are tied for {names}",
        "roman_ur": "{names} ki catalog-listed megapixel specifications barabar hain",
        "ur": "{names} کے میگا پکسل برابر ہیں",
    },
    "camera_verdict": {
        "en": "{verdict}. {evidence}. This does not prove actual photo quality: sensor size, OIS, lens quality and image processing benchmark data are not available, so I will not claim an overall camera-quality winner.",
        "roman_ur": "{verdict}. {evidence}. Is se asal photo quality sabit nahi hoti: sensor size, OIS, lens aur image processing ka data available nahi, is liye main overall camera winner nahi kahunga.",
        "ur": "{verdict}۔ {evidence}۔ اس سے اصل تصویر کا معیار ثابت نہیں ہوتا، اس لیے میں حتمی فیصلہ نہیں دوں گا۔",
    },
    "recommend_none": {
        "en": "I could not find an available catalog option{budget}. Try a different budget, category, or brand.",
        "roman_ur": "Mujhe{budget} koi available option catalog mein nahi mila. Budget, category ya brand badal kar dekhein.",
        "ur": "مجھے{budget} کوئی دستیاب آپشن نہیں ملا۔ بجٹ، کیٹیگری یا برانڈ بدل کر دیکھیں۔",
    },
    "budget_within": {"en": " within {price}", "roman_ur": " {price} ke andar", "ur": " {price} کے اندر"},
    "brand_not_in_catalog": {
        "en": "The VEXTRO catalog has no {brand} products{category} right now.",
        "roman_ur": "VEXTRO catalog mein abhi {brand} ke{category} products nahi hain.",
        "ur": "VEXTRO کیٹلاگ میں ابھی {brand} کی{category} پراڈکٹس نہیں ہیں۔",
    },
    "brand_none_available": {
        "en": "I found no available {brand} options{category}{budget}.",
        "roman_ur": "{brand} ke{category} koi available options{budget} nahi mile.",
        "ur": "{brand} کے{category} کوئی دستیاب آپشن{budget} نہیں ملے۔",
    },
    "brand_category": {"en": " in {category}", "roman_ur": " {category}", "ur": " {category}"},
    "recommend_camera_processor": {
        "en": "For your camera and processor requirements, the catalog options with evidence for both are: {names}. Camera ranking uses listed megapixels; processor names are shown as catalog evidence because normalized performance benchmarks are not stored.",
        "roman_ur": "Camera aur processor dono ki evidence wale catalog options: {names}. Camera ranking listed megapixels se hai; processor ke naam catalog evidence ke tor par diye hain, performance benchmarks save nahi.",
        "ur": "کیمرے اور پروسیسر دونوں کی تفصیل والے آپشنز: {names}۔",
    },
    "recommend_camera": {
        "en": "For camera priority, my strongest catalog-backed picks are: {names}. I ranked only products that have camera details in the catalog. Note: megapixels alone do not guarantee photo quality; sensor size, OIS and image processing data are not available in these listings.",
        "roman_ur": "Camera ke liye catalog ke behtareen options: {names}. Sirf wo products shamil kiye jin ki camera details catalog mein hain. Note: sirf megapixels se photo quality pakki nahi hoti; sensor size, OIS aur image processing ka data available nahi.",
        "ur": "کیمرے کے لیے بہترین آپشنز: {names}۔ صرف وہ پراڈکٹس شامل ہیں جن کے کیمرے کی تفصیل کیٹلاگ میں ہے۔",
    },
    "recommend_general": {
        "en": "My VEXTRO catalog-backed picks: {names}. Ranked by {reason}.{evidence}",
        "roman_ur": "Meri VEXTRO catalog-backed picks hain: {names}. Ranking mein {reason} use hua.{evidence}",
        "ur": "VEXTRO کیٹلاگ سے میرے انتخاب: {names}۔ ترتیب: {reason}۔{evidence}",
    },
    "reason_budget": {
        "en": "closest budget fit, then rating",
        "roman_ur": "budget ke qareeb price, phir rating",
        "ur": "بجٹ کے قریب قیمت، پھر ریٹنگ",
    },
    "reason_rating": {
        "en": "rating, then price",
        "roman_ur": "rating, phir price",
        "ur": "ریٹنگ، پھر قیمت",
    },
    "reviews": {
        "en": "{name} has {count} stored marketplace reviews with an average of {average}/5 ({stars}).{risk}",
        "roman_ur": "{name} ke {count} marketplace reviews VEXTRO mein hain, average rating {average}/5 hai ({stars}).{risk}",
        "ur": "{name} کے {count} مارکیٹ پلیس ریویوز محفوظ ہیں، اوسط ریٹنگ {average}/5 ہے ({stars})۔{risk}",
    },
    "reviews_none": {
        "en": "VEXTRO has no stored reviews for {name} yet.",
        "roman_ur": "VEXTRO mein abhi {name} ka koi review nahi hai.",
        "ur": "VEXTRO میں ابھی {name} کا کوئی ریویو محفوظ نہیں ہے۔",
    },
    "reviews_flagged": {
        "en": " VEXTRO's fake-review checks flagged {flagged} of {checked} checked reviews ({high} high risk), so read them with care.",
        "roman_ur": " VEXTRO ke fake-review checks ne {checked} mein se {flagged} reviews ko mashkook kaha ({high} high risk), is liye inhein dhyan se parhein.",
        "ur": " VEXTRO کی جعلی ریویو جانچ نے {checked} میں سے {flagged} ریویوز کو مشکوک کہا ({high} زیادہ خطرہ)، اس لیے انہیں دھیان سے پڑھیں۔",
    },
    "reviews_clean": {
        "en": " VEXTRO's fake-review checks found nothing suspicious in {checked} checked reviews.",
        "roman_ur": " VEXTRO ke fake-review checks ko {checked} reviews mein kuch mashkook nahi mila.",
        "ur": " VEXTRO کی جعلی ریویو جانچ کو {checked} ریویوز میں کچھ مشکوک نہیں ملا۔",
    },
    "reason_shared": {
        "en": "VEXTRO's recommendation engine (closest match to {terms}), the same one the Recommendations page uses",
        "roman_ur": "VEXTRO ka recommendation engine ({terms} se sab se qareeb), wohi jo Recommendations page par hai",
        "ur": "VEXTRO کا سفارشی انجن ({terms} سے سب سے قریب)، وہی جو Recommendations صفحے پر ہے",
    },
    "evidence_note": {
        "en": " I only kept products whose stored attributes match your requirements.",
        "roman_ur": " Sirf wo products rakhe jin ki stored details aap ki requirements se milti hain.",
        "ur": " صرف وہ پراڈکٹس رکھیں جن کی تفصیل آپ کی شرائط سے ملتی ہے۔",
    },
    "budget_hint": {
        "en": " Tell me your budget and I will narrow these down.",
        "roman_ur": " Apna budget batayein to main us ke hisaab se options dikhaun.",
        "ur": " اپنا بجٹ بتائیں تو میں اس کے مطابق آپشنز دکھاؤں۔",
    },
    "contradictory_budget": {
        "en": "You asked for something under {max} and also above {min}. Which budget should I use?",
        "roman_ur": "Aap ne {max} se kam aur {min} se upar dono kaha hai. Main kaunsa budget use karun?",
        "ur": "آپ نے {max} سے کم اور {min} سے اوپر دونوں کہا ہے۔ میں کون سا بجٹ استعمال کروں؟",
    },
    "contradictory_brand": {
        "en": "You asked for {brand} and also said you don't want {brand}. Should I include {brand} or leave it out?",
        "roman_ur": "Aap ne {brand} maanga bhi aur ye bhi kaha ke {brand} nahi chahiye. {brand} shamil karun ya nahi?",
        "ur": "آپ نے {brand} مانگا بھی اور یہ بھی کہا کہ {brand} نہیں چاہیے۔ شامل کروں یا نہیں؟",
    },
}


def render(key: str, language: Language | None, **values: object) -> str:
    """Render one reply template in the given language."""

    variants = TEMPLATES[key]
    text = variants.get(language or "en") or variants["en"]
    return text.format(**values)


def join_names(names: list[str], language: Language | None) -> str:
    separator = "؛ " if language == "ur" else "; "
    return separator.join(names)


def numbered_choices(names: list[str]) -> str:
    return ", ".join(f"{index + 1}) {name}" for index, name in enumerate(names))


__all__ = [
    "SUPPORTED_LANGUAGES",
    "TEMPLATES",
    "age_in_days",
    "detect_language",
    "format_date",
    "format_pkr",
    "is_affirmative",
    "is_negative",
    "join_names",
    "normalize_for_parsing",
    "numbered_choices",
    "render",
]
