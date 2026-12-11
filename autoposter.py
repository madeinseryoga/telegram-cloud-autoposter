import os
import sys
import re
import html
import json
import time
import random
import asyncio
import hashlib
from concurrent.futures import ThreadPoolExecutor
import urllib.request
import urllib.parse
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps
from telethon import TelegramClient
from telethon.sessions import StringSession

# Ensure UTF-8 output
sys.stdout.reconfigure(encoding='utf-8')

DATA_DIR = os.path.dirname(os.path.abspath(__file__))

def load_local_env():
    """Loads environment variables from local .env file if present (gitignored)."""
    env_path = os.path.join(DATA_DIR, '.env')
    if os.path.exists(env_path):
        try:
            with open(env_path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith('#') or '=' not in line:
                        continue
                    k, v = line.split('=', 1)
                    k, v = k.strip(), v.strip().strip('"').strip("'")
                    if k and k not in os.environ:
                        os.environ[k] = v
        except Exception:
            pass

load_local_env()

# Credentials strictly from Environment Variables (GitHub Secrets or local .env)
API_ID = int(os.environ.get('TG_API_ID', 2040))
API_HASH = os.environ.get('TG_API_HASH', 'b18441a1ff607e10a989891a5462e627')
SESSION_STRING = os.environ.get('TG_SESSION', '')

if not SESSION_STRING:
    local_txt = os.path.join(DATA_DIR, 'telegram_session_string.txt')
    if os.path.exists(local_txt):
        with open(local_txt, 'r', encoding='utf-8') as f:
            SESSION_STRING = f.read().strip()

GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY', '')

# Resilient Gemini Model Fallback Chain (fast structured JSON first, full Flash & Lite fallbacks)
GEMINI_MODELS = [
    'gemini-3.5-flash-lite',
    'gemini-flash-lite-latest',
    'gemini-3-flash-preview',
    'gemini-3.5-flash',
]

# VK API Credentials
VK_SERVICE_TOKEN = os.environ.get('VK_SERVICE_TOKEN', '')
VK_USER_TOKEN = os.environ.get('VK_USER_TOKEN', '')

# Target Channels (Telegram)
CHANNEL_CHINESE_ID = -1004404234168     # 'Китаисты | Вакансии, ВЭД и Переводы' (@chinavacancy)
CHANNEL_LUGANSK_ID = -1003963318775     # 'Работа Луганск | Вакансии ЛНР' (@luganskvakansii)
CHANNEL_REALESTATE_ID = -1003999715128  # 'Недвижимость Луганск | Аренда и Продажа' (@kvartirylugansk)

# Target VKontakte Communities for Simultaneous Native Cross-Posting
VK_GROUPS = {
    'chinese': {
        'id': 243525608,
        'url': 'https://vk.com/chinavacancy',
        'token': os.environ.get('VK_GROUP_TOKEN_CHINESE', ''),
        'cta': (
            '🔗 Полезные ссылочки:\n\n'
            '[https://vk.ru/madeinseryoga|Основной канал] | '
            '[https://vk.ru/made1nseryoga|Подать объявление] | '
            '[https://vk.ru/made1nseryoga|Админ]'
        )
    },
    'lugansk': {
        'id': 243527179,
        'url': 'https://vk.com/luganskvakansii',
        'token': os.environ.get('VK_GROUP_TOKEN_LUGANSK', ''),
        'cta': (
            '🔗 Полезные ссылочки:\n\n'
            '[https://vk.ru/luganskvakansii|Работа Луганск] | '
            '[https://vk.ru/rentolugansk|Аренда жилья] | '
            '[https://vk.ru/made1nseryoga|Подать объявление] | '
            '[https://vk.ru/made1nseryoga|Админ]'
        )
    },
    'realestate': {
        'id': 243527419,
        'url': 'https://vk.com/rentolugansk',
        'token': os.environ.get('VK_GROUP_TOKEN_REALESTATE', ''),
        'cta': (
            '🔗 Полезные ссылочки:\n\n'
            '[https://vk.ru/rentolugansk|Аренда жилья] | '
            '[https://vk.ru/luganskvakansii|Работа Луганск] | '
            '[https://vk.ru/made1nseryoga|Подать объявление] | '
            '[https://vk.ru/made1nseryoga|Админ]'
        )
    }
}

# ==================== EXPANDED DONOR POOLS (TELEGRAM + VK + HEADHUNTER) ====================

TG_CHINESE_DONORS = [
    # Профильные каналы: китайский язык, HSK, переводы, ВЭД и логистика
    'hsk_jobs',
    'job_chinese',
    'job_for_translators',
    'perevodchik_vakansiii',
    'vacancies_for_sinologists',
    'workinchin_a',
    'translationsTranslators',
    'wouldbeinterpreter',
    'chinesetranslators21',
    'chinaprofessionals',
    'chinalogist_ru',
    'logistved',
    'ekdme',
    'hao_han',
    'vostok_hse',
    'laowaigirldao',
    'chineZakupki',
    'zhongguotong',
    # Крупные каналы: образование, репетиторы, маркетплейсы/байеры, удаленка (с фильтром по Китаю)
    'edujobs',
    'vakansii_uchitelei',
    'ustazjobs',
    'normrabota',
    'careerspace',
    'MPmanagers',
    'mpcase',
    'postavchikimp',
    'wb_ozon_vakansii',
    'digital_jobster',
    'theyseeku',
    'job_copywriter',
]

TG_LUGANSK_DONORS = [
    'rabotalnrru',
    'rabota_lg',
    'rabota_v_lnr',
    'vakansii_luganske_lnr',
    'rabota_lugansk_lnr',
    'vakansii_lnr',
    'rabota_lnrr',
    'rabota_lnrz',
    'rabota_lnrx',
    'podrabotka_luganskeq',
    'rabota_luganskw',
    'rabota_luganskq',
    'ob_rabota_lugansk',
    'LnrRabota',
    'vakansiy_lugansx',
    'RabotaV_LNR',
    'Rabota_Lugansk',
]

TG_REALESTATE_DONORS = [
    'nedvizimostlnr',
    'arenda_lugansk2022',
    'dom181_lg',
    'ArendaLugansk1',
    'Nedvigimost8',
    'sytkilugansk',
    'Arenda_Luganska',
    'kvartirka81',
    'lg_realty',
    'kvartiry_v_luganskeAN',
    'nedvijLNR',
    'nedvizhimost_LNR_ru',
    'titul_lugansk',
    'arenda_prodaja_lnr',
    'nedvizhimost_lnr',
    'Lugansk_poisk_kvartir',
    'nedvizhimost_prodaja_lnr',
    'nedvizhimost_lnr1',
    'dom_lnr181',
    'arenda_lugansk1',
]

VK_CHINESE_DONORS = [
    # Переводчики, китаисты, ВЭД, логистика и преподавание
    'vakvak',
    'itranslator',
    'moscowinterpreters',
    'bigchina',
    'ustniki',
    'club95934469',
    'club78935983',
    'eximnavigator',
    'kredoservices',
    'excont_ru',
    'scaletrans',
    'paradigma_prava',
    'jobzakupki',
    'lingua_oil',
    'noproblemschina',
    'in_chinabro',
    'vchina_job',
    'dao_langschool',
    'shanghai_chinese',
    'vse_dlya_laoshi',
    'russinology',
    'orientinstitute',
    'mykitaisky',
    'dorimeru',
    'job_copywriter',
    'poiskperevodchika',
    'rueventjob',
    'freelance_job_exchange',
    'club135350514',
    'club73478565',
    'sinoclub',
    'hlebasu',
]

# Global VK newsfeed.search queries (discovers fresh Chinese vacancies across ALL open VK groups)
VK_CHINESE_SEARCH_QUERIES = [
    '"переводчик китайского"',
    '"преподаватель китайского"',
    '"менеджер ВЭД" Китай',
    '"знанием китайского языка" вакансия',
    '"китайский язык" вакансия удаленно',
    '"учитель китайского" требуется',
    '"байер" Китай работа',
    '"репетитор китайского" требуется',
]

# Rate-limit HH.ru fallback for chinese channel so TG/VK/Portals always dominate
HH_FALLBACK_COOLDOWN_SECONDS = 3 * 3600

VK_LUGANSK_DONORS = [
    'lugansk_rabota',
    'rabota_lugansk',
    'vakansii_lugansk_lnr',
    'vakansii_lnr',
    'rabota_lnr_lugansk',
    'vakansii_lugansk',
    'work_lugansk',
    'lugansk_work',
]

VK_REALESTATE_DONORS = [
    'lugansk_nedvizhimost',
    'arenda_lugansk_lnr',
    'nedvizhimost_lugansk_lnr',
    'arenda_lug',
    'nedvizhimost_v_luganske',
    'arenda.lugansk',
    'nedvizhimost_lugansk',
    'nedvizhimost_lnr',
    'arenda_kvartir_lugansk',
]

# Official HeadHunter Open RSS 2.0 Feeds (+ full JSON-LD JobPosting enrichment)
HH_RSS_FEEDS = {
    'chinese': [
        {'text': 'китайский язык', 'order_by': 'publication_time'},
        {'text': 'менеджер ВЭД Китай', 'order_by': 'publication_time'},
        {'text': 'переводчик китайского', 'order_by': 'publication_time'},
        {'text': 'преподаватель китайского', 'order_by': 'publication_time'},
        {'text': 'китайский язык', 'schedule': 'remote', 'order_by': 'publication_time'},
    ],
    'lugansk': [
        {'area': '123', 'order_by': 'publication_time'},   # г. Луганск
        {'area': '2173', 'order_by': 'publication_time'},  # вся ЛНР
    ]
}

# ==================== STRICT SAFETY, ANTI-SPAM & QUALITY FILTERS ====================

# Strict Military & War regex patterns (word-boundary safe: never blocks "свободный", "производство", or ВЭД "контракты с фабриками"!)
MILITARY_REGEX_PATTERNS = [
    r'\bсво\b',
    r'\bбпла\b',
    r'\bвс\s*рф\b',
    r'\bарми[яиюей]\b',
    r'минобороны',
    r'военкомат',
    r'пункт\s+отбора',
    r'служба\s+по\s+контракту',
    r'контракт\s+с\s+мо\b',
    r'контрактн\w+\s+служб',
    r'подписани\w+\s+контракта',
    r'контрактник',
    r'выплат\w+\s+при\s+подписании',
    r'единоразов\w+\s+выплат',
    r'военн(?:ая|ой|ых|ую|ый|ослужащ)',
    r'воинск(?:ой|ая|их|ую|ий)',
    r'боевых\s+(?:действи|задач|выплат)',
    r'добровольц',
    r'штурмов(?:ик|ой|ые|ая|ую)',
    r'двойной\s+оклад',
    r'зона\s+сво',
    r'участник\w*\s+сво',
    r'тыловых\s+подразделен',
]

# Courses, Infobiz, Crypto, Casino & Ads patterns (word-boundary safe: never blocks "поставки", "выставки", or "менеджер по рекламе"!)
SPAM_REGEX_PATTERNS = [
    r'бесплатн\w+\s+вебинар',
    r'регистрируйтесь\s+на\s+курс',
    r'скидк\w+\s+на\s+(?:курс|обучение)',
    r'вступить\s+в\s+закрытый\s+клуб',
    r'онлайн-?казино|\bказино\b',
    r'ставки\s+на\s+спорт|букмекер',
    r'криптовалют|криптобирж|\bкрипт[ауеы]\b',
    r'erid\s*:',
    r'#реклама\b|маркировка\s+рекламы|рекламн\w+\s+пост',
    r'флагманского\s+курса',
    r'старт\s+(?:\d+-?го\s+)?потока|нового\s+потока',
    r'удостоверение\s+о\s+повышении',
    r'купить\s+курс|стоимость\s+курса|тарифы\s+курса',
    r'онлайн-?курс|марафон\s+по\b|интенсив\s+по\b',
    r'наставничеств',
    r'вебинар',
    r'промокод',
    r'сетевой\s+маркетинг',
    r'арбитраж\s+трафика',
    r'онлайн-?обучение\s+с\s+практикой',
    r'записывайтесь\s+на\s+курс',
    r'хостес|консумаци|go-?go|гоу-?гоу|стриптиз|эскорт|\bktv\b',
    r'танцовщиц|шоу-?балет|работа\s+в\s+клубах|для\s+девушек\s+в\s+коре',
    r'мьянм|камбодж|myanmar|слоты\s+и\s+live',
]

# Job-seeker resumes & apartment-seeker requests (not vacancies / listings)
RESUME_STOP_WORDS = [
    'ищу работу', 'в поиске работы', 'ищу подработку', 'рассмотрю вакансии',
    'сниму квартиру', 'сниму 1к', 'сниму 2к', 'сниму 3к', 'сниму дом',
    'сниму жилье', 'сниму жильё', 'сниму комнату', 'ищу квартиру', 'семья снимет',
    'пара снимет', 'девушка снимет', 'парень снимет', 'снимем квартиру'
]

# Freshness limit: 48 hours maximum
MAX_POST_AGE_HOURS = 48
MAX_HISTORY_KEYS = 2000
MAX_SIGNATURES = 350

HISTORY_FILE = os.path.join(DATA_DIR, 'posted_history.json')
TEMP_MEDIA_DIR = os.path.join(DATA_DIR, 'temp_media')

os.makedirs(TEMP_MEDIA_DIR, exist_ok=True)


def load_history() -> dict:
    default_hist = {
        'chinese': [], 'lugansk': [], 'realestate': [],
        'signatures': {'chinese': [], 'lugansk': [], 'realestate': []},
        'meta': {}
    }
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                for ch in ('chinese', 'lugansk', 'realestate'):
                    data.setdefault(ch, [])
                data.setdefault('signatures', {'chinese': [], 'lugansk': [], 'realestate': []})
                for ch in ('chinese', 'lugansk', 'realestate'):
                    data['signatures'].setdefault(ch, [])
                data.setdefault('meta', {})
                return data
        except Exception:
            return default_hist
    return default_hist


def save_history(history: dict):
    # Trim history lists to prevent unbounded growth in git commits
    for ch in ('chinese', 'lugansk', 'realestate'):
        if len(history.get(ch, [])) > MAX_HISTORY_KEYS:
            history[ch] = history[ch][-MAX_HISTORY_KEYS:]
        sigs = history.get('signatures', {}).get(ch, [])
        if len(sigs) > MAX_SIGNATURES:
            history['signatures'][ch] = sigs[-MAX_SIGNATURES:]
    with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
        json.dump(history, f, ensure_ascii=False, separators=(',', ':'))


def is_forbidden_or_spam(text: str, channel_type: str = 'lugansk') -> tuple:
    """Fast word-boundary-safe pre/post-filter for military recruitment, paid courses, spam, and resumes."""
    text_lower = text.lower()
    for pat in MILITARY_REGEX_PATTERNS:
        if re.search(pat, text_lower):
            return True, f"military pattern: {pat}"
    for pat in SPAM_REGEX_PATTERNS:
        if re.search(pat, text_lower):
            return True, f"spam/course pattern: {pat}"
    # Reject seeker resumes / seeking-to-rent posts
    first_chunk = text_lower[:220]
    for rw in RESUME_STOP_WORDS:
        if rw in first_chunk:
            return True, f"seeker/resume stopword: {rw}"
    if channel_type == 'chinese':
        # Catch course promos disguised in body
        if re.search(r'(?:курс|поток|тариф)\s+(?:по\s+)?(?:вэд|импорт|кита)', text_lower) and not any(
            w in text_lower for w in ['обязанности', 'требования', 'оклад', 'график работы', 'зарплата', 'резюме']
        ):
            return True, "disguised course ad"
    return False, ""


CHINESE_RELEVANCE_KEYWORDS = (
    'китай', 'китаист', 'кнр', 'поднебесн', 'hsk', 'chinese', 'mandarin', 'cantonese',
    'sinolog', 'гуанчжоу', 'шанхай', 'пекин', 'шэньчжэнь', 'ханчжоу', 'сучжоу',
    'маньчжур', '1688', 'taobao', 'таобао', 'alibaba', 'алибаба', 'вичат', 'wechat',
)
CJK_JOB_MARKERS = ('招聘', '急聘', '诚聘', '翻译', '汉语', '中文', '俄语', '老师', '工资', '薪资', '莫斯科', '俄罗斯')


JOB_INTENT_STEMS = (
    'ваканси', 'требует', 'требуют', 'ищем', 'ищет', 'приглашае', 'подработ',
    'зарплат', 'оклад', 'зп ', 'з/п', 'график', 'обязанност', 'требован',
    'резюме', 'отклик', 'оплата', 'ставка', 'соискател', 'трудоустрой',
    'найм', 'нужен', 'нужна', 'нужны', 'необходим', 'заказ', 'проект', 'бюджет',
    'hiring', 'vacancy', 'wanted', 'job', 'position', 'teacher', 'interpreter', 'translator',
)


def has_job_intent(text: str) -> bool:
    """Filters out news/articles/memes in broad channels before spending Gemini quota."""
    low = text.lower()
    if any(s in low for s in JOB_INTENT_STEMS):
        return True
    return len(re.findall(r'[\u4e00-\u9fff]', text)) >= 4 and any(m in text for m in CJK_JOB_MARKERS)


def is_chinese_relevant(text: str) -> bool:
    """Matches Russian/English China-related vacancies as well as Chinese-language job ads."""
    low = text.lower()
    if any(k in low for k in CHINESE_RELEVANCE_KEYWORDS):
        return True
    cjk_count = len(re.findall(r'[\u4e00-\u9fff]', text))
    return cjk_count >= 4 and any(m in text for m in CJK_JOB_MARKERS)


def has_real_contact(text: str) -> bool:
    """Verifies the post contains at least one actionable contact (phone, @handle, email, WeChat, or link)."""
    # Strip our own footers first
    cleaned = re.sub(r'(?:@|https?://(?:t\.me|vk\.com|vk\.ru)/)(?:touka340|uns0nder|made1nseryoga|madeinseryoga|chinavacancy|luganskvakansii|kvartirylugansk|rentolugansk)\b', '', text, flags=re.IGNORECASE)
    if re.search(r'(?:\+?7|8|380|\+86|\+\d{1,3})[\s\-()]*\d{2,4}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}', cleaned):
        return True
    if re.search(r'\b\d{3}[- ]?\d{2}[- ]?\d{2}\b', cleaned):
        return True
    if re.search(r'@[a-zA-Z0-9_]{4,32}', cleaned):
        return True
    if re.search(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+', cleaned):
        return True
    if re.search(r'(?:wechat|weixin|вичат|微信|微信号)\s*[:：]?\s*[a-zA-Z0-9_.\-]{4,}', cleaned, flags=re.IGNORECASE):
        return True
    if re.search(r'(?:https?://|vk\.com/|vk\.ru/|wa\.me/|t\.me/|hh\.ru/|rabota\.ru/|careerist\.ru/|trudvsem\.ru/|kwork\.ru/|career\.habr\.com/|linkedin\.com/|indeed\.com/|wechat|weixin|微信)', cleaned, flags=re.IGNORECASE):
        return True
    return False


def normalize_post_text(text: str) -> str:
    """Enforces formatting rules: removes brackets, scrubs private handle, normalizes spacing."""
    # Hard privacy guardrail: NEVER expose private handle
    text = re.sub(r'@?uns0nder\b', '@touka340', text, flags=re.IGNORECASE)
    # Remove forbidden brackets
    for b in ('【', '】', '[', ']', '(', ')'):
        text = text.replace(b, '')
    # Clean leftover double spaces inside lines
    lines = [re.sub(r'[ \t]{2,}', ' ', ln).rstrip() for ln in text.splitlines()]
    text = '\n'.join(lines)
    # Enforce double newline after section header colons (e.g. **Локация:**)
    text = re.sub(r'(\*\*[^*\n]+:\*\*)\n(?!\n)', r'\1\n\n', text)
    # Collapse 3+ consecutive newlines into clean double newline
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def smart_truncate_caption(text: str, max_len: int = 1000) -> str:
    """Truncates long posts cleanly without EVER cutting off Contacts, Hashtags, or CTA Footer."""
    if len(text) <= max_len:
        return text

    # Split into paragraphs
    blocks = text.split('\n\n')
    if len(blocks) <= 3:
        return text[:max_len - 3].rsplit(' ', 1)[0] + '...'

    # Identify protected bottom blocks (contacts, hashtags, CTA)
    protected_tail = []
    body_blocks = list(blocks)
    while body_blocks and (
        body_blocks[-1].startswith('📢')
        or body_blocks[-1].startswith('#')
        or 'Контакты' in body_blocks[-1]
        or (len(protected_tail) > 0 and len(protected_tail) < 4 and ('📞' in body_blocks[-1] or '📩' in body_blocks[-1] or re.search(r'(\+7|@\w+)', body_blocks[-1])))
    ):
        protected_tail.insert(0, body_blocks.pop())

    # If contacts header got separated from its value, keep both
    if body_blocks and ('Контакты' in body_blocks[-1] or '📞' in body_blocks[-1]):
        protected_tail.insert(0, body_blocks.pop())

    # Trim bullet lines from the longest middle blocks until under max_len
    def assemble():
        return '\n\n'.join(body_blocks + protected_tail)

    guard = 0
    while len(assemble()) > max_len and guard < 25:
        guard += 1
        # Find a body block (not the header at index 0) with bullet lines to shorten
        trimmed = False
        for idx in range(len(body_blocks) - 1, 0, -1):
            b_lines = body_blocks[idx].splitlines()
            if len(b_lines) > 2:
                b_lines.pop()
                body_blocks[idx] = '\n'.join(b_lines)
                trimmed = True
                break
        if not trimmed:
            # Drop the last non-header body block if still too long
            if len(body_blocks) > 2:
                body_blocks.pop()
            else:
                break

    result = assemble()
    if len(result) > max_len:
        # Emergency fallback preserving tail
        tail_str = '\n\n'.join(protected_tail)
        avail = max_len - len(tail_str) - 6
        if avail > 100:
            head_str = '\n\n'.join(body_blocks)[:avail].rsplit('\n', 1)[0].strip()
            return f"{head_str}\n\n{tail_str}"
        return result[:max_len].rsplit('\n', 1)[0].strip()
    return result


def to_telegram_html(md_text: str, channel_type: str = '') -> str:
    """Safely converts **bold** markdown to Telegram HTML and appends cross-link footer (TG-only)."""
    # Strip any legacy single-line CTA footer generated by AI so we don't duplicate
    clean_lines = []
    for line in md_text.splitlines():
        l_low = line.lower().strip()
        if any(k in l_low for k in (
            '@touka340', 'подать вакансию в канал', 'разместить вакансию в канале',
            'разместить объявление:', 'полезные ссылочки', 'мы вконтакте'
        )):
            continue
        clean_lines.append(line)
    cleaned_md = '\n'.join(clean_lines).strip()

    escaped = html.escape(cleaned_md, quote=False)
    # Convert **text** -> <b>text</b>
    html_text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', escaped)

    if channel_type == 'chinese':
        links_row = (
            '<a href="https://t.me/madeinseryoga">Основной канал</a> | '
            '<a href="https://t.me/touka340">Подать объявление</a> | '
            '<a href="https://t.me/touka340">Админ</a>'
        )
    elif channel_type == 'realestate':
        links_row = (
            '<a href="https://t.me/kvartirylugansk">Аренда жилья</a> | '
            '<a href="https://t.me/luganskvakansii">Работа Луганск</a> | '
            '<a href="https://t.me/touka340">Подать объявление</a> | '
            '<a href="https://t.me/touka340">Админ</a>'
        )
    else:  # lugansk
        links_row = (
            '<a href="https://t.me/luganskvakansii">Работа Луганск</a> | '
            '<a href="https://t.me/kvartirylugansk">Аренда жилья</a> | '
            '<a href="https://t.me/touka340">Подать объявление</a> | '
            '<a href="https://t.me/touka340">Админ</a>'
        )

    vk_url = VK_GROUPS.get(channel_type, {}).get('url', 'https://vk.com/luganskvakansii')
    footer_html = (
        f'\n\n🔗 <b>Полезные ссылочки:</b>\n\n'
        f'{links_row}\n\n'
        f'🔵 <a href="{vk_url}">Мы ВКонтакте — без VPN</a>'
    )
    return html_text + footer_html


# ==================== ADVANCED DEDUPLICATION ENGINE ====================

def _sig_hash(prefix: str, value: str, length: int = 16) -> str:
    return hashlib.sha256(f"{prefix}:{value}".encode('utf-8')).hexdigest()[:length]


def extract_signatures(text: str) -> dict:
    """Extracts SHA-256 hashed phones, handles, significant words, and text core for privacy-safe dedup."""
    phones = re.findall(r'(?:\+?7|8|380)[\s\-()]*\d{2,3}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}', text)
    norm_phones = set(re.sub(r'\D', '', p)[-10:] for p in phones if len(re.sub(r'\D', '', p)) >= 10)

    ignored_handles = {
        'touka340', 'uns0nder', 'made1nseryoga', 'madeinseryoga', 'rentolugansk', 'chinavacancy',
        'luganskvakansii', 'kvartirylugansk', 'rabotalnrru', 'rabota_lg'
    }
    tgs = set(u.lower() for u in re.findall(r'@([a-zA-Z0-9_]{5,32})', text) if u.lower() not in ignored_handles)

    stop_words = {
        'требуется', 'работа', 'вакансия', 'график', 'опыт', 'луганск',
        'звонить', 'писать', 'оплата', 'связи', 'рублей', 'формат',
        'обязанности', 'требования', 'условия', 'контакты', 'локация'
    }
    words = set(w for w in re.findall(r'[a-zа-яё0-9]{4,}', text.lower()) if w not in stop_words)
    clean_core = re.sub(r'[^a-zа-яё0-9]', '', text.lower())[:100]

    return {
        'phones': [_sig_hash('p', p, 16) for p in norm_phones],
        'tgs': [_sig_hash('t', u, 16) for u in tgs],
        'words': [_sig_hash('w', w, 10) for w in words],
        'core': _sig_hash('c', clean_core, 16) if len(clean_core) > 30 else ''
    }


def is_duplicate_post(text: str, history_signatures: list) -> tuple:
    """Multi-layer cross-channel deduplication (hash-based, zero PII exposure)."""
    new_sig = extract_signatures(text)
    new_words = set(new_sig['words'])

    for entry in history_signatures:
        if isinstance(entry, dict):
            if new_sig['phones'] and entry.get('phones'):
                for p in new_sig['phones']:
                    if p in entry['phones']:
                        return True, f"Duplicate by phone ({p[:8]})"

            if new_sig['tgs'] and entry.get('tgs'):
                for tg in new_sig['tgs']:
                    if tg in entry['tgs']:
                        return True, f"Duplicate by handle ({tg[:8]})"

            if new_sig['core'] and entry.get('core') and new_sig['core'] == entry['core']:
                return True, "Duplicate by exact text core"

            entry_words = set(entry.get('words', []))
            if len(new_words) >= 6 and len(entry_words) >= 6:
                intersection = len(new_words.intersection(entry_words))
                union = len(new_words.union(entry_words))
                sim = intersection / union if union > 0 else 0
                if sim >= 0.55:
                    return True, f"Duplicate by text similarity ({sim:.2f})"

    return False, "Not duplicate"


# ==================== VKONTAKTE API PARSER ====================

def fetch_vk_posts(domain: str, count: int = 12) -> list:
    """Fetches recent non-ad posts & photo attachments from a VK public group wall (incl. reposts)."""
    if not VK_SERVICE_TOKEN:
        return []
    url = f'https://api.vk.com/method/wall.get?domain={domain}&count={count}&v=5.131&access_token={VK_SERVICE_TOKEN}'
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
    posts = []
    try:
        with urllib.request.urlopen(req, timeout=7) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            items = data.get('response', {}).get('items', [])
            for it in items:
                # Skip VK native ad posts and pinned notices
                if it.get('marked_as_ads', 0) == 1 or it.get('is_pinned', 0) == 1:
                    continue

                text = it.get('text', '').strip()
                raw_attachments = list(it.get('attachments', []))

                # Support reposts (copy_history) where real text/photos live in origin
                if not text and it.get('copy_history'):
                    origin = it['copy_history'][0]
                    text = origin.get('text', '').strip()
                    if not raw_attachments:
                        raw_attachments = list(origin.get('attachments', []))

                photos = []
                photo_attachments = []
                for a in raw_attachments:
                    if a.get('type') == 'photo':
                        p = a.get('photo', {})
                        if p.get('owner_id') and p.get('id'):
                            photo_attachments.append(f"photo{p['owner_id']}_{p['id']}")
                        sizes = p.get('sizes', [])
                        if sizes:
                            best = max(sizes, key=lambda s: s.get('width', 0))
                            if best.get('url'):
                                photos.append(best.get('url'))

                posts.append({
                    'id': it['id'],
                    'date': it.get('date', 0),
                    'text': text,
                    'photos': photos,
                    'photo_attachments': photo_attachments,
                    'donor': domain
                })
    except Exception as e:
        print(f"[VK Error] fetching @{domain}: {e}")
    return posts


# ==================== AGENCY-GRADE VISUAL CARD GENERATOR V2.0 ====================

CARD_THEMES = {
    'chinese': {
        'bg_top': (7, 13, 26),
        'bg_bottom': (16, 28, 52),
        'glow_tr': (217, 119, 6, 65),     # Warm Imperial Gold ambient glow
        'glow_bl': (37, 99, 235, 45),     # Deep Sapphire ambient glow
        'card_fill': (14, 21, 38, 245),
        'card_outline': (45, 58, 86, 255),
        'accent': '#f59e0b',              # Imperial Gold
        'badge_bg': '#b45309',
        'badge_border': '#f59e0b',
        'handle_color': '#fbbf24',
        'dot_color': '#f59e0b',
        'cta_bg': '#d97706',
        'cta_text': '#ffffff',
    },
    'lugansk': {
        'bg_top': (8, 14, 28),
        'bg_bottom': (15, 29, 58),
        'glow_tr': (37, 99, 235, 70),     # Electric Royal Blue ambient glow
        'glow_bl': (14, 165, 233, 45),    # Sky Cyan ambient glow
        'card_fill': (15, 23, 42, 245),
        'card_outline': (39, 55, 86, 255),
        'accent': '#38bdf8',              # Crisp Cyan Accent
        'badge_bg': '#1d4ed8',
        'badge_border': '#3b82f6',
        'handle_color': '#38bdf8',
        'dot_color': '#38bdf8',
        'cta_bg': '#2563eb',
        'cta_text': '#ffffff',
    }
}


def draw_centered_text(draw, rect, text, font, fill):
    x1, y1, x2, y2 = rect
    rect_w = x2 - x1
    rect_h = y2 - y1
    bbox = draw.textbbox((0, 0), text, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    text_x = x1 + (rect_w - text_w) / 2 - bbox[0]
    text_y = y1 + (rect_h - text_h) / 2 - bbox[1]
    draw.text((text_x, text_y), text, font=font, fill=fill)


def get_best_font(size: int, bold: bool = False):
    """Cross-platform font loader (Windows & Linux Ubuntu)."""
    if sys.platform == 'win32':
        font_dir = r"C:\Windows\Fonts"
        candidates = [
            os.path.join(font_dir, "segoeuib.ttf" if bold else "segoeui.ttf"),
            os.path.join(font_dir, "arialbd.ttf" if bold else "arial.ttf"),
        ]
    else:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf" if bold else "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        ]
    for c in candidates:
        if os.path.exists(c):
            try:
                return ImageFont.truetype(c, size)
            except Exception:
                pass
    return ImageFont.load_default()


def generate_vacancy_card(
    title: str,
    salary: str,
    location: str,
    chips: list,
    channel_badge: str,
    channel_type: str,
    channel_name: str,
    channel_handle: str,
    output_path: str
):
    """Renders a luxury, agency-grade 1200x675 vacancy card with smooth Gaussian glow & crisp layout."""
    width, height = 1200, 675
    theme = CARD_THEMES.get(channel_type, CARD_THEMES['lugansk'])

    # 1. Smooth vertical background gradient
    base = Image.new("RGBA", (width, height), theme['bg_top'] + (255,))
    base_draw = ImageDraw.Draw(base)
    r1, g1, b1 = theme['bg_top']
    r2, g2, b2 = theme['bg_bottom']
    for y in range(height):
        ratio = y / height
        r = int(r1 + (r2 - r1) * ratio)
        g = int(g1 + (g2 - g1) * ratio)
        b = int(b1 + (b2 - b1) * ratio)
        base_draw.line([(0, y), (width, y)], fill=(r, g, b, 255))

    # 2. Soft Gaussian-blurred ambient lighting (NO hard flat circles!)
    glow_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow_layer)
    glow_draw.ellipse([width - 420, -160, width + 180, 360], fill=theme['glow_tr'])
    glow_draw.ellipse([-160, height - 340, 380, height + 160], fill=theme['glow_bl'])
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(95))
    img = Image.alpha_composite(base, glow_layer)

    # 3. Elevated inner card with soft drop shadow
    card_x1, card_y1, card_x2, card_y2 = 54, 44, width - 54, height - 44
    shadow_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow_layer)
    shadow_draw.rounded_rectangle(
        [card_x1, card_y1 + 10, card_x2, card_y2 + 12],
        radius=24, fill=(0, 0, 0, 120)
    )
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(18))
    img = Image.alpha_composite(img, shadow_layer)

    card_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    card_draw = ImageDraw.Draw(card_layer)
    card_draw.rounded_rectangle(
        [card_x1, card_y1, card_x2, card_y2],
        radius=22, fill=theme['card_fill'], outline=theme['card_outline'], width=2
    )
    # Sleek top accent pill flush inside top border
    card_draw.rounded_rectangle(
        [card_x1 + 46, card_y1 + 2, card_x1 + 270, card_y1 + 7],
        radius=3, fill=theme['accent']
    )
    img = Image.alpha_composite(img, card_layer)
    draw = ImageDraw.Draw(img)

    # Fonts
    font_badge = get_best_font(19, bold=True)
    font_salary = get_best_font(36, bold=True)
    font_chip = get_best_font(22, bold=True)
    font_footer = get_best_font(22, bold=False)
    font_handle = get_best_font(24, bold=True)
    font_cta = get_best_font(19, bold=True)

    # Dynamic title sizing
    clean_title = re.sub(r'^[^\wА-Яа-яЁё]+', '', title).strip()
    if len(clean_title) > 56:
        font_title = get_best_font(38, bold=True)
        title_line_h = 52
    elif len(clean_title) > 34:
        font_title = get_best_font(46, bold=True)
        title_line_h = 60
    else:
        font_title = get_best_font(54, bold=True)
        title_line_h = 68

    # Top Row: Channel Badge + Handle
    pad_x = card_x1 + 46
    badge_y = card_y1 + 42
    b_bbox = draw.textbbox((0, 0), channel_badge, font=font_badge)
    badge_w = (b_bbox[2] - b_bbox[0]) + 38
    badge_h = 42
    draw.rounded_rectangle(
        [pad_x, badge_y, pad_x + badge_w, badge_y + badge_h],
        radius=10, fill=theme['badge_bg'], outline=theme['badge_border'], width=1
    )
    draw_centered_text(draw, [pad_x, badge_y, pad_x + badge_w, badge_y + badge_h], channel_badge, font_badge, "#ffffff")

    h_bbox = draw.textbbox((0, 0), channel_handle, font=font_handle)
    handle_w = h_bbox[2] - h_bbox[0]
    draw.text((card_x2 - 46 - handle_w, badge_y + 6), channel_handle, font=font_handle, fill=theme['handle_color'])

    # Pre-calculate Title lines, Salary pill, and Chips layout to vertically center middle block!
    max_title_w = (card_x2 - card_x1) - 92
    lines, curr = [], []
    for w in clean_title.split():
        curr.append(w)
        bbox = draw.textbbox((0, 0), " ".join(curr), font=font_title)
        if (bbox[2] - bbox[0]) > max_title_w:
            curr.pop()
            if curr:
                lines.append(" ".join(curr))
            curr = [w]
    if curr:
        lines.append(" ".join(curr))
    title_lines = lines[:2]
    title_block_h = len(title_lines) * title_line_h

    # Salary display prep
    sal_display = (salary or "").strip()
    has_digits = bool(re.search(r'\d+', sal_display))
    currency_kw = ['₽', 'руб', '$', 'usd', 'юан', 'cny', 'eur', '€']
    has_curr = any(c in sal_display.lower() for c in currency_kw)

    if has_digits and not has_curr:
        sal_display = f"{sal_display} ₽"
    elif not has_digits and not has_curr:
        sal_display = "Зарплата по договоренности"

    if len(sal_display) > 36:
        font_salary = get_best_font(28, bold=True)

    s_bbox = draw.textbbox((0, 0), sal_display, font=font_salary)
    sal_w = min((s_bbox[2] - s_bbox[0]) + 54, max_title_w)
    sal_h = 60

    # Chips prep & row simulation
    max_x = card_x2 - 46
    footer_y = card_y2 - 62

    all_chips = []
    if location and location.lower() not in ("по договоренности", "не указано"):
        all_chips.append(location)
    for c in (chips or []):
        c_clean = re.sub(r'^[^\wА-Яа-яЁё0-9]+', '', str(c)).strip()
        if c_clean and all(c_clean.lower() != existing.lower() for existing in all_chips):
            all_chips.append(c_clean)

    ch = 46
    chip_rows = [[]]
    sim_x = pad_x
    for c in all_chips[:6]:
        c_clean = c.replace("📍", "").replace("✓", "").replace("•", "").strip()
        if len(c_clean) > 28:
            c_clean = c_clean[:25].rstrip() + "..."
        c_bbox = draw.textbbox((0, 0), c_clean, font=font_chip)
        cw = (c_bbox[2] - c_bbox[0]) + 50
        if sim_x + cw > max_x and chip_rows[-1]:
            if len(chip_rows) >= 2:
                break
            chip_rows.append([])
            sim_x = pad_x
        chip_rows[-1].append((c_clean, cw, c_bbox))
        sim_x += cw + 14

    num_chip_rows = len([r for r in chip_rows if r])
    chips_block_h = num_chip_rows * ch + max(0, num_chip_rows - 1) * 14

    # Vertically center [Title + gap(26) + Salary + gap(32) + Chips] between top header and footer divider
    gap_title_sal = 26
    gap_sal_chips = 34
    middle_total_h = title_block_h + gap_title_sal + sal_h + gap_sal_chips + chips_block_h
    zone_top = badge_y + badge_h + 18
    zone_bottom = footer_y - 24
    start_y = zone_top + max(12, int((zone_bottom - zone_top - middle_total_h) / 2))

    # Draw Title
    curr_y = start_y
    for ln in title_lines:
        draw.text((pad_x, curr_y), ln, font=font_title, fill="#f8fafc")
        curr_y += title_line_h

    # Draw Salary Pill
    sal_y = curr_y + gap_title_sal - 8
    sal_fill = "#059669" if has_digits else "#334155"
    sal_outline = "#10b981" if has_digits else "#475569"
    draw.rounded_rectangle(
        [pad_x, sal_y, pad_x + sal_w, sal_y + sal_h],
        radius=14, fill=sal_fill, outline=sal_outline, width=1
    )
    draw_centered_text(draw, [pad_x, sal_y, pad_x + sal_w, sal_y + sal_h], sal_display, font_salary, "#ffffff")

    # Draw Chips
    chips_y = sal_y + sal_h + gap_sal_chips
    for row in chip_rows:
        if not row:
            continue
        chip_x = pad_x
        for c_clean, cw, c_bbox in row:
            draw.rounded_rectangle(
                [chip_x, chips_y, chip_x + cw, chips_y + ch],
                radius=11, fill="#1e293b", outline="#334155", width=1
            )
            dot_r = 4
            dot_x = chip_x + 18
            dot_y = chips_y + (ch // 2)
            draw.ellipse([dot_x - dot_r, dot_y - dot_r, dot_x + dot_r, dot_y + dot_r], fill=theme['dot_color'])
            txt_h = c_bbox[3] - c_bbox[1]
            txt_y = chips_y + (ch - txt_h) / 2 - c_bbox[1]
            draw.text((chip_x + 32, txt_y), c_clean, font=font_chip, fill="#e2e8f0")
            chip_x += cw + 14
        chips_y += ch + 14

    # Footer Bar
    draw.line([(pad_x, footer_y - 22), (card_x2 - 46, footer_y - 22)], fill="#1e293b", width=1)
    draw.text((pad_x, footer_y + 4), channel_name, font=font_footer, fill="#94a3b8")

    btn_text = "ОТКЛИКНУТЬСЯ"
    btn_bbox = draw.textbbox((0, 0), btn_text, font=font_cta)
    btn_w = (btn_bbox[2] - btn_bbox[0]) + 42
    btn_h = 42
    btn_x = card_x2 - 46 - btn_w
    btn_y = footer_y - 4
    draw.rounded_rectangle([btn_x, btn_y, btn_x + btn_w, btn_y + btn_h], radius=10, fill=theme['cta_bg'])
    draw_centered_text(draw, [btn_x, btn_y, btn_x + btn_w, btn_y + btn_h], btn_text, font_cta, theme['cta_text'])

    img.convert("RGB").save(output_path, quality=95)
    return output_path


def fallback_parse_card_info(text: str, default_location: str = "Луганск") -> dict:
    """Fallback regex card parser if structured JSON fields are incomplete."""
    first_line = text.splitlines()[0] if text else "Вакансия"
    clean_line = re.sub(r'^[^\wА-Яа-яЁё]+', '', first_line).strip()
    title, raw_salary = clean_line, ""

    m_header = re.search(r'\*\*(.*?)\*\*\s*[•—–-]\s*\*?\*?(.*?)\*?\*?$', clean_line)
    if m_header:
        title = m_header.group(1).strip()
        raw_salary = m_header.group(2).strip().replace('**', '')
    elif '•' in clean_line:
        parts = clean_line.split('•', 1)
        title = parts[0].replace('**', '').strip()
        raw_salary = parts[1].replace('**', '').strip()
    else:
        title = clean_line.replace('**', '').strip()

    m_loc = re.search(r'\*\*(?:Локация|Формат):\*\*\s*\n+([^\n]+)', text)
    location = m_loc.group(1).strip() if m_loc else default_location

    salary_kw = ['₽', 'руб', '$', 'usd', 'юан', 'cny', 'eur', 'договор', 'оклад', 'ставк', 'смен']
    if raw_salary and (re.search(r'\d+', raw_salary) or any(k in raw_salary.lower() for k in salary_kw)):
        salary = raw_salary
    else:
        salary = "По договоренности"

    return {
        'card_title': title[:50],
        'card_salary': salary,
        'card_location': location[:26],
        'card_chips': ["Проверенная вакансия", "Прямой контакт"]
    }


# ==================== AI MODERATION + STRUCTURED JSON REWRITER ====================

def analyze_and_rewrite_with_gemini(raw_text: str, channel_type: str = 'chinese') -> dict:
    """
    Single-call AI Moderator + Structured Extractor + Luxury Copywriter with 4-model fallback.
    Returns dict: {'is_valid', 'reject_reason', 'post_text', 'card_title', 'card_salary', 'card_location', 'card_chips'}
    """
    if not GEMINI_API_KEY:
        print("[Gemini Error]: GEMINI_API_KEY is not set!")
        return None

    if channel_type == 'chinese':
        role_desc = "главный редактор и строгий модератор премиального канала 'Китаисты | Вакансии, ВЭД и Переводы'"
        valid_rules = """
ОТКЛОНЯЙ (is_valid = false), ЕСЛИ исходный текст это:
- Платный или бесплатный курс, обучение, марафон, вебинар, наставничество, старт потока, инфобизнес;
- Резюме соискателя ("ищу работу", "предлагаю услуги репетитора/переводчика");
- Хостес, консумация, клубы/KTV, танцоры/модели go-go, сомнительная работа в Мьянме/Камбодже;
- Военная служба, СВО, контрактная армия;
- Реклама канала, крипто/казино/ставки или пост БЕЗ РЕАЛЬНЫХ КОНТАКТОВ (прямая ссылка на вакансию/проект на hh.ru, rabota.ru, careerist.ru, trudvsem.ru, kwork.ru, habr, linkedin, indeed или WeChat/微信 ID ЯВЛЯЮТСЯ валидным контактом!).
ПРИНИМАЙ (is_valid = true) ТОЛЬКО реальные деловые вакансии и заказы, где действительно требуется китайский язык или работа с Китаем/ВЭД/закупками/переводами/преподаванием.
ВАЖНО: если исходный текст написан на китайском или английском языке — переведи его на безупречный деловой русский язык."""
        format_sample = """🇨🇳 **Преподаватель китайского языка** • **от 100 000 ₽**

📍 **Формат:**

Удаленно

🎯 **Обязанности:**

• Преподавание китайского языка взрослым и детям в мини-группах
• Подготовка студентов к сдаче HSK 3-5

📌 **Требования:**

• Уровень китайского языка от HSK 5
• Опыт преподавания от 1 года

💼 **Условия:**

• Гибкий график работы
• Почасовая оплата дважды в месяц

📞 **Контакты:**

@contact_example или +7 999 000-00-00

#удаленка #преподаватель #китайский #вакансии #вэд

📢 Разместить вакансию в канале: @touka340"""
        hashtag_rule = "ПЕРВЫЙ хештег: #удаленка или город (#москва, #петербург, #гуанчжоу). ВТОРОЙ: профессия (#переводчик, #преподаватель, #менеджер, #байер, #логист). Далее: #китайский #вакансии #вэд"
    elif channel_type == 'lugansk':
        role_desc = "главный редактор и строгий модератор канала 'Работа Луганск | Вакансии ЛНР'"
        valid_rules = """
ОТКЛОНЯЙ (is_valid = false), ЕСЛИ исходный текст это:
- Любая военная служба, СВО, контракт, армия, БПЛА, «вахта с выплатой при подписании»;
- Продажа товаров, вещей, стройматериалов, еврокубов, авто, запчастей или реклама платных услуг мастера;
- Резюме соискателя ("ищу работу", "ищу подработку");
- Вакансия в другом регионе (не Луганск и не ЛНР);
- Реклама курсов, сетевого маркетинга, казино, займов или пост БЕЗ РЕАЛЬНЫХ КОНТАКТОВ (прямая ссылка на hh.ru/vacancy/... ЯВЛЯЕТСЯ валидным контактом!).
ПРИНИМАЙ (is_valid = true) ТОЛЬКО реальные мирные вакансии в Луганске и ЛНР."""
        format_sample = """🏢 **Грузчик на склад** • **от 45 000 ₽**

📍 **Локация:**

г. Луганск, Артемовский район

🎯 **Обязанности:**

• Погрузочно-разгрузочные работы на складе
• Комплектация товаров по накладным

📌 **Требования:**

• Ответственность и пунктуальность
• Готовность к физическому труду

💼 **Условия и график:**

• График 5/2 с 8:00 до 17:00
• Официальное оформление с первого дня

📞 **Контакты:**

+7 959 130-18-77 Александр

#луганск #грузчик #склад #работалуганск #вакансии #лнр

📢 Подать вакансию в канал: @touka340"""
        hashtag_rule = "ПЕРВЫЙ хештег: #луганск или город ЛНР (#алчевск, #краснодон). ВТОРОЙ: специальность (#повар, #водитель, #продавец, #бухгалтер). Далее: #работалуганск #вакансии #лнр"
    else:  # realestate
        role_desc = "топ-риелтор и строгий модератор канала 'Недвижимость Луганск | Аренда и Продажа'"
        valid_rules = """
ОТКЛОНЯЙ (is_valid = false), ЕСЛИ исходный текст это:
- Запрос "сниму квартиру / ищу дом / куплю квартиру" (нам нужны только предложения СДАМ или ПРОДАМ);
- Общая спам-реклама агентства без конкретного объекта ("подберем любую 1-2-3к квартиру во всех районах города");
- Не недвижимость, военная тема или пост БЕЗ РЕАЛЬНЫХ КОНТАКТОВ.
ПРИНИМАЙ (is_valid = true) ТОЛЬКО конкретные объекты аренды или продажи квартиры/дома/коммерции в Луганске и ЛНР."""
        format_sample = """🏠 **СДАМ: 1-комнатная квартира** • **30 000 ₽ / мес**

📍 **Локация:**

кв. Мирный, Луганск

📐 **Параметры:**

38 м², 4/9 этаж, евроремонт

🛋 **Удобства и техника:**

• Полностью меблирована
• Холодильник, стиральная машина, кондиционер
• Автономное отопление, скоростной Wi-Fi

💰 **Условия аренды:**

• На длительный срок
• Залог за 1 месяц

📞 **Контакты для просмотра:**

+7 959 000-00-00

#луганск #1к_квартира #длительно #аренда #недвижимость

📢 Разместить объявление: @touka340"""
        hashtag_rule = "ПЕРВЫЙ хештег: город/район (#луганск, #центр, #мирный). ВТОРОЙ: тип (#1к_квартира, #2к_квартира, #дом, #посуточно, #длительно). Далее: #аренда или #продажа #недвижимость"

    prompt = f"""Ты {role_desc}.
Твоя задача: проверить исходный текст и вернуть СТРОГО валидный JSON-объект со следующими полями:
- "is_valid": boolean (true или false)
- "reject_reason": string (короткая причина, если is_valid=false, иначе "")
- "card_title": string (четкое название вакансии/объекта без опечаток и без эмодзи, до 45 символов)
- "card_salary": string (ТОЛЬКО зарплата/цена, например "от 80 000 ₽" или "По договоренности". НИКОГДА не пиши туда город или название компании!)
- "card_location": string (краткая локация/формат до 24 символов, например "Луганск, Центр" или "Удаленно")
- "card_chips": array of strings (3–4 очень коротких емких тега по 1–3 слова, до 20 символов каждый, например ["HSK 5+", "График 5/2", "Опыт от 1 года", "Официально"])
- "post_text": string (безупречно отредактированный пост БЕЗ опечаток, до 800 символов!)

ПРАВИЛА МОДЕРАЦИИ:
{valid_rules}

СТРОГИЕ ПРАВИЛА ОФОРМЛЕНИЯ post_text:
1. Безупречный русский язык! Проверь каждое слово на опечатки (никаких «Воводитель» вместо «Водитель»).
2. ПОСЛЕ КАЖДОГО ЗАГОЛОВКА С ДВОЕТОЧИЕМ ДЕЛАЙ ДВОЙНОЙ ПЕРЕНОС СТРОКИ (\\n\\n)!
3. КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО использовать любые скобки: [], 【】, (). Даже в номерах телефонов пиши без скобок: +7 959 123-45-67.
4. В заголовке после точки • пиши ТОЛЬКО зарплату/цену или «По договоренности».
5. Сохрани ВСЕ реальные контакты работодателя/собственника из исходника.
6. ХЕШТЕГИ: {hashtag_rule}
7. В самом конце post_text обязательно поставь футер точно как в образце.

Образец идеального post_text:
{format_sample}

Исходный текст:
{raw_text}
"""

    payload = {
        'contents': [{'parts': [{'text': prompt}]}],
        'generationConfig': {
            'responseMimeType': 'application/json',
            'temperature': 0.3
        }
    }
    body_bytes = json.dumps(payload).encode('utf-8')

    for model in GEMINI_MODELS:
        url = f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}'
        req = urllib.request.Request(url, data=body_bytes, headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=14) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                raw_json = data['candidates'][0]['content']['parts'][0]['text'].strip()
                # Strip markdown code fences if a fallback model wrapped JSON
                if raw_json.startswith('```'):
                    raw_json = re.sub(r'^```(?:json)?\s*|\s*```$', '', raw_json, flags=re.DOTALL).strip()
                parsed = json.loads(raw_json)
                if not isinstance(parsed, dict):
                    continue
                if parsed.get('is_valid') and parsed.get('post_text'):
                    parsed['post_text'] = normalize_post_text(str(parsed['post_text']))
                    parsed['model_used'] = model
                return parsed
        except Exception as e:
            print(f"[Gemini {model}] fallback triggered: {e}")
            continue

    print("[Gemini Error]: All models in fallback chain failed.")
    return None


# ==================== MEDIA HELPERS ====================

def _is_photo_msg(m) -> bool:
    """Returns True if Telethon message contains an actual photo or image document."""
    if getattr(m, 'photo', None):
        return True
    doc = getattr(m, 'document', None)
    return bool(doc and (getattr(doc, 'mime_type', '') or '').startswith('image/'))


def _normalize_photo_for_tg(file_path: str) -> str | None:
    """Validates and converts image to a Telegram/VK-safe JPEG (<= 2560px, < 10 MB)."""
    if not file_path or not os.path.exists(file_path):
        return None
    try:
        with Image.open(file_path) as im:
            im = ImageOps.exif_transpose(im)
            if im.mode != 'RGB':
                im = im.convert('RGB')
            w, h = im.size
            if w < 10 or h < 10 or max(w, h) / max(1, min(w, h)) > 15:
                os.remove(file_path)
                return None
            resample = getattr(Image, 'Resampling', Image).LANCZOS
            if max(w, h) > 2560:
                im.thumbnail((2560, 2560), resample)
            im.save(file_path, format='JPEG', quality=88, optimize=True)
            if os.path.getsize(file_path) > 9_500_000:
                im.save(file_path, format='JPEG', quality=72, optimize=True)
        if os.path.getsize(file_path) > 9_800_000:
            os.remove(file_path)
            return None
        return file_path
    except Exception:
        try:
            if os.path.exists(file_path):
                os.remove(file_path)
        except Exception:
            pass
        return None


async def download_donor_photos(client: TelegramClient, donor_entity, msg, all_donor_messages: list, max_photos: int = 4):
    downloaded = []
    try:
        if msg.grouped_id:
            album_msgs = [m for m in all_donor_messages if m.grouped_id == msg.grouped_id and _is_photo_msg(m)]
            for i, m in enumerate(album_msgs[:max_photos]):
                file_path = os.path.join(TEMP_MEDIA_DIR, f"re_{msg.id}_{i}.jpg")
                p = await client.download_media(m, file=file_path)
                norm = _normalize_photo_for_tg(p)
                if norm:
                    downloaded.append(norm)
        elif _is_photo_msg(msg):
            file_path = os.path.join(TEMP_MEDIA_DIR, f"re_{msg.id}_0.jpg")
            p = await client.download_media(msg, file=file_path)
            norm = _normalize_photo_for_tg(p)
            if norm:
                downloaded.append(norm)
    except Exception as e:
        print(f"[Media download error]: {e}")
    return downloaded


def cleanup_media(files: list):
    for f in files:
        try:
            if os.path.exists(f):
                os.remove(f)
        except Exception:
            pass


# ==================== ZERO-TELEGRAM VKONTAKTE SANITIZER & PUBLISHER ====================

def format_vk_text(text: str, channel_type: str) -> str:
    """
    Bulletproof VK sanitizer:
    - Removes markdown bold/italic (** and __)
    - Removes ALL Telegram footers, channel handles, t.me links, and ANY mention of Telegram/ТГ/TG
      while preserving real phone numbers & contact usernames!
    - Appends 100% native VK CTA (@made1nseryoga + community messages).
    """
    clean = text.replace('**', '').replace('__', '')
    clean = re.sub(r'@?uns0nder\b', '', clean, flags=re.IGNORECASE)

    lines = clean.splitlines()
    filtered_lines = []
    for line in lines:
        l_lower = line.lower()
        # Drop our own Telegram channel CTA footers
        if any(bad in l_lower for bad in ('@touka340', '@chinavacancy', '@luganskvakansii', '@kvartirylugansk', '@madeinseryoga')):
            continue
        if any(bad in l_lower for bad in ('подать вакансию в канал', 'разместить вакансию в канале', 'разместить объявление:', 'размещение вакансий:', 'полезные ссылочки', 'мы вконтакте')):
            continue

        # Convert t.me/username links into plain @username without killing phone numbers on the same line
        sanitized = re.sub(r'https?://(?:t\.me|telegram\.me)/([a-zA-Z0-9_]+)', r'@\1', line, flags=re.IGNORECASE)
        sanitized = re.sub(r'\b(?:t\.me|telegram\.me)/([a-zA-Z0-9_]+)', r'@\1', sanitized, flags=re.IGNORECASE)
        # Drop bare invite links (t.me/+...)
        sanitized = re.sub(r'https?://(?:t\.me|telegram\.me)/\+\S+', '', sanitized, flags=re.IGNORECASE)

        # Scrub ANY word mentioning Telegram (incl. preceding "и / или" so we never leave "WhatsApp и .")
        sanitized = re.sub(
            r'(?:,\s*|\s+(?:и|или|либо|/|&)\s+)\b(?:telegram|телеграмм|телеграм|телега|телегу|тг|tg)\b(?:\s*[:\-–—]?\s*)?',
            '', sanitized, flags=re.IGNORECASE
        )
        sanitized = re.sub(r'\b(?:telegram|телеграмм|телеграм|телега|телегу|тг|tg)\b\s*[:\-–—]?\s*', '', sanitized, flags=re.IGNORECASE)
        sanitized = re.sub(r'\s+([.,!?;:])', r'\1', sanitized)
        sanitized = re.sub(r'[ \t]{2,}', ' ', sanitized).strip()
        sanitized = re.sub(r'(?:,|;|/|\sи|\sили)\s*\.?\s*$', lambda m: '.' if '.' in m.group(0) else '', sanitized).strip()
        filtered_lines.append(sanitized)

    cleaned_body = '\n'.join(filtered_lines).strip()
    cleaned_body = re.sub(r'\n{3,}', '\n\n', cleaned_body)

    cta = VK_GROUPS.get(channel_type, {}).get('cta', '📩 По всем вопросам: @made1nseryoga или в сообщения группы!')
    return f"{cleaned_body}\n\n{cta}"


def _vk_api(method: str, params: dict, token: str, timeout: int = 12) -> dict:
    """Calls VK API method via POST form encoding."""
    p = dict(params, v='5.131', access_token=token)
    data = urllib.parse.urlencode(p).encode('utf-8')
    req = urllib.request.Request(f'https://api.vk.com/method/{method}', data=data, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))


def upload_wall_photos_vk(channel_type: str, file_paths: list, limit: int = 4) -> list:
    """Uploads local card/apartment photos to a VK community wall using VK_USER_TOKEN (photos.getWallUploadServer -> saveWallPhoto)."""
    grp = VK_GROUPS.get(channel_type)
    if not grp or not VK_USER_TOKEN or not file_paths:
        return []

    attachments = []
    for path in file_paths[:limit]:
        if not path or not os.path.exists(path):
            continue
        with open(path, 'rb') as f:
            img_bytes = f.read()

        for attempt in range(1, 4):
            try:
                srv = _vk_api('photos.getWallUploadServer', {'group_id': grp['id']}, VK_USER_TOKEN)
                upload_url = srv.get('response', {}).get('upload_url')
                if not upload_url:
                    print(f"[{channel_type}] ⚠️ VK getWallUploadServer error: {srv.get('error')}")
                    break

                boundary = '----VKWallBoundary' + str(int(time.time() * 1000))
                body = (
                    f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="photo.jpg"\r\n'
                    f'Content-Type: image/jpeg\r\n\r\n'
                ).encode('utf-8') + img_bytes + f'\r\n--{boundary}--\r\n'.encode('utf-8')
                up_req = urllib.request.Request(upload_url, data=body, headers={
                    'Content-Type': f'multipart/form-data; boundary={boundary}',
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
                })
                try:
                    with urllib.request.urlopen(up_req, timeout=25) as resp:
                        raw = resp.read().decode('utf-8', errors='replace').strip()
                except urllib.error.HTTPError as he:
                    print(f"[{channel_type}] ⚠️ VK shard HTTP {he.code} on attempt {attempt}, retrying...")
                    time.sleep(1.0)
                    continue

                if not raw.startswith('{'):
                    time.sleep(1.0)
                    continue

                up = json.loads(raw)
                if not up.get('photo') or up.get('photo') == '[]':
                    time.sleep(1.0)
                    continue

                saved = _vk_api('photos.saveWallPhoto', {
                    'group_id': grp['id'],
                    'photo': up['photo'],
                    'server': up['server'],
                    'hash': up['hash']
                }, VK_USER_TOKEN)
                items = saved.get('response') or []
                if items:
                    attachments.append(f"photo{items[0]['owner_id']}_{items[0]['id']}")
                else:
                    print(f"[{channel_type}] ⚠️ VK saveWallPhoto error: {saved.get('error')}")
                break
            except Exception as e:
                print(f"[{channel_type}] ⚠️ VK upload attempt {attempt} error: {e}")
                time.sleep(1.0)

    return attachments


def post_to_vk_group(channel_type: str, text: str, attachments: list = None, using_user_token: bool = False) -> bool:
    """Posts natively to VKontakte community wall (text + photos in ONE post) with 0 Telegram footprint."""
    grp = VK_GROUPS.get(channel_type)
    if not grp or not grp.get('token'):
        return False

    vk_text = format_vk_text(text, channel_type)

    # When photos were uploaded via VK_USER_TOKEN (saveWallPhoto), wall.post must use VK_USER_TOKEN (from_group=1)
    # so VK accepts the user's savedWallPhoto attachments; otherwise use eternal group token.
    if attachments and using_user_token and VK_USER_TOKEN:
        try:
            res = _vk_api('wall.post', {
                'owner_id': -grp['id'],
                'from_group': 1,
                'message': vk_text,
                'attachments': ','.join(attachments[:10])
            }, VK_USER_TOKEN)
            if 'response' in res:
                print(f"[{channel_type}] 🌐 VK Wall Post SUCCESS (with {len(attachments)} photos): Post ID {res['response']['post_id']}")
                return True
            print(f"[{channel_type}] ⚠️ VK user-token wall.post error (falling back to group token): {res.get('error')}")
        except Exception as e:
            print(f"[{channel_type}] ⚠️ VK user-token wall.post error (falling back): {e}")

    try:
        params = {
            'owner_id': -grp['id'],
            'from_group': 1,
            'message': vk_text,
        }
        # Group tokens attach existing VK donor photos for realestate cleanly
        if attachments and not using_user_token and channel_type == 'realestate':
            params['attachments'] = ','.join(attachments[:10])

        res = _vk_api('wall.post', params, grp['token'])
        if 'response' in res:
            n = len(params['attachments'].split(',')) if 'attachments' in params else 0
            print(f"[{channel_type}] 🌐 VK Wall Post SUCCESS: Post ID {res['response']['post_id']} (photos: {n})")
            return True
        print(f"[{channel_type}] ⚠️ VK wall.post returned error: {res.get('error')}")
    except Exception as e:
        print(f"[{channel_type}] ⚠️ VK wall.post error: {e}")
    return False


# ==================== DONOR ROTATION HELPER ====================

def rotated_donors(donors: list) -> list:
    """Rotates donor order fairly each 30-min cycle so channels pull diverse content across all sources."""
    pool = list(donors)
    random.shuffle(pool)
    return pool


# ==================== SHARED PUBLISH HELPER ====================

async def publish_post_to_both(
    client: TelegramClient,
    target_channel_id: int,
    channel_type: str,
    ai_result: dict,
    media_files: list,
    vk_attachments: list,
    msg_key: str,
    raw_source_text: str,
    history: dict
) -> bool:
    """Handles card generation (if job), safe HTML Telegram send, simultaneous VK cross-post, and history save."""
    rewritten = smart_truncate_caption(ai_result['post_text'], max_len=890)

    # Final safety & contact checks after AI rewrite
    bad, bad_reason = is_forbidden_or_spam(rewritten, channel_type)
    if bad:
        print(f"[{channel_type}] Discarded post-rewrite ({bad_reason}).")
        history[channel_type].append(msg_key)
        return False

    if not has_real_contact(rewritten):
        print(f"[{channel_type}] Discarded: no actionable contacts after rewrite.")
        history[channel_type].append(msg_key)
        return False

    history_signatures = history['signatures'][channel_type]
    is_rewritten_dup, r_reason = is_duplicate_post(rewritten, history_signatures)
    if is_rewritten_dup:
        print(f"[{channel_type}] ⚠️ Discarded post-rewrite duplicate: {r_reason}")
        history[channel_type].append(msg_key)
        return False

    # Generate agency-grade branded card for job channels
    if channel_type != 'realestate':
        fallback = fallback_parse_card_info(
            rewritten,
            default_location="Удаленно" if channel_type == 'chinese' else "Луганск"
        )
        c_title = (ai_result.get('card_title') or fallback['card_title']).strip()
        c_salary = (ai_result.get('card_salary') or fallback['card_salary']).strip()
        c_loc = (ai_result.get('card_location') or fallback['card_location']).strip()
        c_chips = ai_result.get('card_chips') or fallback['card_chips']

        card_badge = "ВАКАНСИЯ • КИТАЙСКИЙ ЯЗЫК" if channel_type == 'chinese' else "ВАКАНСИЯ • ЛУГАНСК"
        ch_name = "Китаисты | Вакансии, ВЭД и Переводы" if channel_type == 'chinese' else "Работа Луганск | Вакансии ЛНР"
        ch_handle = "@chinavacancy" if channel_type == 'chinese' else "@luganskvakansii"
        safe_id = re.sub(r'[^a-zA-Z0-9_]', '_', msg_key)
        card_out = os.path.join(TEMP_MEDIA_DIR, f"card_{safe_id}.jpg")

        try:
            generate_vacancy_card(c_title, c_salary, c_loc, c_chips, card_badge, channel_type, ch_name, ch_handle, card_out)
            if os.path.exists(card_out):
                media_files = [card_out]
        except Exception as ce:
            print(f"[Card error]: {ce}")

    tg_html = to_telegram_html(rewritten, channel_type)

    try:
        if media_files:
            await client.send_file(target_channel_id, media_files, caption=tg_html, parse_mode='html')
            print(f"[{channel_type}] 🚀 TG POSTED ({ai_result.get('model_used', 'gemini')}) WITH {len(media_files)} MEDIA to {target_channel_id}!")
        else:
            await client.send_message(target_channel_id, tg_html, parse_mode='html', link_preview=False)
            print(f"[{channel_type}] 🚀 TG POSTED ({ai_result.get('model_used', 'gemini')}) to {target_channel_id}!")

        # Simultaneously post to VKontakte Community
        vk_temp_files = []
        try:
            vk_photos = None
            used_user_tok = False
            if VK_USER_TOKEN:
                if channel_type != 'realestate':
                    # Render a VK-native variant of the card showing vk.com/... handle instead of @tg_handle
                    vk_handle = 'vk.com/chinavacancy' if channel_type == 'chinese' else 'vk.com/luganskvakansii'
                    vk_card = os.path.join(TEMP_MEDIA_DIR, f"vk_card_{safe_id}.jpg")
                    generate_vacancy_card(c_title, c_salary, c_loc, c_chips, card_badge, channel_type, ch_name, vk_handle, vk_card)
                    if os.path.exists(vk_card):
                        vk_temp_files.append(vk_card)
                        vk_photos = await asyncio.to_thread(upload_wall_photos_vk, channel_type, [vk_card], 1)
                elif media_files:
                    # Upload downloaded apartment photos directly to group's own wall album so VK never drops protected donor photos
                    vk_photos = await asyncio.to_thread(upload_wall_photos_vk, channel_type, media_files, 6)
                used_user_tok = bool(vk_photos)

            # Fallback to existing donor VK attachments if direct user upload was not done
            if not vk_photos and vk_attachments and channel_type == 'realestate':
                vk_photos = vk_attachments

            await asyncio.to_thread(post_to_vk_group, channel_type, rewritten, vk_photos, used_user_tok)
        except Exception as vke:
            print(f"[{channel_type}] VK cross-post error: {vke}")
        finally:
            cleanup_media(vk_temp_files)

        history[channel_type].append(msg_key)
        sig = extract_signatures(raw_source_text + "\n" + rewritten)
        history_signatures.append(sig)
        save_history(history)
        cleanup_media(media_files)
        await asyncio.sleep(3)
        return True
    except Exception as pe:
        print(f"[{channel_type}] Error sending post: {pe}")
        cleanup_media(media_files)
        return False


# ==================== SHARED CANDIDATE FILTER & PUBLISH HELPER ====================

async def _evaluate_and_publish(
    client: TelegramClient,
    target_channel_id: int,
    channel_type: str,
    history: dict,
    msg_key: str,
    raw_text: str,
    age_hours: float,
    source_label: str,
    media_files: list = None,
    vk_attachments: list = None,
) -> bool:
    """Unified pipeline: spam filter -> topic filter -> contact check -> dedup -> Gemini -> publish."""
    history_list = history.setdefault(channel_type, [])
    history_signatures = history['signatures'].setdefault(channel_type, [])

    bad, bad_reason = is_forbidden_or_spam(raw_text, channel_type)
    if bad:
        print(f"[{channel_type}] Skip {source_label} ({bad_reason}) key={msg_key}")
        history_list.append(msg_key)
        return False

    if not has_real_contact(raw_text):
        history_list.append(msg_key)
        return False

    if channel_type == 'chinese':
        if not is_chinese_relevant(raw_text) or not has_job_intent(raw_text):
            history_list.append(msg_key)
            return False
    elif channel_type == 'realestate':
        txt_low = raw_text.lower()
        if not any(k in txt_low for k in ('сдам', 'сдается', 'сдаётся', 'продам', 'продается', 'продаётся', 'квартир', 'аренд', 'комнат', 'дом', 'посуточн')):
            history_list.append(msg_key)
            return False

    is_dup, dup_reason = is_duplicate_post(raw_text, history_signatures)
    if is_dup:
        print(f"[{channel_type}] ⚠️ Skip {source_label} duplicate: {dup_reason} ({msg_key})")
        history_list.append(msg_key)
        return False

    print(f"[{channel_type}] Analyzing fresh {source_label} ({age_hours:.1f}h ago) key={msg_key}...")
    ai_res = await asyncio.to_thread(analyze_and_rewrite_with_gemini, raw_text, channel_type)
    if not ai_res:
        return False
    if not ai_res.get('is_valid'):
        print(f"[{channel_type}] 🛡️ AI Moderator rejected {source_label} {msg_key}: {ai_res.get('reject_reason', 'invalid')}")
        history_list.append(msg_key)
        return False

    return await publish_post_to_both(
        client, target_channel_id, channel_type, ai_res,
        media_files or [], vk_attachments, msg_key, raw_text, history
    )


# ==================== TELEGRAM PUBLIC WEB + TELETHON PROCESSOR ====================

def fetch_tg_web_posts(donor: str) -> list | None:
    """
    Reads public Telegram channel posts via https://t.me/s/<donor> without consuming
    Telethon ResolveUsernameRequest quota (prevents FloodWait on 30+ channels).
    Returns None if donor is a chat/private (no t.me/s/ preview) so Telethon fallback can run.
    """
    url = f'https://t.me/s/{donor}'
    try:
        page = _http_get_text(url, timeout=7, retries=1)
    except Exception:
        return None

    if 'tgme_widget_message' not in page:
        return None

    posts = []
    for blk in page.split('data-post="')[1:]:
        post_ref = blk.split('"', 1)[0]
        if '/' not in post_ref:
            continue
        try:
            msg_id = int(post_ref.rsplit('/', 1)[1])
        except ValueError:
            continue

        tm = re.search(r'<time[^>]+datetime="([^"]+)"', blk)
        pub_dt = None
        if tm:
            try:
                pub_dt = datetime.fromisoformat(tm.group(1).replace('Z', '+00:00'))
            except Exception:
                pub_dt = None

        tx_m = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', blk, re.S)
        if not tx_m:
            continue
        raw_html = tx_m.group(1)
        # Preserve clickable external links / @mentions inside message body
        with_links = re.sub(
            r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
            lambda m: f"{re.sub(r'<[^>]+>', '', m.group(2)).strip()} ({m.group(1)})" if m.group(1).startswith('http') else re.sub(r'<[^>]+>', '', m.group(2)),
            raw_html,
            flags=re.S
        )
        with_links = re.sub(r'<br\s*/?>', '\n', with_links)
        txt = html.unescape(re.sub(r'<[^>]+>', ' ', with_links))
        txt = re.sub(r'[ \t]{2,}', ' ', txt)
        txt = re.sub(r'\n{3,}', '\n\n', txt).strip()

        if len(txt) >= 60:
            posts.append({'id': msg_id, 'date': pub_dt, 'text': txt})

    posts.reverse()  # Newest first
    return posts


async def process_telegram_donors(client: TelegramClient, donors: list, target_channel_id: int, channel_type: str, history: dict, max_posts: int = 1) -> int:
    if not target_channel_id:
        return 0

    published_count = 0
    history_list = history.setdefault(channel_type, [])
    now = datetime.now(timezone.utc)

    ordered_donors = rotated_donors(donors)
    web_batch_cache = {}
    batch_size = 8

    def _prefetch_tg_batch(batch_donors: list) -> dict:
        with ThreadPoolExecutor(max_workers=len(batch_donors)) as pool:
            return dict(zip(batch_donors, pool.map(fetch_tg_web_posts, batch_donors)))

    for idx, donor in enumerate(ordered_donors):
        if published_count >= max_posts:
            break

        # For text/card job channels, prefetch zero-FloodWait t.me/s/ pages in parallel batches
        if channel_type != 'realestate':
            if donor not in web_batch_cache:
                batch = ordered_donors[idx:idx + batch_size]
                web_batch_cache.update(await asyncio.to_thread(_prefetch_tg_batch, batch))
            web_posts = web_batch_cache.get(donor)
        else:
            web_posts = None
        if web_posts is not None:
            for item in web_posts:
                age_hours = 0.0
                if item['date']:
                    age_hours = (now - item['date'].astimezone(timezone.utc)).total_seconds() / 3600
                    if age_hours > MAX_POST_AGE_HOURS:
                        continue
                msg_key = f"{donor}_{item['id']}"
                if msg_key in history_list:
                    continue
                ok = await _evaluate_and_publish(
                    client, target_channel_id, channel_type, history,
                    msg_key, item['text'], age_hours, f"TG @{donor}"
                )
                if ok:
                    published_count += 1
                    if published_count >= max_posts:
                        break
            continue

        # Fallback to Telethon MTProto for realestate photo albums or group chats
        try:
            entity = await client.get_entity(donor)
            messages = await client.get_messages(entity, limit=20)
            for msg in messages:
                if not msg.text or len(msg.text) < 60:
                    continue
                age_hours = 0.0
                if msg.date:
                    age_hours = (now - msg.date).total_seconds() / 3600
                    if age_hours > MAX_POST_AGE_HOURS:
                        continue
                msg_key = f"{donor}_{msg.id}"
                if msg_key in history_list:
                    continue
                if channel_type == 'realestate' and not (_is_photo_msg(msg) or msg.grouped_id):
                    history_list.append(msg_key)
                    continue

                media_files = []
                if channel_type == 'realestate':
                    # Pre-check filters before downloading album photos
                    bad, _ = is_forbidden_or_spam(msg.text, channel_type)
                    if bad or not has_real_contact(msg.text):
                        history_list.append(msg_key)
                        continue
                    media_files = await download_donor_photos(client, entity, msg, messages, max_photos=4)
                    if not media_files:
                        history_list.append(msg_key)
                        continue

                ok = await _evaluate_and_publish(
                    client, target_channel_id, channel_type, history,
                    msg_key, msg.text, age_hours, f"TG @{donor}", media_files=media_files
                )
                if ok:
                    published_count += 1
                    if published_count >= max_posts:
                        break
        except Exception as e:
            print(f"[{channel_type}] Error reading TG donor @{donor}: {e}")

    return published_count


# ==================== VKONTAKTE GROUP WALL + GLOBAL SEARCH PROCESSORS ====================

async def process_vk_donors(client: TelegramClient, vk_donors: list, target_channel_id: int, channel_type: str, history: dict, max_posts: int = 1) -> int:
    if not target_channel_id or not VK_SERVICE_TOKEN:
        return 0

    published_count = 0
    history_list = history.setdefault(channel_type, [])
    now_ts = time.time()

    ordered_vk = rotated_donors(vk_donors)
    vk_batch_cache = {}
    vk_batch_size = 3

    def _prefetch_vk_batch(batch_donors: list) -> dict:
        with ThreadPoolExecutor(max_workers=len(batch_donors)) as pool:
            return dict(zip(batch_donors, pool.map(lambda d: fetch_vk_posts(d, count=12), batch_donors)))

    for idx, donor in enumerate(ordered_vk):
        if published_count >= max_posts:
            break
        if donor not in vk_batch_cache:
            batch = ordered_vk[idx:idx + vk_batch_size]
            vk_batch_cache.update(await asyncio.to_thread(_prefetch_vk_batch, batch))
        posts = vk_batch_cache.get(donor, [])
        for post in posts:
            if not post['text'] or len(post['text']) < 60:
                continue
            age_hours = (now_ts - post['date']) / 3600
            if age_hours > MAX_POST_AGE_HOURS:
                continue
            msg_key = f"vk_{donor}_{post['id']}"
            if msg_key in history_list:
                continue
            if channel_type == 'realestate' and not post.get('photos'):
                history_list.append(msg_key)
                continue

            media_files = []
            if channel_type == 'realestate':
                for i, purl in enumerate(post['photos'][:4]):
                    fpath = os.path.join(TEMP_MEDIA_DIR, f"vk_re_{post['id']}_{i}.jpg")
                    try:
                        await asyncio.to_thread(urllib.request.urlretrieve, purl, fpath)
                        norm = _normalize_photo_for_tg(fpath)
                        if norm:
                            media_files.append(norm)
                    except Exception as e:
                        print(f"[VK Photo download error]: {e}")
                if not media_files:
                    history_list.append(msg_key)
                    continue

            ok = await _evaluate_and_publish(
                client, target_channel_id, channel_type, history,
                msg_key, post['text'], age_hours, f"VK vk.com/{donor}",
                media_files=media_files, vk_attachments=post.get('photo_attachments')
            )
            if ok:
                published_count += 1
                if published_count >= max_posts:
                    break

    return published_count


async def process_vk_search_donors(client: TelegramClient, queries: list, target_channel_id: int, channel_type: str, history: dict, max_posts: int = 1) -> int:
    """Searches ALL public VK communities via newsfeed.search (requires VK_USER_TOKEN) for fresh vacancies."""
    if not target_channel_id or not VK_USER_TOKEN or not queries:
        return 0

    published_count = 0
    history_list = history.setdefault(channel_type, [])
    now_ts = time.time()
    own_owners = {-g['id'] for g in VK_GROUPS.values()} | {-235599666}

    for q in rotated_donors(queries):
        if published_count >= max_posts:
            break
        try:
            res = await asyncio.to_thread(_vk_api, 'newsfeed.search', {'q': q, 'count': 20, 'extended': 1}, VK_USER_TOKEN, 8)
            items = res.get('response', {}).get('items', [])
        except Exception as e:
            print(f"[{channel_type}] VK search error '{q}': {e}")
            continue

        for it in items:
            oid = it.get('owner_id', 0)
            # Only public communities/groups (negative owner_id), never personal profiles or our own walls
            if oid >= 0 or oid in own_owners or it.get('marked_as_ads', 0) == 1:
                continue
            text = (it.get('text') or '').strip()
            if len(text) < 70:
                continue
            age_hours = (now_ts - it.get('date', 0)) / 3600
            if age_hours > MAX_POST_AGE_HOURS:
                continue
            msg_key = f"vksearch_{abs(oid)}_{it.get('id')}"
            if msg_key in history_list:
                continue

            if not has_real_contact(text):
                history_list.append(msg_key)
                continue
            post_url = f"https://vk.com/wall{oid}_{it.get('id')}"
            raw_text = f"{text}\n\nИсточник ВК: {post_url}"
            ok = await _evaluate_and_publish(
                client, target_channel_id, channel_type, history,
                msg_key, raw_text, age_hours, f"VK Search ({q})"
            )
            if ok:
                published_count += 1
                if published_count >= max_posts:
                    break

    return published_count


# ==================== NON-HH EXTERNAL JOB PORTALS & FREELANCE EXCHANGES ====================

HH_BROWSER_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
    'Accept-Language': 'ru-RU,ru;q=0.9'
}


def _strip_html(raw_html: str) -> str:
    txt = html.unescape(raw_html or '')
    txt = re.sub(r'</?(?:p|li|br|div|ul|ol|h\d)[^>]*>', '\n', txt, flags=re.I)
    txt = re.sub(r'<[^>]+>', ' ', txt)
    txt = re.sub(r'[ \t]{2,}', ' ', txt)
    return re.sub(r'\n{2,}', '\n', txt).strip()


def _http_get_text(url: str, timeout: int = 8, retries: int = 1) -> str:
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HH_BROWSER_HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode('utf-8', errors='replace')
        except Exception as e:
            last_err = e
            if attempt + 1 < retries:
                time.sleep(0.5)
    raise last_err


def fetch_rabota_ru_vacancies(seen_keys: set = None) -> list:
    """Fetches fresh Chinese/VED vacancies from Rabota.ru with exact datePosted timestamps."""
    now = datetime.now(timezone.utc)
    seen_ids = set()
    seen_keys = seen_keys or set()
    items = []
    queries = ['китайский язык', 'переводчик китайского', 'менеджер ВЭД Китай']
    for q in rotated_donors(queries):
        for suffix in ('&sort=date', ''):
            url = 'https://www.rabota.ru/vacancy/?query=' + urllib.parse.quote(q) + suffix
            try:
                search_html = _http_get_text(url, timeout=12)
                links = list(dict.fromkeys(re.findall(r'href="(/vacancy/(\d+)/[^"?]*)', search_html)))
                for rel_path, vac_id in links[:6]:
                    if vac_id in seen_ids or f'rabota_{vac_id}' in seen_keys:
                        continue
                    seen_ids.add(vac_id)
                    detail_url = f'https://www.rabota.ru/vacancy/{vac_id}/'
                    dh = _http_get_text(detail_url, timeout=10)
                    dp = re.search(r'itemprop="datePosted"\s+content="([^"]+)"', dh)
                    if not dp:
                        continue
                    try:
                        pub_dt = datetime.fromisoformat(dp.group(1).replace('Z', '+00:00'))
                    except Exception:
                        continue
                    if (now - pub_dt.astimezone(timezone.utc)).total_seconds() / 3600 > MAX_POST_AGE_HOURS:
                        continue

                    ttl_m = re.search(r'<h1[^>]*>(.*?)</h1>', dh, re.S)
                    title = _strip_html(ttl_m.group(1)) if ttl_m else ''
                    meta_m = re.search(r'<meta[^>]+name="description"[^>]+content="([^"]+)"', dh)
                    meta_desc = html.unescape(meta_m.group(1)).strip() if meta_m else ''
                    desc_txt = ''
                    m_desc = re.search(r'description:"((?:[^"\\]|\\.)+)"', dh)
                    if m_desc:
                        try:
                            desc_txt = _strip_html(json.loads('"' + m_desc.group(1) + '"'))
                        except Exception:
                            desc_txt = ''
                    sal_m = re.search(r'salary:\{(?:from:(\d+))?[^}]*?(?:to:(\d+))?[^}]*?\}', dh)
                    sal_str = ''
                    if sal_m and (sal_m.group(1) or sal_m.group(2)):
                        f_s, t_s = sal_m.group(1), sal_m.group(2)
                        sal_str = f"{f_s or ''}–{t_s or ''} ₽".strip('–')

                    raw_text = (
                        f"Вакансия: {title}\n"
                        f"Зарплата: {sal_str or 'см. описание'}\n"
                        f"{meta_desc}\n\n"
                        f"{desc_txt[:1600]}\n\n"
                        f"Откликнуться напрямую: {detail_url}"
                    )
                    items.append({
                        'key': f'rabota_{vac_id}', 'pub_dt': pub_dt,
                        'raw_text': raw_text, 'source': 'Rabota.ru'
                    })
            except Exception as e:
                print(f"[Rabota.ru Error] q={q}: {e}")
    return items


def fetch_careerist_vacancies(seen_keys: set = None) -> list:
    """Fetches fresh Chinese/VED vacancies from Careerist.ru via JobPosting JSON-LD."""
    now = datetime.now(timezone.utc)
    seen_ids = set()
    seen_keys = seen_keys or set()
    items = []
    for q in rotated_donors(['китайский', 'ВЭД китай', 'переводчик китайского']):
        url = 'https://careerist.ru/vakansii/?q=' + urllib.parse.quote(q)
        try:
            ch = _http_get_text(url, timeout=12)
            links = list(dict.fromkeys(re.findall(r'href="(https://careerist\.ru/vakansii/[^"]+-(\d+)\.html)"', ch)))
            # Prioritize URLs whose slug explicitly references China/translation/VED
            links.sort(key=lambda x: any(k in x[0].lower() for k in ('kitay', 'china', 'ved', 'perevod', 'prepod')), reverse=True)
            for vurl, vid in links[:5]:
                if vid in seen_ids or f'careerist_{vid}' in seen_keys:
                    continue
                seen_ids.add(vid)
                dh = _http_get_text(vurl, timeout=10)
                for blk in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', dh, re.S | re.I):
                    if 'JobPosting' not in blk:
                        continue
                    try:
                        obj = json.loads(blk)
                    except Exception:
                        continue
                    dp_str = str(obj.get('datePosted', '')).strip()
                    if not dp_str:
                        continue
                    try:
                        pub_dt = datetime.fromisoformat(dp_str.replace('Z', '+00:00'))
                        if pub_dt.tzinfo is None:
                            pub_dt = pub_dt.replace(tzinfo=timezone.utc)
                    except Exception:
                        continue
                    if (now - pub_dt.astimezone(timezone.utc)).total_seconds() / 3600 > MAX_POST_AGE_HOURS + 24:
                        continue

                    title = html.unescape(str(obj.get('title', ''))).strip()
                    comp = html.unescape(str(obj.get('hiringOrganization', {}).get('name', ''))).strip()
                    desc = _strip_html(str(obj.get('description', '')))
                    raw_text = (
                        f"Вакансия: {title}\n"
                        f"Компания: {comp}\n\n"
                        f"{desc[:1800]}\n\n"
                        f"Откликнуться напрямую: {vurl}"
                    )
                    items.append({
                        'key': f'careerist_{vid}', 'pub_dt': pub_dt,
                        'raw_text': raw_text, 'source': 'Careerist.ru'
                    })
                    break
        except Exception as e:
            print(f"[Careerist Error] q={q}: {e}")
    return items


def fetch_trudvsem_vacancies() -> list:
    """Fetches fresh vacancies from Russian official open API opendata.trudvsem.ru."""
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=3)).strftime('%Y-%m-%dT%H:%M:%SZ')
    seen_ids = set()
    items = []
    for q in rotated_donors(['китайский', 'переводчик', 'ВЭД']):
        url = f'https://opendata.trudvsem.ru/api/v1/vacancies?text={urllib.parse.quote(q)}&modifiedFrom={urllib.parse.quote(since)}&limit=20'
        try:
            data = json.loads(_http_get_text(url, timeout=12, retries=1))
            for entry in data.get('results', {}).get('vacancies', []):
                vac = entry.get('vacancy', {})
                vid = str(vac.get('id', '')).strip()
                if not vid or vid in seen_ids:
                    continue
                seen_ids.add(vid)
                dt_str = vac.get('creation-date') or vac.get('modify-date') or ''
                try:
                    pub_dt = datetime.fromisoformat(dt_str[:10]).replace(tzinfo=timezone.utc)
                except Exception:
                    continue
                if (now - pub_dt).total_seconds() / 3600 > MAX_POST_AGE_HOURS + 24:
                    continue

                title = vac.get('job-name', '')
                comp = vac.get('company', {}).get('name', '')
                reg = vac.get('region', {}).get('name', '')
                s_min, s_max = vac.get('salary_min'), vac.get('salary_max')
                sal = f"{s_min}–{s_max} ₽" if s_min and s_max else (f"от {s_min} ₽" if s_min else "По договоренности")
                duty = _strip_html(vac.get('duty', ''))
                req_txt = _strip_html(str(vac.get('requirement', {}).get('education', '') or ''))
                vurl = f"https://trudvsem.ru/vacancy/card/{vac.get('company', {}).get('companycode', '')}/{vid}" if vac.get('company', {}).get('companycode') else f"https://trudvsem.ru/vacancy/card/{vid}"
                raw_text = (
                    f"Вакансия: {title}\n"
                    f"Компания: {comp}\n"
                    f"Регион: {reg}\n"
                    f"Зарплата: {sal}\n\n"
                    f"Обязанности: {duty[:1400]}\n"
                    f"Требования: {req_txt[:400]}\n\n"
                    f"Откликнуться напрямую: {vurl}"
                )
                items.append({
                    'key': f'trudvsem_{vid}', 'pub_dt': pub_dt,
                    'raw_text': raw_text, 'source': 'Работа России (trudvsem.ru)'
                })
        except Exception as e:
            print(f"[Trudvsem Error] q={q}: {e}")
    return items


def fetch_kwork_projects() -> list:
    """Fetches fresh freelance orders (translation/tutoring/China sourcing) from Kwork.ru."""
    now = datetime.now(timezone.utc)
    seen_ids = set()
    items = []
    for kw in rotated_donors(['китайский', 'перевод китайский', 'китай']):
        url = 'https://kwork.ru/projects?keyword=' + urllib.parse.quote(kw)
        try:
            kh = _http_get_text(url, timeout=12)
            m = re.search(r'window\.stateData\s*=\s*(\{.*?\});', kh, re.S)
            if not m:
                continue
            wants = json.loads(m.group(1)).get('wantsListData', {}).get('wants', [])
            for w in wants:
                wid = str(w.get('id', '')).strip()
                if not wid or wid in seen_ids:
                    continue
                seen_ids.add(wid)
                dc = w.get('date_create') or ''
                try:
                    # Kwork date_create is Europe/Moscow (UTC+3)
                    pub_dt = datetime.strptime(dc[:19], '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone(timedelta(hours=3)))
                except Exception:
                    continue
                if (now - pub_dt.astimezone(timezone.utc)).total_seconds() / 3600 > MAX_POST_AGE_HOURS:
                    continue
                title = html.unescape(str(w.get('name', ''))).strip()
                if any(b in title.lower() for b in ('лендинг', 'tilda', 'верстк', 'логотип', 'дизайн сайта', 'создать сайт')):
                    continue
                desc = _strip_html(str(w.get('description', '')))
                price = w.get('priceLimit')
                price_str = f"до {int(float(price)):,} ₽".replace(',', ' ') if price else "По договоренности"
                kurl = f"https://kwork.ru/projects/{wid}"
                raw_text = (
                    f"Заказ / проект (удаленно): {title}\n"
                    f"Бюджет: {price_str}\n\n"
                    f"{desc[:1500]}\n\n"
                    f"Откликнуться на Kwork: {kurl}"
                )
                items.append({
                    'key': f'kwork_{wid}', 'pub_dt': pub_dt,
                    'raw_text': raw_text, 'source': 'Kwork.ru'
                })
        except Exception as e:
            print(f"[Kwork Error] kw={kw}: {e}")
    return items


def fetch_habr_career_vacancies() -> list:
    """Fetches fresh vacancies from official Habr Career RSS."""
    now = datetime.now(timezone.utc)
    seen_ids = set()
    items = []
    for q in rotated_donors(['Китай', 'ВЭД', 'китайский', 'переводчик']):
        url = 'https://career.habr.com/vacancies/rss?q=' + urllib.parse.quote(q)
        try:
            root = ET.fromstring(_http_get_text(url, timeout=10).encode('utf-8'))
            for it in root.findall('./channel/item'):
                title = html.unescape((it.findtext('title') or '').strip())
                link = (it.findtext('link') or '').strip().split('?')[0]
                pub_str = (it.findtext('pubDate') or '').strip()
                desc = _strip_html(it.findtext('description') or '')
                if not link or not title:
                    continue
                vid = link.rstrip('/').rsplit('/', 1)[-1]
                if vid in seen_ids:
                    continue
                seen_ids.add(vid)
                pub_dt = None
                if pub_str:
                    try:
                        pub_dt = parsedate_to_datetime(pub_str)
                        if pub_dt.tzinfo is None:
                            pub_dt = pub_dt.replace(tzinfo=timezone.utc)
                    except Exception:
                        pub_dt = None
                if pub_dt and (now - pub_dt.astimezone(timezone.utc)).total_seconds() / 3600 > MAX_POST_AGE_HOURS:
                    continue
                raw_text = (
                    f"Вакансия: {title}\n\n"
                    f"{desc[:1700]}\n\n"
                    f"Откликнуться напрямую: {link}"
                )
                items.append({
                    'key': f'habr_{vid}', 'pub_dt': pub_dt,
                    'raw_text': raw_text, 'source': 'Habr Career'
                })
        except Exception as e:
            print(f"[Habr Career Error] q={q}: {e}")
    return items


async def process_external_portals_chinese(client: TelegramClient, target_channel_id: int, history: dict, max_posts: int = 1) -> int:
    """Rotates through active non-HH job boards & exchanges (Careerist, Kwork, Habr; Rabota/Trudvsem blocked on US runner IPs)."""
    if not target_channel_id:
        return 0
    history_list = history.setdefault('chinese', [])
    seen_keys = set(history_list)
    fetchers = [
        lambda: fetch_careerist_vacancies(seen_keys),
        fetch_kwork_projects,
        fetch_habr_career_vacancies,
    ]
    published_count = 0
    now = datetime.now(timezone.utc)

    for fetcher in rotated_donors(fetchers):
        if published_count >= max_posts:
            break
        fetched_items = await asyncio.to_thread(fetcher)
        for item in fetched_items:
            if item['key'] in history_list:
                continue
            age_hours = 0.0
            if item.get('pub_dt'):
                age_hours = max(0.0, (now - item['pub_dt'].astimezone(timezone.utc)).total_seconds() / 3600)
            ok = await _evaluate_and_publish(
                client, target_channel_id, 'chinese', history,
                item['key'], item['raw_text'], age_hours, item['source']
            )
            if ok:
                published_count += 1
                if published_count >= max_posts:
                    break
    return published_count


# ==================== HEADHUNTER OFFICIAL RSS + JSON-LD PARSER ====================

def fetch_hh_rss_vacancies(params: dict) -> list:
    """Fetches fresh vacancies from official HeadHunter RSS 2.0 XML feed."""
    url = 'https://hh.ru/search/vacancy/rss?' + urllib.parse.urlencode(params)
    items_out = []
    try:
        req = urllib.request.Request(url, headers=HH_BROWSER_HEADERS)
        with urllib.request.urlopen(req, timeout=8) as resp:
            root = ET.fromstring(resp.read())
            for it in root.findall('./channel/item'):
                title = html.unescape((it.findtext('title') or '').strip())
                link = (it.findtext('link') or '').strip().split('?')[0]
                pub_str = (it.findtext('pubDate') or '').strip()
                raw_desc = it.findtext('description') or ''
                summary = re.sub(r'<[^>]+>', ' ', html.unescape(raw_desc))
                summary = re.sub(r'\s+', ' ', summary).strip()

                m_id = re.search(r'/vacancy/(\d+)', link)
                if not m_id or not title:
                    continue
                vac_id = m_id.group(1)

                pub_dt = None
                if pub_str:
                    try:
                        pub_dt = datetime.fromisoformat(pub_str.replace('Z', '+00:00'))
                    except Exception:
                        pub_dt = None

                items_out.append({
                    'id': vac_id,
                    'title': title,
                    'link': link,
                    'pub_dt': pub_dt,
                    'summary': summary
                })
    except Exception as e:
        print(f"[HH RSS Error] params={params}: {e}")
    return items_out


def fetch_hh_vacancy_detail(url: str) -> dict:
    """Extracts structured JobPosting JSON-LD details from an HH.ru vacancy page."""
    try:
        req = urllib.request.Request(url, headers=HH_BROWSER_HEADERS)
        with urllib.request.urlopen(req, timeout=8) as resp:
            page = resp.read().decode('utf-8', errors='replace')
            blocks = re.findall(r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S | re.I)
            for b in blocks:
                if 'JobPosting' in b:
                    obj = json.loads(b)
                    desc_txt = _strip_html(obj.get('description', ''))
                    company = html.unescape(obj.get('hiringOrganization', {}).get('name', '')).strip()
                    return {'company': company, 'description': desc_txt}
    except Exception as e:
        print(f"[HH Detail Error] {url}: {e}")
    return {}


async def process_hh_rss_donors(client: TelegramClient, feeds: list, target_channel_id: int, channel_type: str, history: dict, max_posts: int = 1) -> int:
    """Processes official HeadHunter RSS feeds + full JSON-LD descriptions for high-quality vacancies."""
    if not target_channel_id or not feeds:
        return 0

    published_count = 0
    history_list = history.setdefault(channel_type, [])
    now = datetime.now(timezone.utc)

    for feed_params in rotated_donors(feeds):
        if published_count >= max_posts:
            break
        items = await asyncio.to_thread(fetch_hh_rss_vacancies, feed_params)
        for item in items:
            age_hours = 0.0
            if item['pub_dt']:
                age_hours = (now - item['pub_dt'].astimezone(timezone.utc)).total_seconds() / 3600
                if age_hours > MAX_POST_AGE_HOURS:
                    continue

            msg_key = f"hh_{item['id']}"
            if msg_key in history_list:
                continue

            quick_text = f"{item['title']}\n{item['summary']}"
            bad, _ = is_forbidden_or_spam(quick_text, channel_type)
            if bad:
                history_list.append(msg_key)
                continue

            detail = await asyncio.to_thread(fetch_hh_vacancy_detail, item['link'])
            full_desc = detail.get('description', '')
            if len(full_desc) < 80:
                continue

            company = detail.get('company', '')
            raw_text = (
                f"Вакансия: {item['title']}\n"
                f"Компания: {company}\n"
                f"{item['summary']}\n\n"
                f"Подробности:\n{full_desc[:1900]}\n\n"
                f"Откликнуться напрямую: {item['link']}"
            )

            ok = await _evaluate_and_publish(
                client, target_channel_id, channel_type, history,
                msg_key, raw_text, age_hours, "HH.ru"
            )
            if ok:
                published_count += 1
                if published_count >= max_posts:
                    break

    return published_count


async def run_autoposter():
    print("=" * 68)
    print("🤖 Запуск Автопостера v3.1 (30 TG + 32 VK + VK Search + 3 Портала + HH Fallback, Fast Parallel)")
    print(f"⏰ Время: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 68)

    if not SESSION_STRING:
        print("❌ ERROR: TG_SESSION is not set! Please provide TG_SESSION string.")
        return

    history = load_history()
    slot_idx = int(time.time() // 1800)
    slot_even = (slot_idx % 2 == 0)

    async with TelegramClient(StringSession(SESSION_STRING), API_ID, API_HASH) as client:
        # 1. Chinese vacancies: 3-way rotation across TG (30) / VK (32 + Global Search) / External Portals (5)
        #    HeadHunter RSS is strictly rate-limited fallback (<= 1 post per 3 hours, only if all other sources return 0)
        print("\n🇨🇳 Обработка канала 'Китаисты | Вакансии, ВЭД и Переводы'...")
        ch_lanes = [
            ("Telegram (30 каналов)", lambda: process_telegram_donors(client, TG_CHINESE_DONORS, CHANNEL_CHINESE_ID, 'chinese', history, max_posts=1)),
            ("ВКонтакте (32 группы + поиск)", lambda: _run_vk_chinese_lane(client, history)),
            ("Порталы (Careerist, Kwork, Habr)", lambda: process_external_portals_chinese(client, CHANNEL_CHINESE_ID, history, max_posts=1)),
        ]
        rot = slot_idx % len(ch_lanes)
        ordered_lanes = ch_lanes[rot:] + ch_lanes[:rot]
        pub = 0
        for lane_name, lane_fn in ordered_lanes:
            print(f"  🔎 Источник: {lane_name}...")
            pub = await lane_fn()
            if pub >= 1:
                break

        if pub < 1:
            last_hh_ts = history.get('meta', {}).get('last_chinese_hh_ts', 0)
            elapsed = time.time() - last_hh_ts
            if elapsed >= HH_FALLBACK_COOLDOWN_SECONDS:
                print("  ℹ️ Другие источники не дали новых постов, проверяем HH.ru (fallback)...")
                pub = await process_hh_rss_donors(client, HH_RSS_FEEDS['chinese'], CHANNEL_CHINESE_ID, 'chinese', history, max_posts=1)
                if pub >= 1:
                    history.setdefault('meta', {})['last_chinese_hh_ts'] = int(time.time())
            else:
                wait_min = int((HH_FALLBACK_COOLDOWN_SECONDS - elapsed) // 60)
                print(f"  ⏳ HH.ru на кулдауне еще {wait_min} мин (ограничение спама hh.ru).")

        # 2. Civilian Lugansk jobs: TG (17 channels) + VK (8 groups) + HeadHunter RSS (Lugansk + LNR)
        print("\n🏢 Обработка канала 'Работа Луганск | Вакансии ЛНР'...")
        if slot_even:
            pub = await process_telegram_donors(client, TG_LUGANSK_DONORS, CHANNEL_LUGANSK_ID, 'lugansk', history, max_posts=1)
            if pub < 1:
                print("  ℹ️ Проверяем сообщества ВКонтакте...")
                pub = await process_vk_donors(client, VK_LUGANSK_DONORS, CHANNEL_LUGANSK_ID, 'lugansk', history, max_posts=1)
            if pub < 1:
                print("  ℹ️ Проверяем HeadHunter Луганск/ЛНР...")
                await process_hh_rss_donors(client, HH_RSS_FEEDS['lugansk'], CHANNEL_LUGANSK_ID, 'lugansk', history, max_posts=1)
        else:
            pub = await process_vk_donors(client, VK_LUGANSK_DONORS, CHANNEL_LUGANSK_ID, 'lugansk', history, max_posts=1)
            if pub < 1:
                pub = await process_hh_rss_donors(client, HH_RSS_FEEDS['lugansk'], CHANNEL_LUGANSK_ID, 'lugansk', history, max_posts=1)
            if pub < 1:
                await process_telegram_donors(client, TG_LUGANSK_DONORS, CHANNEL_LUGANSK_ID, 'lugansk', history, max_posts=1)

        # 3. Lugansk Real Estate: VK primary (9 giant photo groups) -> TG fallback (20 channels with photos)
        print("\n🏠 Обработка канала 'Недвижимость Луганск | Аренда и Продажа'...")
        pub = await process_vk_donors(client, VK_REALESTATE_DONORS, CHANNEL_REALESTATE_ID, 'realestate', history, max_posts=1)
        if pub < 1:
            print("  ℹ️ ВКонтакте не дал новых объектов с фото, проверяем Telegram (20 каналов)...")
            await process_telegram_donors(client, TG_REALESTATE_DONORS, CHANNEL_REALESTATE_ID, 'realestate', history, max_posts=1)

    # Always persist history (including rejected spam/duplicates so Gemini isn't wasted next cycle!)
    save_history(history)
    print("\n✅ Цикл Автопостера v3.1 завершен успешно!")


async def _run_vk_chinese_lane(client: TelegramClient, history: dict) -> int:
    pub = await process_vk_donors(client, VK_CHINESE_DONORS, CHANNEL_CHINESE_ID, 'chinese', history, max_posts=1)
    if pub < 1:
        pub = await process_vk_search_donors(client, VK_CHINESE_SEARCH_QUERIES, CHANNEL_CHINESE_ID, 'chinese', history, max_posts=1)
    return pub


if __name__ == '__main__':
    asyncio.run(run_autoposter())
