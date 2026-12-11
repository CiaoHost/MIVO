"""
MIVO - chat con account veri (email + password), amici e database
==================================================================
- Registrazione e accesso con email e password (hashate, mai in chiaro)
- Amici: cerca per email o nome utente, richieste, accetta/rifiuta
- Chat privata 1-a-1 con ogni amico, messaggi e file salvati nel database
- File di qualsiasi tipo, fino a 50 MB l'uno
- Codice di recupero mostrato alla registrazione per reimpostare la password

Database INTEGRATO, zero configurazione: al primo avvio MIVO crea
da solo il database SQLite (file mivo.db accanto all'app) con le
tabelle utenti, amicizie e messaggi. Niente account esterni,
niente chiavi, niente da comprare o impostare.
(Facoltativo, solo per chi vuole: se nei Secrets c'e' DATABASE_URL
usa quel Postgres esterno invece del database integrato.)

Istruzioni in LEGGIMI-STREAMLIT.txt
"""

import base64
import hashlib
import hmac
import html
import os
import re
import secrets
import sqlite3
import string
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

try:
    from zoneinfo import ZoneInfo

    CHAT_TZ = ZoneInfo("Europe/Rome")
except Exception:
    CHAT_TZ = None

import streamlit as st

MAX_FILE_SIZE = 50 * 1024 * 1024
MAX_MESSAGES = 200
PRESENCE_TIMEOUT = 20
REFRESH_SECONDS = 2
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 30
BASE_DIR = Path(__file__).resolve().parent
try:
    _ST_VERSION = tuple(int(x) for x in st.__version__.split(".")[:2])
except Exception:
    _ST_VERSION = (0, 0)
_LAZY_DOWNLOAD = _ST_VERSION >= (1, 45)

LOGO_PATH = BASE_DIR / "logo_mivo.png"
st.set_page_config(page_title="MIVO",
                   page_icon=str(LOGO_PATH) if LOGO_PATH.exists() else "💬",
                   layout="wide", initial_sidebar_state="expanded")


@st.cache_data(show_spinner=False)
def logo_data_uri():
    """Logo dal file logo_mivo.png accanto all'app (nella repository)."""
    try:
        if LOGO_PATH.exists():
            return ("data:image/png;base64,"
                    + base64.b64encode(LOGO_PATH.read_bytes()).decode())
    except OSError:
        pass
    return ""


def md_html(markup):
    """HTML senza indentazione iniziale: altrimenti Markdown lo mostra
    come blocco di codice invece di applicarlo (bug visto su Windows)."""
    st.markdown(re.sub(r"^[ \t]+", "", markup, flags=re.MULTILINE),
                unsafe_allow_html=True)

def inject_css(theme="light"):

    if theme == "dark":
        palette = """
        --app-bg: radial-gradient(1000px 560px at 12% -12%, rgba(83,140,255,.30), transparent 60%),
                  radial-gradient(900px 540px at 108% -4%, rgba(150,90,255,.26), transparent 55%),
                  radial-gradient(700px 500px at 50% 115%, rgba(0,210,190,.14), transparent 60%),
                  linear-gradient(180deg, #0a0f22 0%, #070a16 55%, #05070f 100%);
        --surface: #141a30; --surface-glass: rgba(19,25,46,.86);
        --text: #eef2ff; --heading: #ffffff; --muted: #9fb0d8;
        --border: rgba(120,170,255,.20); --shadow: 0 18px 44px rgba(0,0,0,.5);
        --input-bg: #0d1326; --input-border: #2a3a66;
        --accent-soft: #1b2a52; --accent-text: #bfe3ff; --pill-text: #8ff0c8;
        """
    else:
        palette = """
        --app-bg: radial-gradient(900px 500px at 15% -10%, rgba(108,76,241,.20), transparent 60%),
                  radial-gradient(800px 500px at 110% 0%, rgba(0,199,160,.18), transparent 55%),
                  linear-gradient(180deg, #f6f4fc 0%, #eef3f6 100%);
        --surface: #ffffff; --surface-glass: rgba(255,255,255,.9);
        --text: #1c1830; --heading: #241b4d; --muted: #6b6685;
        --border: rgba(108,76,241,.15); --shadow: 0 20px 48px rgba(36,27,77,.13);
        --input-bg: #fbfaff; --input-border: #ddd7f2;
        --accent-soft: #efeaff; --accent-text: #3b2a86; --pill-text: #14532d;
        """
    md_html(
        "<style>:root {" + palette + "}</style>"
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

        html, body, [class*="css"] { font-family: 'Inter', system-ui, sans-serif; }
        [data-testid="stHeader"], [data-testid="stToolbar"],
        [data-testid="stDecoration"], footer,
        [data-testid="stSidebarCollapsedControl"] { color: var(--heading); }
        .stApp { background: var(--app-bg); background-size: 160% 160%;
                 animation: mivoBg 16s ease-in-out infinite alternate; color: var(--text); }
        .block-container { max-width: 880px; padding-top: 1.1rem; padding-bottom: 5rem; }

        .mivo-hero { text-align: center; padding: 2.2rem 1rem .6rem; }
        .mivo-logo {
            width: 76px; height: 76px; margin: 0 auto 14px; border-radius: 24px;
            display: flex; align-items: center; justify-content: center;
            font-size: 40px; font-weight: 800; color: #fff;
            background: linear-gradient(135deg, #6c4cf1 0%, #00c7a0 115%);
            box-shadow: 0 18px 38px rgba(108,76,241,.38);
            transform: rotate(-4deg);
        }
        .mivo-title {
            font-size: 54px; font-weight: 800; letter-spacing: .14em; line-height: 1;
            background: linear-gradient(90deg, #6c4cf1, #00a887, #6c4cf1);
            -webkit-background-clip: text; background-clip: text; color: transparent;
            margin-left: .14em;
        }
        .mivo-tagline { color: var(--muted); font-size: 16px; margin-top: 10px; }

        .mivo-topbar {
            display: flex; align-items: center; gap: 12px;
            background: var(--surface-glass); backdrop-filter: blur(10px);
            border: 1px solid var(--border); border-radius: 20px;
            padding: 12px 16px; box-shadow: var(--shadow);
        }
        .mivo-topbar .mark {
            width: 44px; height: 44px; flex: 0 0 44px; border-radius: 14px;
            display: flex; align-items: center; justify-content: center;
            font-size: 23px; font-weight: 800; color: #fff;
            background: linear-gradient(135deg, #6c4cf1, #00c7a0 120%);
        }
        .mivo-topbar .name { font-size: 22px; font-weight: 800; letter-spacing: .12em; color: var(--heading); }
        .mivo-topbar .sub { font-size: 13px; color: var(--muted); }

        .mivo-online { display: flex; flex-wrap: wrap; gap: 6px; margin: 12px 2px 4px; }
        .mivo-pill {
            display: inline-flex; align-items: center; gap: 6px;
            background: var(--surface); border: 1px solid rgba(0,168,135,.35); color: var(--pill-text);
            border-radius: 999px; padding: 3px 11px; font-size: 13px; font-weight: 600;
            box-shadow: 0 3px 10px rgba(36,27,77,.05);
        }
        .mivo-pill .dot { width: 8px; height: 8px; border-radius: 50%; background: #00c853; }
        .mivo-pill.me { background: var(--accent-soft); border-color: rgba(108,76,241,.4); color: var(--accent-text); }

        .mivo-row { display: flex; margin: 5px 0; }
        .mivo-row.mine { justify-content: flex-end; }
        .mivo-row.theirs { justify-content: flex-start; }
        .mivo-bubble {
            max-width: 82%; padding: 9px 13px 7px; border-radius: 19px;
            font-size: 15.5px; line-height: 1.42; word-wrap: break-word;
            box-shadow: 0 4px 14px rgba(36,27,77,.07);
        }
        .mivo-row.theirs .mivo-bubble {
            background: var(--surface); color: var(--text); border-bottom-left-radius: 6px;
        }
        .mivo-row.mine .mivo-bubble {
            background: linear-gradient(135deg, #2f7bff, #7b5cff 70%, #9a5cff);
            color: #fff; border-bottom-right-radius: 6px;
        }
        .mivo-who { font-size: 12.5px; font-weight: 700; color: #6c4cf1; margin-bottom: 2px; }
        .mivo-when { font-size: 11px; opacity: .62; text-align: right; margin-top: 3px; }
        .mivo-system { text-align: center; margin: 10px 0; }
        .mivo-system span {
            background: var(--surface-glass); color: var(--muted); font-size: 12.5px;
            border-radius: 999px; padding: 4px 13px;
            box-shadow: 0 3px 10px rgba(36,27,77,.05);
        }
        .mivo-bubble a { color: inherit; text-decoration: underline; font-weight: 600; word-break: break-all; }
        .mivo-invite {
            background: var(--surface-glass); border: 1px solid var(--border);
            border-radius: 24px; padding: 1.2rem 1.3rem .6rem; margin: 12px 0 4px;
            box-shadow: var(--shadow);
        }
        .mivo-invite h3 { margin: 0 0 12px; color: var(--heading); font-size: 19px; }
        .mivo-step { display: flex; gap: 12px; margin: 11px 0; align-items: flex-start; }
        .mivo-step .num {
            width: 27px; height: 27px; flex: 0 0 27px; border-radius: 50%;
            display: flex; align-items: center; justify-content: center;
            background: linear-gradient(135deg, #6c4cf1, #00a887);
            color: #fff; font-weight: 800; font-size: 14px; margin-top: 1px;
        }
        .mivo-step .txt { color: var(--text); font-size: 15px; line-height: 1.45; }
        .mivo-empty { text-align: center; color: var(--muted); padding: 3rem 1rem; font-size: 15px; }

        [data-testid="stForm"] {
            background: var(--surface-glass); border: 1px solid var(--border);
            border-radius: 26px; padding: 1.6rem 1.6rem 1.2rem;
            box-shadow: var(--shadow);
        }
        .stTextInput input {
            border-radius: 14px !important; border: 1.5px solid var(--input-border) !important;
            padding: .72rem .95rem !important; font-size: 16px !important;
            background: var(--input-bg) !important; color: var(--text) !important;
        }
        .stTextInput input:focus {
            border-color: #6c4cf1 !important;
            box-shadow: 0 0 0 3px rgba(108,76,241,.18) !important;
        }
        .stButton > button, [data-testid="stFormSubmitButton"] > button {
            border-radius: 999px !important; font-weight: 700 !important;
            border: none !important; padding: .62rem 1.3rem !important;
            transition: transform .12s ease, box-shadow .12s ease;
        }
        .stButton > button[kind="primary"],
        [data-testid="stFormSubmitButton"] > button[kind="primary"] {
            background: linear-gradient(90deg, #6c4cf1, #00a887) !important;
            color: #fff !important; box-shadow: 0 10px 24px rgba(108,76,241,.32);
        }
        .stButton > button:hover, [data-testid="stFormSubmitButton"] > button:hover {
            transform: translateY(-1px);
        }
        [data-testid="stDownloadButton"] > button {
            background: var(--accent-soft) !important; color: var(--accent-text) !important;
            border: 1px solid rgba(108,76,241,.3) !important;
            border-radius: 999px !important; font-weight: 600 !important;
        }
        [data-testid="stExpander"] {
            background: var(--surface-glass); border-radius: 18px !important;
            border: 1px solid var(--border) !important;
        }
        [data-testid="stChatInput"] {
            border-radius: 999px !important; border: 1.5px solid var(--input-border) !important;
            box-shadow: 0 14px 34px rgba(36,27,77,.13) !important;
            background: var(--surface) !important;
        }
        [data-testid="stChatInput"] textarea { font-size: 16px !important; color: var(--text) !important; }
        [data-testid="stFileUploaderDropzone"] {
            border-radius: 16px !important; border: 1.5px dashed var(--input-border) !important;
            background: var(--input-bg) !important; color: var(--text) !important;
        }

        [data-testid="stTabs"] [data-baseweb="tab-list"] {
            gap: 8px; background: var(--surface-glass); border-radius: 999px;
            padding: 5px; box-shadow: 0 8px 22px rgba(36,27,77,.07);
        }
        [data-testid="stTabs"] [data-baseweb="tab"] {
            border-radius: 999px; padding: 8px 18px; font-weight: 700; color: var(--muted);
        }
        [data-testid="stTabs"] [aria-selected="true"] {
            background: linear-gradient(90deg, #6c4cf1, #00a887); color: #fff !important;
        }
        .mivo-friend {
            display: flex; align-items: center; gap: 12px;
            background: var(--surface-glass); border: 1px solid var(--border);
            border-radius: 18px; padding: 11px 15px; margin: 8px 0;
            box-shadow: 0 6px 18px rgba(36,27,77,.05);
        }
        .mivo-avatar {
            width: 42px; height: 42px; flex: 0 0 42px; border-radius: 50%;
            display: flex; align-items: center; justify-content: center;
            font-weight: 800; color: #fff; font-size: 17px;
            background: linear-gradient(135deg, #6c4cf1, #00c7a0 125%);
        }
        .mivo-friend .who { font-weight: 700; color: var(--heading); }
        .mivo-friend .sub { font-size: 12.5px; color: var(--muted); }
        .mivo-badge {
            background: #ff4757; color: #fff; border-radius: 999px;
            font-size: 11.5px; font-weight: 800; padding: 1px 8px; margin-left: 6px;
        }

        /* ---------- Animazioni MIVO ---------- */
        @keyframes mivoBg { from { background-position: 0% 0%; } to { background-position: 100% 60%; } }
        @keyframes mivoFloat {
            0%, 100% { transform: rotate(-4deg) translateY(0); }
            50% { transform: rotate(-1deg) translateY(-9px); }
        }
        @keyframes mivoRing {
            0% { transform: scale(.92); opacity: .75; }
            100% { transform: scale(1.45); opacity: 0; }
        }
        @keyframes mivoGradient {
            0% { background-position: 0% 50%; } 50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        @keyframes mivoFadeUp {
            from { opacity: 0; transform: translateY(18px); }
            to { opacity: 1; transform: translateY(0); }
        }
        @keyframes mivoPulse {
            0% { box-shadow: 0 0 0 0 rgba(0,200,83,.55); }
            100% { box-shadow: 0 0 0 8px rgba(0,200,83,0); }
        }
        .mivo-hero { animation: mivoFadeUp .7s cubic-bezier(.2,.9,.3,1.2) both; }
        .mivo-logo { position: relative; animation: mivoFloat 3.6s ease-in-out infinite; }
        .mivo-logo::after {
            content: ""; position: absolute; inset: 0; border-radius: 24px;
            border: 2px solid rgba(108,76,241,.55); animation: mivoRing 2.2s ease-out infinite;
        }
        .mivo-title {
            background-size: 220% auto;
            animation: mivoGradient 5s ease-in-out infinite;
        }
        .mivo-features { display: flex; justify-content: center; flex-wrap: wrap; gap: 8px; margin: 16px 0 4px; }
        .mivo-feature {
            background: var(--surface-glass); border: 1px solid var(--border);
            color: var(--text); border-radius: 999px; padding: 6px 14px;
            font-size: 13.5px; font-weight: 600; box-shadow: var(--shadow);
            animation: mivoFadeUp .7s ease both;
        }
        .mivo-feature:nth-child(2) { animation-delay: .12s; }
        .mivo-feature:nth-child(3) { animation-delay: .24s; }
        [data-testid="stForm"] { animation: mivoFadeUp .65s .08s cubic-bezier(.2,.9,.3,1.15) both; }
        .mivo-topbar { animation: mivoFadeUp .55s ease both; }
        .mivo-invite { animation: mivoFadeUp .5s cubic-bezier(.2,.9,.3,1.15) both; }
        .mivo-friend { animation: mivoFadeUp .45s ease both; transition: transform .16s ease, box-shadow .16s ease; }
        .mivo-friend:hover { transform: translateY(-2px) scale(1.005); }
        .mivo-pill .dot { animation: mivoPulse 1.6s ease-out infinite; }
        .mivo-bubble { transition: transform .15s ease, box-shadow .15s ease; }
        .mivo-bubble:hover { transform: translateY(-1px); }
        .stButton > button:active, [data-testid="stFormSubmitButton"] > button:active {
            transform: scale(.97);
        }
        .stButton > button[kind="primary"],
        [data-testid="stFormSubmitButton"] > button[kind="primary"] {
            background-size: 180% auto !important;
            animation: mivoGradient 4s ease-in-out infinite;
        }
        /* Testi nativi Streamlit leggibili anche in tema scuro */
        [data-testid="stWidgetLabel"] p, [data-testid="stMarkdownContainer"] p,
        [data-testid="stCaptionContainer"], [data-testid="stExpander"] summary,
        [data-testid="stFileUploader"] label, .stSelectbox label {
            color: var(--text) !important;
        }
        [data-baseweb="select"] > div {
            background: var(--input-bg) !important; color: var(--text) !important;
            border-color: var(--input-border) !important; border-radius: 14px !important;
        }

        .stButton > button {
            background: var(--surface) !important; color: var(--text) !important;
            border: 1px solid var(--border) !important;
        }
        .stButton > button[kind="primary"],
        [data-testid="stFormSubmitButton"] > button {
            background: linear-gradient(90deg, #6c4cf1, #00a887, #6c4cf1) !important;
            background-size: 180% auto !important; color: #fff !important;
            border: none !important;
        }
        [data-testid="stAlert"] {
            background: var(--accent-soft) !important; color: var(--text) !important;
            border-radius: 16px !important;
        }
        [data-testid="stAlert"] p { color: var(--text) !important; }

        /* ---------- Layout PC + telefono ---------- */
        .block-container { max-width: 1080px !important; padding-left: 2rem; padding-right: 2rem; }
        .mivo-bubble { max-width: 62%; }
        .mivo-logo-img { width: 92px; height: 92px; object-fit: contain; border-radius: 26px;
                         animation: mivoFloat 3.6s ease-in-out infinite;
                         filter: drop-shadow(0 16px 30px rgba(108,76,241,.45)); }
        .mivo-mark-img { width: 44px; height: 44px; object-fit: contain; border-radius: 13px; }
        .mivo-avatar img, .mivo-profile-photo { width: 100%; height: 100%; object-fit: cover; border-radius: 50%; }
        .mivo-profile-photo-wrap { width: 52px; height: 52px; margin-left: auto; border-radius: 50%;
            overflow: hidden; border: 2px solid rgba(0,199,160,.65);
            box-shadow: 0 8px 20px rgba(0,0,0,.35); animation: mivoFadeUp .5s ease both; }
        .mivo-ticks { font-size: 12px; font-weight: 800; letter-spacing: -2px; margin-left: 5px; }
        .mivo-ticks.waiting { color: rgba(255,255,255,.55); }
        .mivo-ticks.delivered { color: rgba(255,255,255,.75); }
        .mivo-ticks.read { color: #53e9ff; text-shadow: 0 0 8px rgba(83,233,255,.8); }
        [data-testid="stForm"] { max-width: 560px; margin-left: auto; margin-right: auto; }
        .mivo-hero { padding-top: 1.1rem; }
        @keyframes mivoBubbleIn { from { opacity: 0; transform: translateY(10px) scale(.97); }
                                  to { opacity: 1; transform: translateY(0) scale(1); } }
        .mivo-row:last-of-type .mivo-bubble { animation: mivoBubbleIn .35s cubic-bezier(.2,.9,.3,1.2) both; }
        @media (max-width: 700px) {
            .block-container { padding-left: .7rem; padding-right: .7rem; padding-top: .6rem; }
            .mivo-bubble { max-width: 86%; }
            .mivo-title { font-size: 42px; }
            .mivo-logo-img { width: 76px; height: 76px; }
            [data-testid="stTabs"] [data-baseweb="tab"] { padding: 7px 10px; font-size: 14px; }
            .mivo-topbar .sub { display: none; }
        }
        @media (min-width: 701px) {
            .mivo-hero { padding-top: 2rem; }
            [data-testid="stChatMessage"] { max-width: 900px; }
        }

        /* Widget nativi forzati sul tema MIVO (niente mix chiaro/scuro) */
        [data-testid="stChatInput"], [data-testid="stChatInput"] > div,
        [data-baseweb="textarea"], [data-baseweb="input"],
        [data-testid="stExpander"] details, [data-testid="stFileUploaderDropzone"] {
            background: var(--input-bg) !important; color: var(--text) !important;
            border-color: var(--input-border) !important;
        }
        [data-testid="stChatInput"] textarea::placeholder { color: var(--muted) !important; }
        [data-baseweb="popover"], [data-baseweb="menu"], [role="listbox"] {
            background: var(--surface) !important; color: var(--text) !important;
        }
        [role="option"] { color: var(--text) !important; }
        h1, h2, h3, [data-testid="stHeading"] { color: var(--heading) !important; }
        .mivo-msg-avatar { width: 34px; height: 34px; flex: 0 0 34px; border-radius: 50%;
            overflow: hidden; display: flex; align-items: center; justify-content: center;
            font-weight: 800; font-size: 14px; color: #fff; align-self: flex-end;
            background: linear-gradient(135deg, #6c4cf1, #00c7a0 125%);
            border: 2px solid rgba(0,199,160,.55); }
        .mivo-msg-avatar img { width: 100%; height: 100%; object-fit: cover; }
        .mivo-row { gap: 8px; align-items: flex-end; }

        /* ---------- Rifinitura finale ---------- */
        .block-container { padding-top: .8rem; }
        [data-testid="stVerticalBlock"] { gap: .65rem; }
        [data-testid="stTabs"] { margin-top: .35rem; }
        [data-testid="stTabs"] [data-baseweb="tab-list"] { width: 100%; }
        [data-testid="stTabs"] [data-baseweb="tab"] { flex: 1; justify-content: center; }
        .mivo-topbar { padding: 10px 16px; margin-bottom: .2rem; }
        .mivo-hero { padding-bottom: .2rem; }
        .mivo-features { margin-top: 10px; }
        [data-testid="stExpander"] { border-radius: 16px !important; overflow: hidden; }
        [data-testid="stChatInput"] { border-radius: 18px !important; }
        .stButton > button, [data-testid="stFormSubmitButton"] > button,
        [data-testid="stDownloadButton"] > button { border-radius: 14px !important; }
        img { border-radius: 16px; }
        @media (max-width: 700px) {
            .mivo-topbar { padding: 8px 12px; }
            .mivo-topbar .name { font-size: 17px; }
            [data-testid="stForm"] { padding: 16px !important; }
            .mivo-feature { font-size: 12px; padding: 5px 10px; }
            [data-testid="stTabs"] [data-baseweb="tab"] { font-size: 13px; padding: 7px 4px; }
        }
        @media (min-width: 701px) {
            [data-testid="stForm"] { padding: 26px 30px !important; }
        }

        /* ---------- Desktop chiaro e ordinato ---------- */
        .block-container { max-width: 900px !important; }
        [data-testid="stTabs"] [data-baseweb="tab-list"] {
            display: flex !important; width: 100% !important;
        }
        [data-testid="stTabs"] [data-baseweb="tab"] {
            flex: 1 1 0 !important; justify-content: center !important;
            text-align: center !important;
        }
        .mivo-chat-head {
            display: flex; align-items: center; gap: 12px;
            background: var(--surface-glass); border: 1px solid var(--border);
            border-radius: 18px; padding: 10px 16px; margin: 6px 0 10px;
            box-shadow: var(--shadow); animation: mivoFadeUp .45s ease both;
        }
        .mivo-chat-head .who { font-weight: 800; color: var(--heading); font-size: 17px; }
        .mivo-chat-head .sub { font-size: 12.5px; color: var(--muted); }
        [data-testid="stVerticalBlockBorderWrapper"] {
            background: var(--surface-glass) !important;
            border: 1px solid var(--border) !important; border-radius: 20px !important;
            padding: 14px 16px !important;
        }
        @media (max-width: 700px) {
            .block-container { max-width: 100% !important; }
        }

        /* Navigazione a pillola azzurrina che scorre sulla voce scelta */
        [data-testid="stRadio"] > div {
            display: flex !important; gap: 6px; width: 100%;
            background: var(--surface-glass); border: 1px solid var(--border);
            border-radius: 999px; padding: 5px; box-shadow: var(--shadow);
        }
        [data-testid="stRadio"] label {
            flex: 1 1 0; justify-content: center; text-align: center;
            border-radius: 999px; padding: 9px 6px; cursor: pointer;
            font-weight: 700; color: var(--muted) !important;
            transition: background .45s cubic-bezier(.2,.9,.3,1.2),
                        color .3s ease, transform .3s ease,
                        box-shadow .45s ease;
        }
        [data-testid="stRadio"] label:has(input:checked) {
            background: radial-gradient(120% 160% at 50% 0%,
                        rgba(125,240,255,.55), rgba(83,200,255,.28) 55%,
                        rgba(83,200,255,.12)) !important;
            color: var(--heading) !important;
            box-shadow: 0 6px 22px rgba(83,200,255,.38),
                        inset 0 0 0 1px rgba(160,240,255,.55);
            transform: scale(1.02);
            animation: mivoPillIn .45s cubic-bezier(.2,.9,.3,1.25) both;
        }
        @keyframes mivoPillIn {
            from { transform: scale(.92); filter: brightness(1.35); }
            to { transform: scale(1.02); filter: brightness(1); }
        }
        /* anche Accedi/Registrati con la stessa pillola morbida */
        [data-testid="stTabs"] [aria-selected="true"] {
            background: radial-gradient(120% 160% at 50% 0%,
                        rgba(125,240,255,.5), rgba(83,200,255,.25)) !important;
            color: var(--heading) !important; border-radius: 999px !important;
            box-shadow: 0 6px 20px rgba(83,200,255,.32);
            transition: background .45s ease, box-shadow .45s ease;
        }
        [data-baseweb="tab-highlight"] { display: none !important; }
        [data-baseweb="tab-border"] { display: none !important; }

        /* Pillola piu' stretta e lunga, segue la scritta */
        [data-testid="stRadio"] > div { border-radius: 20px; padding: 4px; }
        [data-testid="stRadio"] label {
            border-radius: 15px; padding: 6px 12px;
        }
        [data-testid="stTabs"] [data-baseweb="tab-list"] {
            border-radius: 20px; padding: 4px; width: fit-content; max-width: 100%;
        }
        [data-testid="stTabs"] [data-baseweb="tab"] {
            border-radius: 15px !important; padding: 6px 30px !important;
            height: auto !important;
        }
        [data-testid="stTabs"] [aria-selected="true"] {
            border-radius: 15px !important;
        }
        @media (max-width: 700px) {
            [data-testid="stTabs"] [data-baseweb="tab"] { padding: 6px 20px !important; }
            [data-testid="stRadio"] label { padding: 6px 6px; }
        }

        /* Accedi / Registrati: stessa pillola stretta e lunga */
        [data-testid="stTabs"] button[role="tab"] {
            border-radius: 15px !important; padding: 6px 34px !important;
            height: auto !important; min-height: 0 !important;
            transition: background .45s cubic-bezier(.2,.9,.3,1.2),
                        box-shadow .45s ease, transform .3s ease !important;
        }
        [data-testid="stTabs"] button[role="tab"][aria-selected="true"] {
            background: radial-gradient(120% 160% at 50% 0%,
                        rgba(125,240,255,.55), rgba(83,200,255,.28) 55%,
                        rgba(83,200,255,.12)) !important;
            color: var(--heading) !important;
            box-shadow: 0 6px 22px rgba(83,200,255,.38),
                        inset 0 0 0 1px rgba(160,240,255,.55) !important;
            animation: mivoPillIn .45s cubic-bezier(.2,.9,.3,1.25) both;
        }
        @media (max-width: 700px) {
            [data-testid="stTabs"] button[role="tab"] { padding: 6px 22px !important; }
        }

        /* niente pallino/linea rossa sotto le schede */
        [data-baseweb="tab-highlight"], [data-baseweb="tab-border"],
        [data-testid="stTabs"] [data-baseweb="tab-highlight"],
        [data-testid="stTabs"] [data-baseweb="tab-border"] {
            display: none !important; background: transparent !important;
            height: 0 !important; opacity: 0 !important;
        }
        [data-testid="stTabs"] button[role="tab"]::after,
        [data-testid="stTabs"] button[role="tab"]::before {
            display: none !important; content: none !important;
        }
        [data-testid="stTabs"] button[role="tab"]:focus,
        [data-testid="stTabs"] button[role="tab"]:focus-visible {
            outline: none !important;
        }

        /* niente pallini radio nella navigazione */
        [data-testid="stRadio"] label input {
            position: absolute !important; opacity: 0 !important;
            width: 0 !important; height: 0 !important; pointer-events: none !important;
        }
        [data-testid="stRadio"] label > div:has(> input) { display: none !important; }

        /* via tutti i pallini radio, rossi e non */
        [data-testid="stRadio"] label svg {
            display: none !important; width: 0 !important; height: 0 !important;
            opacity: 0 !important; visibility: hidden !important;
        }

        /* via i cerchietti radio: solo scritta con emoji */
        [data-testid="stRadio"] label > div:has(input),
        [data-testid="stRadio"] label > div:has(svg) {
            display: none !important; width: 0 !important; height: 0 !important;
            margin: 0 !important; padding: 0 !important;
            opacity: 0 !important; visibility: hidden !important;
        }
        [data-testid="stRadio"] label { gap: 0 !important; }

        /* Navigazione segmentata: pillola azzurrina, niente cerchietti */
        [data-testid="stSegmentedControl"] {
            background: var(--surface-glass); border: 1px solid var(--border);
            border-radius: 20px; padding: 4px; box-shadow: var(--shadow);
            width: 100%;
        }
        [data-testid="stSegmentedControl"] > div {
            display: flex !important; gap: 6px; width: 100%;
        }
        [data-testid="stSegmentedControl"] button {
            flex: 1 1 0; border-radius: 15px !important; border: none !important;
            padding: 6px 12px !important; font-weight: 700 !important;
            color: var(--muted) !important; background: transparent !important;
            transition: background .45s cubic-bezier(.2,.9,.3,1.2),
                        color .3s ease, box-shadow .45s ease !important;
        }
        [data-testid="stSegmentedControl"] button[aria-checked="true"],
        [data-testid="stSegmentedControl"] button[data-selected="true"] {
            background: radial-gradient(120% 160% at 50% 0%,
                        rgba(125,240,255,.55), rgba(83,200,255,.28) 55%,
                        rgba(83,200,255,.12)) !important;
            color: var(--heading) !important;
            box-shadow: 0 6px 22px rgba(83,200,255,.38),
                        inset 0 0 0 1px rgba(160,240,255,.55) !important;
            animation: mivoPillIn .45s cubic-bezier(.2,.9,.3,1.25) both;
        }

        /* Segmented control come la barra di prima, senza pallini */
        [data-testid="stSegmentedControl"] > div {
            display: flex !important; gap: 6px !important; width: 100% !important;
            background: var(--surface-glass) !important;
            border: 1px solid var(--border) !important;
            border-radius: 20px !important; padding: 4px !important;
            box-shadow: var(--shadow) !important;
        }
        button[data-testid^="stBaseButton-segmented_control"] {
            flex: 1 1 0 !important; border-radius: 15px !important;
            border: none !important; outline: none !important;
            padding: 7px 12px !important; font-weight: 700 !important;
            color: var(--muted) !important; background: transparent !important;
            box-shadow: none !important;
            transition: background .45s cubic-bezier(.2,.9,.3,1.2),
                        color .3s ease, box-shadow .45s ease !important;
        }
        button[data-testid="stBaseButton-segmented_controlActive"] {
            background: radial-gradient(120% 160% at 50% 0%,
                        rgba(125,240,255,.55), rgba(83,200,255,.28) 55%,
                        rgba(83,200,255,.12)) !important;
            color: var(--heading) !important;
            box-shadow: 0 6px 22px rgba(83,200,255,.38),
                        inset 0 0 0 1px rgba(160,240,255,.55) !important;
            animation: mivoPillIn .45s cubic-bezier(.2,.9,.3,1.25) both;
        }
        button[data-testid^="stBaseButton-segmented_control"]:focus,
        button[data-testid^="stBaseButton-segmented_control"]:focus-visible {
            outline: none !important; border: none !important;
            box-shadow: none !important;
        }
        button[data-testid="stBaseButton-segmented_controlActive"]:focus,
        button[data-testid="stBaseButton-segmented_controlActive"]:focus-visible {
            box-shadow: 0 6px 22px rgba(83,200,255,.38),
                        inset 0 0 0 1px rgba(160,240,255,.55) !important;
        }

        /* Navigazione pillola fatta da zero: azzurrina che scorre */
        .st-key-mivo_nav_main, .st-key-mivo_nav_auth {
            background: var(--surface-glass); border: 1px solid var(--border);
            border-radius: 20px; padding: 5px; box-shadow: var(--shadow);
        }
        .st-key-mivo_nav_main [data-testid="stHorizontalBlock"],
        .st-key-mivo_nav_auth [data-testid="stHorizontalBlock"] { gap: 6px !important; }
        .st-key-mivo_nav_main button, .st-key-mivo_nav_auth button {
            border-radius: 15px !important; border: none !important;
            outline: none !important; padding: 7px 12px !important;
            font-weight: 700 !important; min-height: 0 !important;
            transition: background .45s cubic-bezier(.2,.9,.3,1.2),
                        color .3s ease, box-shadow .45s ease,
                        transform .3s ease !important;
        }
        .st-key-mivo_nav_main button[kind="secondary"],
        .st-key-mivo_nav_auth button[kind="secondary"] {
            background: transparent !important; color: var(--muted) !important;
            box-shadow: none !important;
        }
        .st-key-mivo_nav_main button[kind="primary"],
        .st-key-mivo_nav_auth button[kind="primary"] {
            background: radial-gradient(120% 160% at 50% 0%,
                        rgba(125,240,255,.55), rgba(83,200,255,.28) 55%,
                        rgba(83,200,255,.12)) !important;
            color: var(--heading) !important;
            box-shadow: 0 6px 22px rgba(83,200,255,.38),
                        inset 0 0 0 1px rgba(160,240,255,.55) !important;
            animation: mivoPillIn .45s cubic-bezier(.2,.9,.3,1.25) both;
        }
        .st-key-mivo_nav_main button:focus, .st-key-mivo_nav_auth button:focus,
        .st-key-mivo_nav_main button:focus-visible,
        .st-key-mivo_nav_auth button:focus-visible {
            outline: none !important; border: none !important;
        }

        /* GUI ordinata: ritmo, raggi e spazi coerenti ovunque */
        [data-testid="stVerticalBlock"] { gap: .85rem !important; }
        [data-testid="stHorizontalBlock"] { gap: .7rem !important; }
        .stButton button, .stDownloadButton button {
            border-radius: 15px !important; min-height: 44px !important;
            font-weight: 700 !important; letter-spacing: .01em; }
        .stTextInput input, .stTextArea textarea,
        .stSelectbox div[data-baseweb="select"] > div,
        .stNumberInput input {
            border-radius: 14px !important; min-height: 46px !important;
            background: var(--input-bg) !important;
            border: 1px solid var(--input-border) !important;
            color: var(--text) !important; }
        [data-testid="stExpander"] {
            background: var(--surface-glass) !important;
            border: 1px solid var(--border) !important;
            border-radius: 18px !important; box-shadow: var(--shadow); }
        [data-testid="stFileUploader"] section {
            background: var(--surface-glass) !important;
            border: 1.5px dashed var(--border) !important;
            border-radius: 18px !important; }
        .mivo-section {
            background: var(--surface-glass); border: 1px solid var(--border);
            border-radius: 22px; padding: 18px; box-shadow: var(--shadow);
            margin: 6px 0 14px; animation: mivoFadeUp .5s ease both; }
        .mivo-section h3 { margin: 0 0 4px; color: var(--heading);
            font-size: 20px; letter-spacing: .01em; }
        .mivo-section .sub { color: var(--muted); font-size: 13.5px; }
        .wardrobe-card {
            background: var(--surface-glass); border: 1px solid var(--border);
            border-radius: 20px; padding: 10px; box-shadow: var(--shadow);
            text-align: center; animation: mivoFadeUp .45s ease both;
            transition: transform .2s ease, border-color .2s ease; }
        .wardrobe-card:hover { transform: translateY(-3px);
            border-color: rgba(125,220,255,.55); }
        .wardrobe-card img { width: 100%; height: 150px; object-fit: cover;
            border-radius: 14px; }
        .wardrobe-card .name { font-weight: 800; color: var(--heading);
            margin-top: 8px; }
        .wardrobe-card .meta { color: var(--muted); font-size: 12.5px; }
        .outfit-strip { display: flex; flex-wrap: wrap; gap: 8px;
            margin-top: 10px; }
        .outfit-chip { background: linear-gradient(135deg,
            rgba(83,200,255,.28), rgba(150,90,255,.22));
            border: 1px solid rgba(140,220,255,.45); color: var(--heading);
            border-radius: 999px; padding: 7px 14px; font-weight: 700;
            font-size: 14px; }

        /* ===== GUI RIVOLUZIONATA: vetro, luce, ordine ===== */
        .stApp {
            background:
              radial-gradient(1100px 600px at 8% -12%, rgba(47,123,255,.42), transparent 60%),
              radial-gradient(950px 580px at 105% -6%, rgba(168,85,247,.36), transparent 55%),
              radial-gradient(760px 520px at 50% 118%, rgba(0,220,200,.20), transparent 60%),
              linear-gradient(180deg, #0a1024 0%, #060a18 55%, #04060e 100%) !important;
            background-size: 180% 180% !important;
        }
        .block-container { max-width: 940px !important;
            padding-top: 1.4rem !important; }
        .mivo-topbar {
            background: linear-gradient(120deg, rgba(47,123,255,.20),
                        rgba(123,92,255,.16) 55%, rgba(0,220,200,.12)),
                        var(--surface-glass) !important;
            border: 1px solid rgba(140,200,255,.35) !important;
            border-radius: 26px !important; padding: 16px 20px !important;
            box-shadow: 0 22px 50px rgba(0,0,0,.55),
                        inset 0 1px 0 rgba(255,255,255,.08) !important;
            backdrop-filter: blur(16px) !important; }
        .mivo-topbar .name {
            font-size: 27px !important; letter-spacing: .22em !important;
            background: linear-gradient(90deg,#7dd8ff,#b79cff,#5ff2d6);
            -webkit-background-clip: text; background-clip: text;
            color: transparent !important; }
        .mivo-title { font-size: 68px !important;
            background: linear-gradient(90deg,#2f7bff,#a855f7,#00dcc8,#2f7bff) !important;
            background-size: 240% 100% !important;
            -webkit-background-clip: text !important;
            background-clip: text !important; color: transparent !important;
            animation: mivoShine 6s linear infinite; }
        @keyframes mivoShine { to { background-position: 240% 0; } }
        .mivo-logo { width: 96px !important; height: 96px !important;
            border-radius: 30px !important; font-size: 50px !important;
            background: linear-gradient(135deg,#2f7bff,#a855f7 60%,#00dcc8) !important;
            box-shadow: 0 24px 54px rgba(90,110,255,.5) !important;
            animation: mivoFloat 4s ease-in-out infinite; }
        @keyframes mivoFloat { 0%,100% { transform: rotate(-4deg) translateY(0); }
            50% { transform: rotate(-4deg) translateY(-9px); } }
        .stButton button[kind="primary"], .stDownloadButton button {
            background: linear-gradient(90deg,#2f7bff,#7b5cff 60%,#00c8b8) !important;
            color: #fff !important; border: none !important;
            box-shadow: 0 12px 30px rgba(80,110,255,.42) !important; }
        .stButton button[kind="secondary"] {
            background: rgba(22,30,56,.82) !important;
            border: 1px solid rgba(130,180,255,.28) !important;
            color: var(--text) !important;
            box-shadow: 0 8px 22px rgba(0,0,0,.35) !important; }
        .stButton button:hover { transform: translateY(-2px) !important;
            filter: brightness(1.12); }
        .stTextInput input, .stTextArea textarea,
        .stSelectbox div[data-baseweb="select"] > div {
            background: rgba(13,19,38,.92) !important;
            border: 1px solid rgba(130,180,255,.30) !important;
            border-radius: 16px !important; padding: 12px 16px !important;
            box-shadow: inset 0 2px 10px rgba(0,0,0,.35) !important; }
        .stTextInput input:focus, .stTextArea textarea:focus {
            border-color: rgba(125,220,255,.85) !important;
            box-shadow: 0 0 0 3px rgba(83,200,255,.22) !important; }
        .mivo-bubble { border-radius: 22px !important;
            padding: 12px 16px 9px !important; font-size: 16px !important;
            box-shadow: 0 10px 26px rgba(0,0,0,.4) !important; }
        .mivo-row.mine .mivo-bubble {
            background: linear-gradient(135deg,#2f7bff,#7b5cff 65%,#a855f7) !important;
            border-bottom-right-radius: 7px !important; }
        .mivo-row.theirs .mivo-bubble {
            background: linear-gradient(160deg,#1c2747,#141c34) !important;
            border: 1px solid rgba(130,180,255,.20) !important;
            border-bottom-left-radius: 7px !important; }
        .mivo-section, .wardrobe-card, [data-testid="stExpander"],
        .mivo-invite, .mivo-empty {
            background: linear-gradient(160deg, rgba(30,42,78,.88),
                        rgba(16,22,44,.92)) !important;
            border: 1px solid rgba(130,180,255,.26) !important;
            border-radius: 24px !important;
            box-shadow: 0 20px 46px rgba(0,0,0,.5),
                        inset 0 1px 0 rgba(255,255,255,.06) !important;
            backdrop-filter: blur(14px) !important; }
        .st-key-mivo_nav_main, .st-key-mivo_nav_auth {
            background: rgba(15,21,42,.9) !important;
            border: 1px solid rgba(130,180,255,.30) !important;
            border-radius: 24px !important; padding: 6px !important;
            box-shadow: 0 18px 42px rgba(0,0,0,.5) !important; }
        h1, h2, h3, h4 { color: var(--heading) !important;
            letter-spacing: .01em; }
        [data-testid="stAlert"] { border-radius: 18px !important;
            border: 1px solid rgba(130,180,255,.3) !important; }
        [data-testid="stSlider"] [role="slider"] {
            background: #53c8ff !important;
            box-shadow: 0 0 0 5px rgba(83,200,255,.25) !important; }
        ::-webkit-scrollbar { width: 10px; }
        ::-webkit-scrollbar-thumb { background: linear-gradient(#2f7bff,#a855f7);
            border-radius: 999px; }
        ::-webkit-scrollbar-track { background: rgba(10,15,35,.6); }

        /* ===== GUI NUOVA DA CAPO: sidebar, pillole, vetro ===== */
        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, rgba(24,34,68,.96),
                        rgba(10,15,34,.98)) !important;
            border-right: 1px solid rgba(130,180,255,.30) !important;
            box-shadow: 24px 0 60px rgba(0,0,0,.45) !important;
            min-width: 270px !important; max-width: 300px !important; }
        [data-testid="stSidebar"] * { color: var(--text); }
        [data-testid="stSidebar"] .block-container,
        [data-testid="stSidebar"] > div:first-child {
            padding: 1.4rem 1.1rem !important; }
        .mivo-side-title { text-align: center; font-size: 38px;
            font-weight: 900; letter-spacing: .3em; margin: 6px 0 14px;
            background: linear-gradient(90deg,#7dd8ff,#b79cff,#5ff2d6);
            -webkit-background-clip: text; background-clip: text;
            color: transparent; }
        .mivo-side-user { text-align: center; font-weight: 800;
            font-size: 18px; color: var(--heading); margin: 10px 0 18px; }
        .mivo-side-user .sub { font-weight: 500; font-size: 12.5px;
            color: var(--muted); margin-top: 2px; }
        .mivo-profile-photo { width: 72px !important; height: 72px !important;
            border-radius: 50% !important; object-fit: cover;
            border: 3px solid rgba(125,220,255,.7) !important;
            box-shadow: 0 0 0 5px rgba(83,200,255,.18),
                        0 16px 36px rgba(0,0,0,.5) !important; }
        .st-key-mivo_nav_main { background: transparent !important;
            border: none !important; box-shadow: none !important;
            padding: 0 !important; }
        .st-key-mivo_nav_main button {
            border-radius: 999px !important; min-height: 52px !important;
            font-size: 16px !important; margin: 4px 0 !important;
            text-align: left !important; padding-left: 22px !important; }
        .st-key-mivo_nav_main button[kind="secondary"] {
            background: rgba(255,255,255,.04) !important;
            border: 1px solid rgba(130,180,255,.16) !important; }
        .stButton button, .stDownloadButton button {
            border-radius: 999px !important; }
        .stTextInput input, .stSelectbox div[data-baseweb="select"] > div {
            border-radius: 999px !important; }
        .stTextArea textarea { border-radius: 22px !important; }
        .block-container { max-width: 1080px !important; }
        @media (max-width: 760px) {
            [data-testid="stSidebar"] { min-width: 230px !important; }
            .mivo-side-title { font-size: 30px; }
        }
        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after { animation: none !important; transition: none !important; }
        }
        </style>
        """)


# ----------------------------------------------------------------------
# Password e codici di recupero (mai salvati in chiaro)
# ----------------------------------------------------------------------
def hash_secret(secret, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", secret.encode(), bytes.fromhex(salt),
                                 200_000).hex()
    return f"{salt}${digest}"


def check_secret(secret, stored):
    try:
        salt, _digest = stored.split("$", 1)
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(hash_secret(secret, salt), stored)


def make_recovery_code():
    alphabet = string.ascii_uppercase + string.digits
    raw = "".join(secrets.choice(alphabet) for _ in range(12))
    return f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"


def normalize_code(code):
    return re.sub(r"[^A-Z0-9]", "", (code or "").upper())


# ----------------------------------------------------------------------
# Database: Postgres online (DATABASE_URL) o SQLite locale
# ----------------------------------------------------------------------
def database_url():
    try:
        url = st.secrets.get("DATABASE_URL", "")
    except Exception:
        url = ""
    return str(url or os.environ.get("DATABASE_URL", "")).strip()


class MivoDB:
    def __init__(self):
        self.url = database_url()
        self.is_postgres = self.url.startswith(("postgres://", "postgresql://"))
        self.lock = threading.RLock()
        self._migrating = False
        self.sqlite_path = self._choose_sqlite_path()
        self._init_schema()
        self._seed_test_accounts()

    def _choose_sqlite_path(self):
        candidates = []
        if os.environ.get("MIVO_DB_PATH"):
            candidates.append(os.environ["MIVO_DB_PATH"])
        candidates.append(str(BASE_DIR / "mivo.db"))
        candidates.append(str(Path(tempfile.gettempdir()) / "mivo.db"))
        for path in candidates:
            try:
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                probe = sqlite3.connect(path, timeout=5)
                probe.execute("CREATE TABLE IF NOT EXISTS _mivo_probe (x INTEGER)")
                probe.execute("DROP TABLE IF EXISTS _mivo_probe")
                probe.commit()
                probe.close()
                return path
            except Exception:
                continue
        return candidates[-1]

    # --- connessione / esecuzione ---
    def _connect(self):
        if self.is_postgres:
            import psycopg
            from psycopg.rows import dict_row

            return psycopg.connect(self.url, row_factory=dict_row,
                                   connect_timeout=15)
        conn = sqlite3.connect(self.sqlite_path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _run(self, sql, params=(), fetch=None):
        if self.is_postgres:
            sql = sql.replace("?", "%s")
        with self.lock:
            last_error = None
            for attempt in range(6):
                conn = self._connect()
                try:
                    cur = conn.execute(sql, params)
                    if fetch == "one":
                        row = cur.fetchone()
                        result = dict(row) if row else None
                    elif fetch == "all":
                        result = [dict(r) for r in cur.fetchall()]
                    else:
                        result = None
                    conn.commit()
                    return result
                except sqlite3.OperationalError as exc:
                    last_error = exc
                    message = str(exc).lower()
                    if "readonly" in message or "read-only" in message:
                        self.sqlite_path = str(
                            Path(tempfile.gettempdir()) / "mivo.db")
                        if not self._migrating:
                            self._migrating = True
                            try:
                                self._init_schema()
                            finally:
                                self._migrating = False
                        continue
                    if "no such" in message and not self._migrating:
                        self._migrating = True
                        try:
                            self._init_schema()
                        finally:
                            self._migrating = False
                        continue
                    if "locked" not in message and "busy" not in message:
                        raise
                    time.sleep(0.4 * (attempt + 1))
                finally:
                    conn.close()
            raise last_error

    def _init_schema(self):
        blob = "BYTEA" if self.is_postgres else "BLOB"
        statements = [
            """CREATE TABLE IF NOT EXISTS users (
                   id TEXT PRIMARY KEY,
                   email TEXT NOT NULL UNIQUE,
                   username TEXT NOT NULL,
                   password_hash TEXT NOT NULL,
                   recovery_hash TEXT NOT NULL,
                   created_at DOUBLE PRECISION NOT NULL,
                   last_seen DOUBLE PRECISION NOT NULL DEFAULT 0,
                   language TEXT NOT NULL DEFAULT 'it',
                   theme TEXT NOT NULL DEFAULT 'light',
                   avatar BLOB,
                   avatar_mime TEXT
               )""",
            "CREATE UNIQUE INDEX IF NOT EXISTS users_username_lower "
            "ON users (lower(username))",
            """CREATE TABLE IF NOT EXISTS friendships (
                   id TEXT PRIMARY KEY,
                   requester_id TEXT NOT NULL REFERENCES users(id),
                   addressee_id TEXT NOT NULL REFERENCES users(id),
                   status TEXT NOT NULL DEFAULT 'pending',
                   created_at DOUBLE PRECISION NOT NULL,
                   UNIQUE (requester_id, addressee_id)
               )""",
            f"""CREATE TABLE IF NOT EXISTS messages (
                   id TEXT PRIMARY KEY,
                   sender_id TEXT NOT NULL REFERENCES users(id),
                   recipient_id TEXT NOT NULL REFERENCES users(id),
                   type TEXT NOT NULL,
                   text TEXT,
                   file_name TEXT,
                   file_data {blob},
                   file_size INTEGER,
                   created_at DOUBLE PRECISION NOT NULL,
                   read_at DOUBLE PRECISION,
                   delivered_at DOUBLE PRECISION,
                   file_mime TEXT
               )""",
            "CREATE INDEX IF NOT EXISTS messages_pair "
            "ON messages (sender_id, recipient_id, created_at)",
            "CREATE INDEX IF NOT EXISTS friendships_addressee "
            "ON friendships (addressee_id, status)",
            f"""CREATE TABLE IF NOT EXISTS wardrobe (
                   id TEXT PRIMARY KEY,
                   user_id TEXT NOT NULL REFERENCES users(id),
                   name TEXT NOT NULL, category TEXT NOT NULL,
                   color TEXT DEFAULT '', season TEXT DEFAULT 'tutto',
                   photo {blob}, photo_mime TEXT,
                   created_at DOUBLE PRECISION NOT NULL
               )""",
        ]
        if not self.is_postgres:
            statements = [s.replace("DOUBLE PRECISION", "REAL") for s in statements]
        for sql in statements:
            self._run(sql)
        # migrazione per database creati prima di lingua/tema
        for column, default in (("language", "'it'"), ("theme", "'light'")):
            try:
                self._run(f"ALTER TABLE users ADD COLUMN {column} "
                          f"TEXT NOT NULL DEFAULT {default}")
            except Exception:
                pass  # colonna gia' presente
        blob = "BYTEA" if self.is_postgres else "BLOB"
        for table, column, coltype in (("users", "avatar", blob),
                                       ("users", "avatar_mime", "TEXT"),
                                       ("messages", "file_mime", "TEXT"),
                                       ("messages", "delivered_at",
                                        "DOUBLE PRECISION" if self.is_postgres else "REAL")):
            try:
                self._run(f"ALTER TABLE {table} ADD COLUMN {column} {coltype}")
            except Exception:
                pass

    def _seed_test_accounts(self):
        """Account di test permanenti admin1/admin2, gia' amici.
        Ricreati a ogni avvio: sopravvivono anche se il database
        integrato si azzera. Accesso senza password dai pulsanti
        nella schermata di login (solo per test)."""
        now = time.time()
        for username in ("admin1", "admin2"):
            if not self._run("SELECT id FROM users WHERE id = ?",
                             (username,), "one"):
                try:
                    self._run(
                        "INSERT INTO users (id, email, username, password_hash, "
                        "recovery_hash, created_at, last_seen, language, theme) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, 'it', 'dark')",
                        (username, f"{username}@mivo.test", username,
                         hash_secret(secrets.token_hex(16)),
                         hash_secret(secrets.token_hex(16)), now, now))
                except Exception:
                    pass
        # foto predefinita admin dal logo, solo se non ne hanno una loro:
        # cosi' dopo un azzeramento del database non restano senza foto
        try:
            for username in ("admin1", "admin2"):
                # foto permanente dalla repository: foto_admin1.png / .jpg
                photo_path = next(
                    (BASE_DIR / f"foto_{username}{ext}"
                     for ext in (".png", ".jpg", ".jpeg", ".webp")
                     if (BASE_DIR / f"foto_{username}{ext}").exists()), None)
                if photo_path:
                    mime = {".png": "image/png", ".jpg": "image/jpeg",
                            ".jpeg": "image/jpeg", ".webp": "image/webp"}[
                                photo_path.suffix.lower()]
                    self.set_avatar(username, photo_path.read_bytes(), mime)
                elif LOGO_PATH.exists():
                    row = self._run("SELECT avatar FROM users WHERE id = ?",
                                    (username,), "one")
                    if row and not row.get("avatar"):
                        self.set_avatar(username, LOGO_PATH.read_bytes(),
                                        "image/png")
        except Exception:
            pass
        rel = self.relationship("admin1", "admin2")
        if not rel:
            try:
                self._run(
                    "INSERT INTO friendships (id, requester_id, addressee_id, "
                    "status, created_at) VALUES (?, 'admin1', 'admin2', "
                    "'accepted', ?)", ("test-admin-friendship", now))
            except Exception:
                pass
        elif rel["status"] != "accepted":
            self._run("UPDATE friendships SET status = 'accepted' WHERE id = ?",
                      (rel["id"],))

    def get_user(self, user_id):
        row = self._run(
            "SELECT id, email, username, last_seen, avatar, avatar_mime "
            "FROM users WHERE id = ?", (user_id,), "one")
        if row and row.get("avatar"):
            row["avatar"] = bytes(row["avatar"])
        return row

    def test_login(self, username):
        if username not in ("admin1", "admin2"):
            return None
        try:
            self._seed_test_accounts()
        except Exception:
            self._init_schema()
            self._seed_test_accounts()
        row = self._run(
            "SELECT id, email, username, language, theme, avatar, avatar_mime "
            "FROM users WHERE id = ?", (username,), "one")
        if not row:
            return None
        self.heartbeat(row["id"])
        return {"id": row["id"], "email": row["email"],
                "username": row["username"],
                "language": row.get("language") or "it",
                "theme": row.get("theme") or "dark",
                "avatar": bytes(row["avatar"]) if row.get("avatar") else None,
                "avatar_mime": row.get("avatar_mime")}

    # --- account ---
    def register(self, email, username, password, language='it', theme='dark'):
        """Ritorna (utente, codice_recupero) oppure (None, messaggio_errore)."""
        email = email.strip().lower()
        username = " ".join(username.split())
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            return None, "invalid_email"
        if not re.fullmatch(r"[A-Za-z0-9_.\-]{3,30}", username):
            return None, "invalid_username"
        if len(password) < 8:
            return None, "password_too_short"
        if self._run("SELECT id FROM users WHERE email = ?", (email,), "one"):
            return None, "email_taken"
        if self._run("SELECT id FROM users WHERE lower(username) = lower(?)",
                     (username,), "one"):
            return None, "username_taken"
        recovery = make_recovery_code()
        user = {"id": uuid.uuid4().hex, "email": email, "username": username,
                "language": language, "theme": theme}
        try:
            self._run(
                "INSERT INTO users (id, email, username, password_hash, "
                "recovery_hash, created_at, last_seen, language, theme) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (user["id"], email, username, hash_secret(password),
                 hash_secret(normalize_code(recovery)), time.time(), time.time(),
                 language if language in ("it", "en") else "it",
                 theme if theme in ("light", "dark") else "light"),
            )
        except Exception:
            return None, "email_or_username_taken"
        return user, recovery

    def login(self, email, password):
        row = self._run(
            "SELECT id, email, username, password_hash, language, theme, avatar, avatar_mime "
            "FROM users WHERE email = ?",
            (email.strip().lower(),), "one")
        if not row or not check_secret(password, row["password_hash"]):
            return None
        self.heartbeat(row["id"])
        return {"id": row["id"], "email": row["email"], "username": row["username"],
                "language": row.get("language") or "it",
                "theme": row.get("theme") or "light",
                "avatar": bytes(row["avatar"]) if row.get("avatar") else None,
                "avatar_mime": row.get("avatar_mime")}

    def reset_password(self, email, recovery_code, new_password):
        """Ritorna (ok, nuovo_codice_recupero_o_errore)."""
        if len(new_password) < 8:
            return False, "password_too_short"
        row = self._run(
            "SELECT id, recovery_hash FROM users WHERE email = ?",
            (email.strip().lower(),), "one")
        if not row or not check_secret(normalize_code(recovery_code),
                                       row["recovery_hash"]):
            return False, "wrong_recovery"
        recovery = make_recovery_code()
        self._run("UPDATE users SET password_hash = ?, recovery_hash = ? WHERE id = ?",
                  (hash_secret(new_password),
                   hash_secret(normalize_code(recovery)), row["id"]))
        return True, recovery

    def change_password(self, user_id, current, new):
        if len(new) < 8:
            return "password_too_short"
        row = self._run("SELECT password_hash FROM users WHERE id = ?",
                        (user_id,), "one")
        if not row or not check_secret(current, row["password_hash"]):
            return "wrong_current_password"
        self._run("UPDATE users SET password_hash = ? WHERE id = ?",
                  (hash_secret(new), user_id))
        return None

    def delete_account(self, user_id, password):
        row = self._run("SELECT password_hash FROM users WHERE id = ?",
                        (user_id,), "one")
        if not row or not check_secret(password, row["password_hash"]):
            return "wrong_password"
        self._run("DELETE FROM messages WHERE sender_id = ? OR recipient_id = ?",
                  (user_id, user_id))
        self._run("DELETE FROM friendships WHERE requester_id = ? OR addressee_id = ?",
                  (user_id, user_id))
        self._run("DELETE FROM users WHERE id = ?", (user_id,))
        return None

    def heartbeat(self, user_id):
        now = time.time()
        self._run("UPDATE users SET last_seen = ? WHERE id = ?", (now, user_id))
        # l'app del destinatario e' attiva: messaggi consegnati (doppia spunta)
        self._run("UPDATE messages SET delivered_at = ? WHERE recipient_id = ? "
                  "AND delivered_at IS NULL", (now, user_id))

    def set_offline(self, user_id):
        self._run("UPDATE users SET last_seen = 0 WHERE id = ?", (user_id,))

    def wardrobe_add(self, user_id, name, category, color, season,
                     photo, photo_mime):
        import uuid as _uuid
        item_id = str(_uuid.uuid4())
        self._run("INSERT INTO wardrobe (id, user_id, name, category, "
                  "color, season, photo, photo_mime, created_at) "
                  "VALUES (?,?,?,?,?,?,?,?,?)",
                  (item_id, user_id, name, category, color, season,
                   photo, photo_mime, time.time()))
        return item_id

    def wardrobe_list(self, user_id):
        return self._run("SELECT * FROM wardrobe WHERE user_id=? "
                         "ORDER BY category, lower(name)",
                         (user_id,), "all")

    def wardrobe_delete(self, user_id, item_id):
        self._run("DELETE FROM wardrobe WHERE id=? AND user_id=?",
                  (item_id, user_id))

    def set_avatar(self, user_id, data, mime):
        self._run("UPDATE users SET avatar = ?, avatar_mime = ? WHERE id = ?",
                  (data, mime, user_id))

    def update_preferences(self, user_id, language, theme):
        self._run("UPDATE users SET language = ?, theme = ? WHERE id = ?",
                  (language if language in ("it", "en") else "it",
                   theme if theme in ("light", "dark") else "light", user_id))

    # --- amici ---
    def find_user(self, query):
        query = query.strip()
        return self._run(
            "SELECT id, email, username, last_seen FROM users "
            "WHERE (email = ? OR lower(username) = lower(?)) "
            "AND id NOT IN ('admin1', 'admin2')",
            (query.lower(), query), "one")

    def relationship(self, me, other):
        return self._run(
            "SELECT * FROM friendships WHERE "
            "(requester_id = ? AND addressee_id = ?) OR "
            "(requester_id = ? AND addressee_id = ?)",
            (me, other, other, me), "one")

    def send_friend_request(self, me, other):
        if me == other:
            return "self_friend"
        rel = self.relationship(me, other)
        if rel:
            if rel["status"] == "accepted":
                return "already_friends"
            if rel["requester_id"] == me:
                return "request_already_sent"
            self._run("UPDATE friendships SET status = 'accepted' WHERE id = ?",
                      (rel["id"],))
            return None  # aveva già chiesto lui: ora siete amici
        self._run(
            "INSERT INTO friendships (id, requester_id, addressee_id, status, "
            "created_at) VALUES (?, ?, ?, 'pending', ?)",
            (uuid.uuid4().hex, me, other, time.time()))
        return None

    def respond_request(self, me, friendship_id, accept):
        rel = self._run("SELECT * FROM friendships WHERE id = ? AND "
                        "addressee_id = ? AND status = 'pending'",
                        (friendship_id, me), "one")
        if not rel:
            return
        if accept:
            self._run("UPDATE friendships SET status = 'accepted' WHERE id = ?",
                      (friendship_id,))
        else:
            self._run("DELETE FROM friendships WHERE id = ?", (friendship_id,))

    def remove_friendship(self, me, friendship_id):
        self._run("DELETE FROM friendships WHERE id = ? AND "
                  "(requester_id = ? OR addressee_id = ?)",
                  (friendship_id, me, me))

    def friends(self, me):
        rows = self._run(
            "SELECT f.id AS friendship_id, u.id, u.email, u.username, u.last_seen, u.avatar, u.avatar_mime "
            "FROM friendships f JOIN users u ON u.id = "
            "CASE WHEN f.requester_id = ? THEN f.addressee_id ELSE f.requester_id END "
            "WHERE (f.requester_id = ? OR f.addressee_id = ?) AND f.status = 'accepted' "
            "ORDER BY lower(u.username)",
            (me, me, me), "all")
        unread = {r["sender_id"]: r["n"] for r in self._run(
            "SELECT sender_id, COUNT(*) AS n FROM messages "
            "WHERE recipient_id = ? AND read_at IS NULL GROUP BY sender_id",
            (me,), "all")}
        now = time.time()
        for row in rows:
            row["online"] = now - (row["last_seen"] or 0) < PRESENCE_TIMEOUT
            row["unread"] = unread.get(row["id"], 0)
        return rows

    def pending_incoming(self, me):
        return self._run(
            "SELECT f.id AS friendship_id, u.id, u.email, u.username, u.avatar, u.avatar_mime "
            "FROM friendships f JOIN users u ON u.id = f.requester_id "
            "WHERE f.addressee_id = ? AND f.status = 'pending' "
            "ORDER BY f.created_at", (me,), "all")

    def pending_outgoing(self, me):
        return self._run(
            "SELECT f.id AS friendship_id, u.id, u.email, u.username, u.avatar, u.avatar_mime "
            "FROM friendships f JOIN users u ON u.id = f.addressee_id "
            "WHERE f.requester_id = ? AND f.status = 'pending' "
            "ORDER BY f.created_at", (me,), "all")

    def are_friends(self, me, other):
        rel = self.relationship(me, other)
        return bool(rel and rel["status"] == "accepted")

    # --- messaggi ---
    def send_message(self, me, friend_id, text):
        if not self.are_friends(me, friend_id):
            return "not_friends"
        self._run(
            "INSERT INTO messages (id, sender_id, recipient_id, type, text, "
            "created_at) VALUES (?, ?, ?, 'chat', ?, ?)",
            (uuid.uuid4().hex, me, friend_id, text, time.time()))
        return None

    def send_file(self, me, friend_id, filename, data, mime=None):
        if not self.are_friends(me, friend_id):
            return "not_friends"
        filename = Path(filename).name or "file"
        self._run(
            "INSERT INTO messages (id, sender_id, recipient_id, type, file_name, "
            "file_data, file_size, created_at, file_mime) "
            "VALUES (?, ?, ?, 'file', ?, ?, ?, ?, ?)",
            (uuid.uuid4().hex, me, friend_id, filename, data, len(data),
             time.time(), mime))
        return None

    def conversation(self, me, friend_id):
        rows = self._run(
            "SELECT id, sender_id, recipient_id, type, text, file_name, "
            "file_size, created_at, delivered_at, read_at, file_mime FROM messages WHERE "
            "(sender_id = ? AND recipient_id = ?) OR "
            "(sender_id = ? AND recipient_id = ?) "
            "ORDER BY created_at DESC LIMIT ?",
            (me, friend_id, friend_id, me, MAX_MESSAGES), "all")
        return list(reversed(rows))

    def file_data(self, me, message_id):
        row = self._run(
            "SELECT file_name, file_data FROM messages WHERE id = ? AND "
            "(sender_id = ? OR recipient_id = ?)",
            (message_id, me, me), "one")
        if not row or row["file_data"] is None:
            return b""
        return bytes(row["file_data"])

    def mark_read(self, me, friend_id):
        now = time.time()
        self._run(
            "UPDATE messages SET read_at = ?, "
            "delivered_at = COALESCE(delivered_at, ?) WHERE recipient_id = ? AND "
            "sender_id = ? AND read_at IS NULL",
            (now, now, me, friend_id))


@st.cache_resource
def get_db(_version=9):
    # _version va alzata quando MivoDB guadagna nuovi metodi, altrimenti
    # Streamlit Cloud puo' riusare l'oggetto vecchio in cache
    return MivoDB()


# ----------------------------------------------------------------------
# Lingue: italiano predefinito, inglese dalle impostazioni
# ----------------------------------------------------------------------
TEXTS = {
    "it": {
        "tagline": "Il tuo account, i tuoi amici, la tua chat.",
        "feat_account": "🔐 Account sicuro", "feat_friends": "👥 Amici veri",
        "feat_files": "📎 File fino a 50 MB",
        "settings": "⚙️ Impostazioni", "language": "Lingua", "theme": "Tema",
        "light": "☀️ Chiaro", "dark": "🌙 Scuro",
        "local_mode": "🗄️ Database integrato attivo: account, amici e messaggi si salvano da soli. Non devi impostare niente.",
        "db_error": "Non riesco ad aprire il database integrato. Riavvia l'app; se il problema resta, controlla che la cartella dell'app sia scrivibile.",
        "login_tab": "Accedi", "register_tab": "Registrati",
        "email": "Email", "password": "Password",
        "login_button": "Accedi a MIVO",
        "wrong_login": "Email o password sbagliati.",
        "wrong_login_lock": "Email o password sbagliati. Pausa di 30 secondi.",
        "locked": "Troppi tentativi. Riprova tra {seconds} secondi.",
        "forgot": "Password dimenticata?", "your_email": "La tua email",
        "recovery_code": "Codice di recupero",
        "new_password": "Nuova password (min 8 caratteri)",
        "reset_button": "Reimposta password",
        "reset_done": "Password reimpostata. Il tuo NUOVO codice di recupero è: {code} — salvalo, il vecchio non funziona più. Ora accedi con la nuova password.",
        "username": "Nome utente", "username_ph": "Come ti vedranno gli amici",
        "password_min": "Password (min 8 caratteri)",
        "repeat_password": "Ripeti la password",
        "register_button": "Crea il mio account",
        "passwords_differ": "Le due password non coincidono.",
        "welcome": "Benvenuto su MIVO, {name}! Il tuo codice di recupero è {code} — salvalo in un posto sicuro: serve se dimentichi la password e non te lo mostrerò più.",
        "recovery_title": "NON DIMENTICARE QUESTO CODICE!",
        "recovery_warn": "È il tuo codice di recupero: se dimentichi la password, è l'UNICO modo per cambiarla e rientrare nel tuo account. Senza questo codice non potrai più recuperare l'account. Te lo mostro una sola volta: fai uno screenshot o scrivilo in un posto sicuro, subito.",
        "recovery_saved": "✅ Ho salvato il codice, ho capito",
        "guide_open": "👥 Come aggiungere un amico", "guide_close": "✖ Chiudi la guida",
        "add_friend": "👥 Aggiungi un amico",
        "guide_title": "👥 Come aggiungere un amico",
        "guide_steps": [
            "Il tuo amico apre MIVO e si <b>registra con email e password</b>, scegliendo il suo nome utente.",
            "Tu vai nella scheda <b>Amici</b> e lo cerchi con la sua <b>email</b> o il suo <b>nome utente</b> esatto.",
            "Premi <b>Invia richiesta di amicizia</b>.",
            "Lui accede a MIVO, va in <b>Amici</b> e preme <b>Accetta</b> sulla tua richiesta.",
            "Fatto: vi trovate nella lista amici e potete chattarvi e mandarvi file dalla scheda <b>Chat</b>. L'account resta salvato nel database: la prossima volta basta accedere con email e password.",
        ],
        "logout": "Esci",
        "tab_chat": "💬 Chat", "tab_friends": "👥 Amici", "tab_profile": "⚙️ Profilo",
        "no_friends_chat": "Non hai ancora amici su MIVO.<br>Vai nella scheda <b>Amici</b> e aggiungi il primo con la sua email o il suo nome utente.",
        "chat_with": "Chatta con", "new_messages": "{n} nuovi",
        "no_messages": "Nessun messaggio con {name}.<br>Scrivi tu il primo! 👋",
        "file_unavailable": "File non più disponibile.",
        "download": "⬇ Scarica {name}",
        "send_files": "📎 Invia file di qualsiasi tipo",
        "choose_files": "Scegli uno o più file, di qualsiasi tipo (max 50 MB l'uno)",
        "empty_file": "{name}: file vuoto",
        "too_big": "{name}: {size}, oltre i 50 MB",
        "not_sent": " — non verrà inviato.",
        "ready_files": "Pronti da inviare: {files}",
        "send_file": "Invia file", "send_n_files": "Invia {n} file",
        "big_file_hint": "File più grandi di 50 MB? Caricali su Google Drive o WeTransfer e incolla il link in chat.",
        "write_to": "Scrivi a {name}…",
        "add_friend_title": "Aggiungi un amico",
        "friend_query": "Email o nome utente del tuo amico",
        "friend_query_ph": "amico@email.it oppure nomeutente",
        "send_request": "Invia richiesta di amicizia",
        "user_not_found": "Nessun account MIVO con questa email o nome utente. Controlla che si sia registrato e che tu l'abbia scritto giusto.",
        "request_sent": "Richiesta inviata a {name}! Quando l'accetta, lo trovi nella lista amici.",
        "incoming": "Richieste ricevute", "outgoing": "Richieste inviate",
        "accept": "✅ Accetta {name}", "reject": "❌ Rifiuta {name}",
        "now_friends": "Ora tu e {name} siete amici!",
        "waiting": "In attesa di risposta…",
        "cancel_request": "Annulla richiesta a {name}",
        "your_friends": "I tuoi amici ({n})",
        "no_friends": "Ancora nessun amico. Aggiungi il primo qui sopra!",
        "online_now": "Online ora",
        "chat_button": "💬 Chatta con {name}",
        "chat_ready": "Conversazione con {name} pronta nella scheda Chat.",
        "remove": "Rimuovi {name}",
        "db_online_note": "Account e messaggi sono salvati nel database online: li ritrovi a ogni accesso, da qualsiasi dispositivo.",
        "db_local_note": "Database integrato attivo: account, amici, messaggi e impostazioni si salvano automaticamente, senza configurare niente.",
        "settings_saved": "Impostazioni salvate nel tuo account.",
        "profile_photo": "Foto profilo",
        "choose_photo": "Scegli una foto (PNG, JPG o WebP, max 2 MB)",
        "save_photo": "Salva foto profilo", "remove_photo": "Rimuovi foto",
        "photo_saved": "Foto profilo aggiornata e salvata nel tuo account!",
        "photo_too_big": "Foto troppo grande: massimo 2 MB.",
        "tick_waiting": "In attesa", "tick_delivered": "Consegnato",
        "tick_read": "Letto",
        "ticks_legend": "✓ in attesa · ✓✓ consegnato · ✓✓ azzurro letto",
        "send_media": "📎 Invia foto, video, audio o documenti",
        "voice_message": "🎙️ Messaggio vocale",
        "record_voice": "Registra un messaggio vocale",
        "send_voice": "Invia messaggio vocale",
        "test_accounts": "🧪 Account di test permanenti (senza password, già amici tra loro)",
        "change_password": "Cambia password",
        "current_password": "Password attuale",
        "repeat_new_password": "Ripeti la nuova password",
        "password_changed": "Password cambiata.",
        "delete_account": "Elimina account",
        "delete_note": "Cancella account, amicizie e messaggi. Non si può annullare.",
        "delete_password": "La tua password per confermare",
        "delete_confirm": "Sì, voglio eliminare il mio account MIVO",
        "delete_button": "Elimina il mio account",
        "delete_check": "Spunta la conferma per eliminare l'account.",
        "account_deleted": "Account eliminato. Ciao!",
        "err_invalid_email": "Email non valida.",
        "err_invalid_username": "Nome utente: 3-30 caratteri, solo lettere, numeri, punto, trattino e underscore.",
        "err_password_too_short": "La password deve avere almeno 8 caratteri.",
        "err_email_taken": "Esiste già un account con questa email. Accedi.",
        "err_username_taken": "Nome utente già preso. Scegline un altro.",
        "err_email_or_username_taken": "Email o nome utente già in uso.",
        "err_wrong_recovery": "Email o codice di recupero sbagliati.",
        "err_wrong_current_password": "Password attuale sbagliata.",
        "err_wrong_password": "Password sbagliata.",
        "err_self_friend": "Non puoi aggiungere te stesso.",
        "err_already_friends": "Siete già amici.",
        "err_request_already_sent": "Richiesta già inviata, in attesa di risposta.",
        "err_not_friends": "Potete scrivervi solo se siete amici.",
    },
    "en": {
        "tagline": "Your account, your friends, your chat.",
        "feat_account": "🔐 Secure account", "feat_friends": "👥 Real friends",
        "feat_files": "📎 Files up to 50 MB",
        "settings": "⚙️ Settings", "language": "Language", "theme": "Theme",
        "light": "☀️ Light", "dark": "🌙 Dark",
        "local_mode": "🗄️ Built-in database active: accounts, friends and messages save themselves. Nothing to set up.",
        "db_error": "I can't open the built-in database. Restart the app; if it persists, check that the app folder is writable.",
        "login_tab": "Log in", "register_tab": "Sign up",
        "email": "Email", "password": "Password",
        "login_button": "Log in to MIVO",
        "wrong_login": "Wrong email or password.",
        "wrong_login_lock": "Wrong email or password. 30-second pause.",
        "locked": "Too many attempts. Try again in {seconds} seconds.",
        "forgot": "Forgot your password?", "your_email": "Your email",
        "recovery_code": "Recovery code",
        "new_password": "New password (min 8 characters)",
        "reset_button": "Reset password",
        "reset_done": "Password reset. Your NEW recovery code is: {code} — save it, the old one no longer works. Now log in with your new password.",
        "username": "Username", "username_ph": "How your friends will see you",
        "password_min": "Password (min 8 characters)",
        "repeat_password": "Repeat password",
        "register_button": "Create my account",
        "passwords_differ": "The two passwords don't match.",
        "welcome": "Welcome to MIVO, {name}! Your recovery code is {code} — save it somewhere safe: you need it if you forget your password and I won't show it again.",
        "recovery_title": "DON'T FORGET THIS CODE!",
        "recovery_warn": "This is your recovery code: if you forget your password, it is the ONLY way to change it and get back into your account. Without this code you can never recover your account. I show it only once: take a screenshot or write it somewhere safe, right now.",
        "recovery_saved": "✅ I saved the code, I understand",
        "guide_open": "👥 How to add a friend", "guide_close": "✖ Close guide",
        "add_friend": "👥 Add a friend",
        "guide_title": "👥 How to add a friend",
        "guide_steps": [
            "Your friend opens MIVO and <b>signs up with email and password</b>, choosing a username.",
            "Go to the <b>Friends</b> tab and search for them by their exact <b>email</b> or <b>username</b>.",
            "Press <b>Send friend request</b>.",
            "They log in to MIVO, go to <b>Friends</b> and press <b>Accept</b> on your request.",
            "Done: you are in each other's friend list and can chat and send files from the <b>Chat</b> tab. The account stays in the database: next time just log in with email and password.",
        ],
        "logout": "Log out",
        "tab_chat": "💬 Chat", "tab_friends": "👥 Friends", "tab_profile": "⚙️ Profile",
        "no_friends_chat": "You have no friends on MIVO yet.<br>Go to the <b>Friends</b> tab and add the first one by email or username.",
        "chat_with": "Chat with", "new_messages": "{n} new",
        "no_messages": "No messages with {name} yet.<br>Write the first one! 👋",
        "file_unavailable": "File no longer available.",
        "download": "⬇ Download {name}",
        "send_files": "📎 Send files of any type",
        "choose_files": "Choose one or more files, of any type (max 50 MB each)",
        "empty_file": "{name}: empty file",
        "too_big": "{name}: {size}, over 50 MB",
        "not_sent": " — it won't be sent.",
        "ready_files": "Ready to send: {files}",
        "send_file": "Send file", "send_n_files": "Send {n} files",
        "big_file_hint": "Files over 50 MB? Upload them to Google Drive or WeTransfer and paste the link in chat.",
        "write_to": "Message {name}…",
        "add_friend_title": "Add a friend",
        "friend_query": "Your friend's email or username",
        "friend_query_ph": "friend@email.com or username",
        "send_request": "Send friend request",
        "user_not_found": "No MIVO account with this email or username. Check that they signed up and that you typed it correctly.",
        "request_sent": "Request sent to {name}! Once they accept, you'll find them in your friend list.",
        "incoming": "Received requests", "outgoing": "Sent requests",
        "accept": "✅ Accept {name}", "reject": "❌ Reject {name}",
        "now_friends": "You and {name} are now friends!",
        "waiting": "Waiting for a reply…",
        "cancel_request": "Cancel request to {name}",
        "your_friends": "Your friends ({n})",
        "no_friends": "No friends yet. Add the first one above!",
        "online_now": "Online now",
        "chat_button": "💬 Chat with {name}",
        "chat_ready": "Conversation with {name} is ready in the Chat tab.",
        "remove": "Remove {name}",
        "db_online_note": "Account and messages are saved in the online database: you'll find them at every login, from any device.",
        "db_local_note": "Built-in database active: account, friends, messages and settings save automatically, with nothing to configure.",
        "settings_saved": "Settings saved to your account.",
        "profile_photo": "Profile photo",
        "choose_photo": "Choose a photo (PNG, JPG or WebP, max 2 MB)",
        "save_photo": "Save profile photo", "remove_photo": "Remove photo",
        "photo_saved": "Profile photo updated!",
        "photo_too_big": "Photo too large: 2 MB max.",
        "tick_waiting": "Waiting", "tick_delivered": "Delivered",
        "tick_read": "Read",
        "ticks_legend": "✓ waiting · ✓✓ delivered · ✓✓ blue read",
        "send_media": "📎 Send photos, videos, audio or documents",
        "voice_message": "🎙️ Voice message",
        "record_voice": "Record a voice message",
        "send_voice": "Send voice message",
        "test_accounts": "🧪 Permanent test accounts (no password, already friends)",
        "change_password": "Change password",
        "current_password": "Current password",
        "repeat_new_password": "Repeat new password",
        "password_changed": "Password changed.",
        "delete_account": "Delete account",
        "delete_note": "Deletes your account, friendships and messages. This can't be undone.",
        "delete_password": "Your password to confirm",
        "delete_confirm": "Yes, I want to delete my MIVO account",
        "delete_button": "Delete my account",
        "delete_check": "Tick the confirmation to delete your account.",
        "account_deleted": "Account deleted. Bye!",
        "err_invalid_email": "Invalid email.",
        "err_invalid_username": "Username: 3-30 characters, letters, numbers, dot, dash and underscore only.",
        "err_password_too_short": "Password must be at least 8 characters.",
        "err_email_taken": "An account with this email already exists. Log in.",
        "err_username_taken": "Username already taken. Choose another one.",
        "err_email_or_username_taken": "Email or username already in use.",
        "err_wrong_recovery": "Wrong email or recovery code.",
        "err_wrong_current_password": "Wrong current password.",
        "err_wrong_password": "Wrong password.",
        "err_self_friend": "You can't add yourself.",
        "err_already_friends": "You are already friends.",
        "err_request_already_sent": "Request already sent, waiting for a reply.",
        "err_not_friends": "You can only message each other if you are friends.",
    },
}


def t(key, **kwargs):
    lang = st.session_state.get("language", "it")
    text = TEXTS.get(lang, TEXTS["it"]).get(key, TEXTS["it"].get(key, key))
    return text.format(**kwargs) if kwargs else text


def err_text(code):
    return t(f"err_{code}") if code else ""


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def esc(text):
    return html.escape(str(text)).replace("\n", "<br>")


_URL_RE = re.compile(r"https?://[^\s<>\"']+")


def render_text(text):
    parts, pos = [], 0
    for match in _URL_RE.finditer(str(text)):
        url, trailing = match.group(0), ""
        while url and url[-1] in ".,!?)":
            trailing, url = url[-1] + trailing, url[:-1]
        parts.append(esc(str(text)[pos:match.start()]))
        parts.append(f'<a href="{html.escape(url, quote=True)}" target="_blank" '
                     f'rel="noopener noreferrer">{esc(url)}</a>{esc(trailing)}')
        pos = match.end()
    parts.append(esc(str(text)[pos:]))
    return "".join(parts)


def render_guide():
    steps_html = "".join(
        f'<div class="mivo-step"><div class="num">{i}</div>'
        f'<div class="txt">{step}</div></div>'
        for i, step in enumerate(t("guide_steps"), start=1)
    )
    st.markdown(
        f'<div class="mivo-invite"><h3>{t("guide_title")}</h3>{steps_html}</div>',
        unsafe_allow_html=True,
    )


MEDIA_EXTS = {
    "image": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"},
    "video": {".mp4", ".webm", ".mov", ".m4v"},
    "audio": {".mp3", ".wav", ".ogg", ".m4a", ".webm", ".opus"},
}
MEDIA_ICONS = {"image": "📷", "video": "🎥", "audio": "🎵", "document": "📄"}
PREVIEW_LIMITS = {"image": 12 * 1024 * 1024, "video": 30 * 1024 * 1024,
                  "audio": 20 * 1024 * 1024}


def media_kind(msg):
    mime = (msg.get("file_mime") or "").lower()
    ext = Path(msg.get("file_name") or "").suffix.lower()
    for kind in ("image", "video", "audio"):
        if mime.startswith(kind + "/") or ext in MEDIA_EXTS[kind]:
            # .webm puo' essere video o vocale: decide il mime, se manca video
            if ext == ".webm" and mime.startswith("audio/"):
                return "audio"
            return kind
    return "document"


@st.cache_data(show_spinner=False, max_entries=60)
def cached_file_bytes(_db_id, user_id, message_id):
    return db.file_data(user_id, message_id)


def avatar_uri(user):
    data = user.get("avatar")
    if not data:
        return ""
    mime = user.get("avatar_mime") or "image/png"
    return f"data:{mime};base64," + base64.b64encode(bytes(data)).decode()


def friend_row_html(user, sub):
    initial = esc((user["username"] or "?")[:1].upper())
    uri = avatar_uri(user)
    avatar_html = (f'<img src="{uri}" alt="">' if uri else initial)
    dot = "🟢" if user.get("online") else "⚪"
    badge = (f'<span class="mivo-badge">{user["unread"]}</span>'
             if user.get("unread") else "")
    return (
        f'<div class="mivo-friend"><div class="mivo-avatar">{avatar_html}</div>'
        f'<div><div class="who">{dot} {esc(user["username"])}{badge}</div>'
        f'<div class="sub">{esc(sub)}</div></div></div>'
    )


def render_settings(key_prefix):
    """Lingua (italiano predefinito / inglese) e tema chiaro/scuro.
    Se l'utente e' collegato, le scelte si salvano nel suo account."""
    suffix = st.session_state.user["id"] if st.session_state.get("user") else "guest"
    with st.expander(t("settings")):
        col_lang, col_theme = st.columns(2)
        with col_lang:
            lang_label = st.selectbox(
                t("language"), ["🇮🇹 Italiano", "🇬🇧 English"],
                index=0 if st.session_state.language == "it" else 1,
                key=f"{key_prefix}_{suffix}_language")
        with col_theme:
            theme_label = st.selectbox(
                t("theme"), [t("light"), t("dark")],
                index=0 if st.session_state.theme == "light" else 1,
                key=f"{key_prefix}_{suffix}_theme")
        new_lang = "it" if "Italiano" in lang_label else "en"
        new_theme = "dark" if theme_label in ("🌙 Scuro", "🌙 Dark") else "light"
        if (new_lang, new_theme) != (st.session_state.language,
                                     st.session_state.theme):
            st.session_state.language = new_lang
            st.session_state.theme = new_theme
            if st.session_state.get("user"):
                db.update_preferences(st.session_state.user["id"],
                                      new_lang, new_theme)
                st.session_state.user["language"] = new_lang
                st.session_state.user["theme"] = new_theme
            st.rerun()


for key, default in [("user", None), ("show_guide", False),
                     ("uploader_counter", 0), ("login_attempts", 0),
                     ("locked_until", 0.0), ("selected_friend_id", None),
                     ("flash", None), ("last_heartbeat", 0.0),
                     ("language", "it"), ("theme", "dark")]:
    if key not in st.session_state:
        st.session_state[key] = default

inject_css(st.session_state.theme)
try:
    db = get_db(9)
except Exception:
    st.error(t("db_error"))
    st.stop()

if st.session_state.flash:
    st.success(st.session_state.flash)
    st.session_state.flash = None

if st.session_state.get("recovery_notice"):
    _code = st.session_state.recovery_notice
    md_html(f"""
    <div style="border:3px solid #ffb020;border-radius:20px;padding:22px 18px;
                background:linear-gradient(160deg,rgba(255,176,32,.22),
                rgba(255,90,0,.12));text-align:center;margin:10px 0 16px;
                box-shadow:0 10px 34px rgba(255,150,0,.35)">
      <div style="font-size:64px;line-height:1">⚠️</div>
      <div style="font-size:26px;font-weight:900;letter-spacing:.5px;
                  color:var(--heading);margin:8px 0">{t("recovery_title")}</div>
      <div style="font-size:34px;font-weight:900;letter-spacing:3px;
                  font-family:monospace;color:var(--heading);
                  background:rgba(0,0,0,.28);border:2px dashed #ffb020;
                  border-radius:14px;padding:12px 8px;margin:12px auto;
                  max-width:520px">{esc(_code)}</div>
      <div style="font-size:16px;line-height:1.55;color:var(--text);
                  max-width:640px;margin:0 auto">{t("recovery_warn")}</div>
    </div>
    """)
    if st.button(t("recovery_saved"), type="primary",
                 key="recovery_saved_button", use_container_width=True):
        st.session_state.recovery_notice = None
        st.rerun()


def pill_nav(container_key, labels, state_key, vertical=False):
    """Barra pillola azzurrina: solo emoji + scritta, niente pallini."""
    index = st.session_state.get(state_key, 0)
    if index >= len(labels):
        index = 0
    with st.container(key=container_key):
        if vertical:
            for i, label in enumerate(labels):
                if st.button(label, key=f"{state_key}_{i}",
                             type="primary" if i == index else "secondary",
                             use_container_width=True):
                    st.session_state[state_key] = i
                    st.rerun()
        else:
            cols = st.columns(len(labels))
            for i, (col, label) in enumerate(zip(cols, labels)):
                with col:
                    if st.button(label, key=f"{state_key}_{i}",
                                 type="primary" if i == index else "secondary",
                                 use_container_width=True):
                        st.session_state[state_key] = i
                        st.rerun()
    return index


# ----------------------------------------------------------------------
# Accesso / registrazione
# ----------------------------------------------------------------------
if not st.session_state.user:
    render_settings("login")
    logo_uri = logo_data_uri()
    logo_html = (f'<img class="mivo-logo-img" src="{logo_uri}" alt="MIVO">'
                 if logo_uri else '<div class="mivo-logo">M</div>')
    md_html(
        f"""
        <div class="mivo-hero">
          {logo_html}
          <div class="mivo-title">MIVO</div>
          <div class="mivo-tagline">{t('tagline')}</div>
          <div class="mivo-features">
            <span class="mivo-feature">{t('feat_account')}</span>
            <span class="mivo-feature">{t('feat_friends')}</span>
            <span class="mivo-feature">{t('feat_files')}</span>
          </div>
        </div>
        """)

    auth_labels = [t("login_tab"), t("register_tab")]
    if pill_nav("mivo_nav_auth", auth_labels, "auth_nav_index") == 0:
        with st.form("login_form"):
            email = st.text_input(t("email"), key="login_email",
                                  placeholder="tu@email.it")
            password = st.text_input(t("password"), type="password",
                                     key="login_password")
            submitted = st.form_submit_button(t("login_button"), type="primary",
                                              use_container_width=True)
        if submitted:
            locked_for = st.session_state.locked_until - time.time()
            if locked_for > 0:
                st.error(t("locked", seconds=int(locked_for) + 1))
            else:
                user = db.login(email, password)
                if user:
                    st.session_state.login_attempts = 0
                    st.session_state.user = user
                    st.session_state.language = user.get("language") or "it"
                    st.session_state.theme = user.get("theme") or "light"
                    st.rerun()
                else:
                    st.session_state.login_attempts += 1
                    if st.session_state.login_attempts >= MAX_LOGIN_ATTEMPTS:
                        st.session_state.login_attempts = 0
                        st.session_state.locked_until = time.time() + LOCKOUT_SECONDS
                        st.error(t("wrong_login_lock"))
                    else:
                        st.error(t("wrong_login"))
        with st.expander(t("forgot")):
            with st.form("reset_form"):
                r_email = st.text_input(t("your_email"), key="reset_email")
                r_code = st.text_input(t("recovery_code"), key="reset_code",
                                       placeholder="XXXX-XXXX-XXXX")
                r_new = st.text_input(t("new_password"), type="password",
                                      key="reset_new_password")
                reset_submitted = st.form_submit_button(
                    t("reset_button"), use_container_width=True)
            if reset_submitted:
                ok, result = db.reset_password(r_email, r_code, r_new)
                if ok:
                    st.success(t("reset_done", code=result))
                else:
                    st.error(err_text(result))

    else:
        with st.form("register_form"):
            username = st.text_input(t("username"), max_chars=30,
                                     key="reg_username",
                                     placeholder=t("username_ph"))
            reg_email = st.text_input(t("email"), key="reg_email",
                                      placeholder="tu@email.it")
            reg_password = st.text_input(t("password_min"), type="password",
                                         key="reg_password")
            reg_password2 = st.text_input(t("repeat_password"), type="password",
                                          key="reg_password2")
            registered = st.form_submit_button(t("register_button"),
                                               type="primary",
                                               use_container_width=True)
        if registered:
            if reg_password != reg_password2:
                st.error(t("passwords_differ"))
            else:
                user, result = db.register(
                    reg_email, username, reg_password,
                    language=st.session_state.language,
                    theme=st.session_state.theme)
                if not user:
                    st.error(err_text(result))
                else:
                    st.session_state.user = user
                    st.session_state.recovery_notice = result
                    st.rerun()

    st.stop()

# ----------------------------------------------------------------------
# Utente collegato
# ----------------------------------------------------------------------
me = st.session_state.user
if time.time() - st.session_state.last_heartbeat > 5:
    db.heartbeat(me["id"])
    st.session_state.last_heartbeat = time.time()


@st.fragment(run_every=5)
def presence_heartbeat():
    db.heartbeat(me["id"])
    st.session_state.last_heartbeat = time.time()


presence_heartbeat()

friends = db.friends(me["id"])
incoming = db.pending_incoming(me["id"])
outgoing = db.pending_outgoing(me["id"])
total_unread = sum(f["unread"] for f in friends)

nav_labels = [
    f"{t('tab_chat')}{f' ({total_unread})' if total_unread else ''}",
    f"{t('tab_friends')}{f' ({len(incoming)})' if incoming else ''}",
    "👕 Armadio",
    t("tab_profile"),
]
with st.sidebar:
    logo_uri = logo_data_uri()
    if logo_uri:
        md_html(f'<div style="text-align:center">'
                f'<img class="mivo-logo-img" src="{logo_uri}" alt="MIVO"></div>')
    md_html('<div class="mivo-side-title">MIVO</div>')
    my_uri = avatar_uri(me)
    if my_uri:
        md_html(f'<div style="text-align:center">'
                f'<img class="mivo-profile-photo" src="{my_uri}" alt=""></div>')
    else:
        md_html(f'<div style="text-align:center"><div class="mivo-avatar" '
                f'style="width:64px;height:64px;margin:0 auto">'
                f'{esc(me["username"][:1].upper())}</div></div>')
    md_html(f'<div class="mivo-side-user">{esc(me["username"])}'
            f'<div class="sub">{esc(me["email"])}</div>'
            f'<div class="sub">🟢 Online</div></div>')
    nav_index = pill_nav("mivo_nav_main", nav_labels, "main_nav_index",
                         vertical=True)
    st.divider()
    if st.button(t("logout"), key="logout_button", use_container_width=True):
        db.set_offline(me["id"]) if hasattr(db, "set_offline") else None
        st.session_state.user = None
        st.session_state.selected_friend_id = None
        st.rerun()

# ----------------------------------------------------------------------
# Scheda Chat
# ----------------------------------------------------------------------
if nav_index == 0:
    if not friends:
        st.markdown(f'<div class="mivo-empty">{t("no_friends_chat")}</div>',
                    unsafe_allow_html=True)
    else:
        friend_ids = [f["id"] for f in friends]
        if st.session_state.selected_friend_id not in friend_ids:
            st.session_state.selected_friend_id = friend_ids[0]
        by_id = {f["id"]: f for f in friends}

        # pulsanti amici: si capisce subito con chi stai chattando
        cols = st.columns(min(len(friends), 4))
        for i, f in enumerate(friends):
            with cols[i % len(cols)]:
                dot = "🟢" if f["online"] else "⚪"
                unread = f" ({f['unread']})" if f["unread"] else ""
                if st.button(f"{dot} {f['username']}{unread}",
                             key=f"pick-{f['id']}", use_container_width=True,
                             type="primary" if f["id"] == st.session_state.selected_friend_id else "secondary"):
                    st.session_state.selected_friend_id = f["id"]
                    st.rerun()
        selected_id = st.session_state.selected_friend_id
        friend = by_id[selected_id]
        friend_uri = avatar_uri(friend)
        friend_avatar = (f'<img src="{friend_uri}" alt="">' if friend_uri
                         else esc(friend["username"][:1].upper()))
        md_html(
            f'<div class="mivo-chat-head"><div class="mivo-msg-avatar">'
            f'{friend_avatar}</div><div><div class="who">{esc(friend["username"])}</div>'
            f'<div class="sub">{"🟢 " + t("online_now") if friend["online"] else "⚪ offline"}</div>'
            f'</div></div>')

        @st.fragment(run_every=REFRESH_SECONDS)
        def render_conversation():
            if time.time() - st.session_state.last_heartbeat > 10:
                db.heartbeat(me["id"])
                st.session_state.last_heartbeat = time.time()
            db.mark_read(me["id"], selected_id)
            fresh_friend = db.get_user(selected_id)
            if fresh_friend:
                friend.update(fresh_friend)
            messages = db.conversation(me["id"], selected_id)
            friend_replied_at = max(
                (m["created_at"] for m in messages
                 if m["sender_id"] == selected_id), default=0)
            with st.container(height=430, border=True):
                if not messages:
                    st.markdown(
                        f'<div class="mivo-empty">'
                        f'{t("no_messages", name=esc(friend["username"]))}</div>',
                        unsafe_allow_html=True)
                for msg in messages:
                    when = datetime.fromtimestamp(
                        msg["created_at"], CHAT_TZ).strftime("%d/%m %H:%M")
                    mine = msg["sender_id"] == me["id"]
                    side = "mine" if mine else "theirs"
                    if msg["type"] == "file":
                        icon = MEDIA_ICONS[media_kind(msg)]
                        body = (f'{icon} <b>{esc(msg["file_name"])}</b> '
                                f'({human_size(msg["file_size"] or 0)})')
                    else:
                        body = render_text(msg["text"] or "")
                    ticks = ""
                    if mine:
                        if msg.get("read_at") or \
                                friend_replied_at > msg["created_at"]:
                            ticks = (f'<span class="mivo-ticks read" '
                                     f'title="{t("tick_read")}">✓✓</span>')
                        elif msg.get("delivered_at") or \
                                (friend.get("last_seen") or 0) > msg["created_at"]:
                            ticks = (f'<span class="mivo-ticks delivered" '
                                     f'title="{t("tick_delivered")}">✓✓</span>')
                        else:
                            ticks = (f'<span class="mivo-ticks waiting" '
                                     f'title="{t("tick_waiting")}">✓</span>')
                    sender = me if mine else friend
                    sender_uri = avatar_uri(sender)
                    sender_avatar = (
                        f'<div class="mivo-msg-avatar"><img src="{sender_uri}" alt=""></div>'
                        if sender_uri else
                        f'<div class="mivo-msg-avatar">'
                        f'{esc(sender["username"][:1].upper())}</div>')
                    bubble = (f'<div class="mivo-bubble">{body}'
                              f'<div class="mivo-when">{when}{ticks}</div></div>')
                    row = (bubble + sender_avatar) if mine else (sender_avatar + bubble)
                    st.markdown(f'<div class="mivo-row {side}">{row}</div>',
                                unsafe_allow_html=True)
                    if msg["type"] == "file":
                        kind = media_kind(msg)
                        if kind in PREVIEW_LIMITS and \
                                (msg["file_size"] or 0) <= PREVIEW_LIMITS[kind]:
                            data = cached_file_bytes(id(db), me["id"], msg["id"])
                            if data:
                                if kind == "image":
                                    st.image(data, width=340)
                                elif kind == "video":
                                    st.video(data)
                                else:
                                    st.audio(data)
                        st.download_button(
                            t("download", name=msg["file_name"]),
                            data=(lambda mid=msg["id"]: db.file_data(me["id"], mid))
                            if _LAZY_DOWNLOAD else db.file_data(me["id"], msg["id"]),
                            file_name=msg["file_name"],
                            key=f"download-{msg['id']}")

        render_conversation()

        with st.expander(t("send_media")):
            uploaded_files = st.file_uploader(
                t("choose_files"), accept_multiple_files=True,
                key=f"uploader-{st.session_state.uploader_counter}")
            if uploaded_files:
                valid, problems = [], []
                for f in uploaded_files:
                    if f.size == 0:
                        problems.append(t("empty_file", name=f.name))
                    elif f.size > MAX_FILE_SIZE:
                        problems.append(t("too_big", name=f.name,
                                          size=human_size(f.size)))
                    else:
                        valid.append(f)
                for problem in problems:
                    st.error(problem + t("not_sent"))
                if valid:
                    st.caption(t("ready_files", files=", ".join(
                        f"{f.name} ({human_size(f.size)})" for f in valid)))
                    label = (t("send_file") if len(valid) == 1
                             else t("send_n_files", n=len(valid)))
                    if st.button(label, type="primary", key="send_file_button",
                                 use_container_width=True):
                        for f in valid:
                            error = db.send_file(me["id"], selected_id,
                                                 f.name, f.getvalue(), f.type)
                            if error:
                                st.error(err_text(error))
                                break
                        st.session_state.uploader_counter += 1
                        st.rerun()
                st.caption(t("big_file_hint"))
            if hasattr(st, "audio_input"):
                voice = st.audio_input(t("record_voice"), key="voice_input")
                if voice is not None and st.button(
                        t("send_voice"), type="primary", key="send_voice_button",
                        use_container_width=True):
                    name = "vocale-" + datetime.now(CHAT_TZ).strftime(
                        "%Y%m%d-%H%M%S") + ".wav"
                    error = db.send_file(me["id"], selected_id, name,
                                         voice.getvalue(),
                                         getattr(voice, "type", None) or "audio/wav")
                    if error:
                        st.error(err_text(error))
                    else:
                        st.rerun()


        with st.form("send_message_form", clear_on_submit=True):
            col_text, col_send = st.columns([6, 1])
            with col_text:
                prompt = st.text_input(
                    t("write_to", name=friend["username"]),
                    key="chat_message_text", label_visibility="collapsed",
                    placeholder=t("write_to", name=friend["username"]))
            with col_send:
                send_clicked = st.form_submit_button(
                    "➤", type="primary", use_container_width=True)
        if send_clicked:
            text = (prompt or "").strip()[:4000]
            if text:
                error = db.send_message(me["id"], selected_id, text)
                if error:
                    st.error(err_text(error))
                else:
                    st.rerun()

# ----------------------------------------------------------------------
# Scheda Amici
# ----------------------------------------------------------------------
elif nav_index == 1:
    with st.expander(t("guide_open")):
        render_guide()
    with st.form("add_friend_form"):
        query = st.text_input(t("friend_query"), key="friend_query",
                              placeholder=t("friend_query_ph"))
        add_submitted = st.form_submit_button(
            t("send_request"), type="primary", use_container_width=True)
    if add_submitted:
        target = db.find_user(query)
        if not target:
            st.error(t("user_not_found"))
        else:
            error = db.send_friend_request(me["id"], target["id"])
            if error:
                st.warning(err_text(error))
            else:
                st.session_state.flash = t("request_sent",
                                           name=target["username"])
                st.rerun()

    @st.fragment(run_every=5)
    def render_friend_lists():
        # dati freschi dal database: le richieste in arrivo compaiono
        # da sole, senza ricaricare la pagina
        friends = db.friends(me["id"])
        incoming = db.pending_incoming(me["id"])
        outgoing = db.pending_outgoing(me["id"])
        if incoming:
            st.subheader(t("incoming"))
            for req in incoming:
                st.markdown(friend_row_html(req, req["email"]),
                            unsafe_allow_html=True)
                col_a, col_r = st.columns(2)
                with col_a:
                    if st.button(t("accept", name=req["username"]),
                                 key=f"accept-{req['friendship_id']}",
                                 type="primary", use_container_width=True):
                        db.respond_request(me["id"], req["friendship_id"], True)
                        st.session_state.flash = t("now_friends",
                                                   name=req["username"])
                        st.rerun()
                with col_r:
                    if st.button(t("reject", name=req["username"]),
                                 key=f"reject-{req['friendship_id']}",
                                 use_container_width=True):
                        db.respond_request(me["id"], req["friendship_id"], False)
                        st.rerun()

        if outgoing:
            st.subheader(t("outgoing"))
            for req in outgoing:
                st.markdown(friend_row_html(req, t("waiting")),
                            unsafe_allow_html=True)
                if st.button(t("cancel_request", name=req["username"]),
                             key=f"cancel-{req['friendship_id']}"):
                    db.remove_friendship(me["id"], req["friendship_id"])
                    st.rerun()

        st.subheader(t("your_friends", n=len(friends)))
        if not friends:
            st.caption(t("no_friends"))
        for f in friends:
            sub = t("online_now") if f["online"] else f["email"]
            st.markdown(friend_row_html(f, sub), unsafe_allow_html=True)
            col_chat, col_remove = st.columns(2)
            with col_chat:
                if st.button(t("chat_button", name=f["username"]),
                             key=f"chat-{f['id']}", use_container_width=True):
                    st.session_state.selected_friend_id = f["id"]
                    st.session_state.flash = t("chat_ready", name=f["username"])
                    st.rerun()
            with col_remove:
                if st.button(t("remove", name=f["username"]),
                             key=f"remove-{f['friendship_id']}",
                             use_container_width=True):
                    db.remove_friendship(me["id"], f["friendship_id"])
                    st.rerun()

    render_friend_lists()


# ----------------------------------------------------------------------
# Scheda Armadio Intelligente
# ----------------------------------------------------------------------
elif nav_index == 2:
    md_html("""
    <div class="mivo-section">
      <h3>👕 Armadio Intelligente</h3>
      <div class="sub">Fotografa i tuoi vestiti una volta: MIVO ti propone
      l'outfit in base a temperatura e occasione, e ti avvisa se stai
      per comprare un doppione.</div>
    </div>
    """)
    items = db.wardrobe_list(me["id"])
    categories = ["Maglietta", "Camicia", "Felpa", "Giacca", "Pantaloni",
                  "Jeans", "Shorts", "Gonna", "Vestito", "Scarpe",
                  "Cappello", "Accessori"]
    seasons = ["tutto", "estate", "inverno", "mezza stagione"]

    st.markdown("#### ✨ Outfit di oggi")
    col_temp, col_occ, col_rain = st.columns(3)
    with col_temp:
        temp = st.slider("Temperatura fuori (°C)", -5, 40, 18,
                         key="wardrobe_temp")
    with col_occ:
        occasion = st.selectbox("Occasione",
                                ["Ogni giorno", "Scuola/Lavoro", "Elegante",
                                 "Sport", "Uscita serale"],
                                key="wardrobe_occasion")
    with col_rain:
        rain = st.toggle("🌧️ Piove", key="wardrobe_rain")
    if st.button("Genera outfit", type="primary", key="gen_outfit",
                 use_container_width=True):
        if not items:
            st.info("L'armadio è vuoto: aggiungi i primi vestiti qui sotto.")
        else:
            import random as _random
            rng = _random.Random()
            def pick(cats):
                pool = [i for i in items if i["category"] in cats]
                return rng.choice(pool) if pool else None
            if temp >= 26:
                plan = [pick(["Maglietta", "Camicia"]),
                        pick(["Shorts", "Gonna", "Pantaloni"]),
                        pick(["Scarpe"])]
                advice = "Caldo: tessuti leggeri e colori chiari."
            elif temp >= 18:
                plan = [pick(["Maglietta", "Camicia", "Felpa"]),
                        pick(["Jeans", "Pantaloni", "Gonna"]),
                        pick(["Scarpe"])]
                advice = "Temperatura mite: outfit equilibrato."
            elif temp >= 10:
                plan = [pick(["Felpa", "Camicia"]), pick(["Giacca"]),
                        pick(["Jeans", "Pantaloni"]), pick(["Scarpe"])]
                advice = "Fresco: aggiungi uno strato sopra."
            else:
                plan = [pick(["Felpa"]), pick(["Giacca"]),
                        pick(["Jeans", "Pantaloni"]), pick(["Scarpe"]),
                        pick(["Cappello", "Accessori"])]
                advice = "Freddo: copriti bene, strati caldi."
            if occasion == "Elegante":
                elegant = pick(["Camicia", "Vestito"])
                if elegant:
                    plan[0] = elegant
                advice += " Tocco elegante per l'occasione."
            if rain:
                advice += " Piove: giacca impermeabile e scarpe chiuse."
            chips = "".join(
                f'<span class="outfit-chip">{esc(i["category"])}: '
                f'{esc(i["name"])}</span>' for i in plan if i)
            md_html(f'<div class="mivo-section"><h3>Outfit per '
                    f'{esc(occasion.lower())} · {temp}°C</h3>'
                    f'<div class="sub">{esc(advice)}</div>'
                    f'<div class="outfit-strip">{chips}</div></div>')
            missing = [c for c, i in zip(
                ["sopra", "sotto", "scarpe"], plan) if not i]
            if missing:
                st.caption("Nell'armadio manca qualcosa per completare "
                           "l'outfit: aggiungi altri capi qui sotto.")

    st.markdown("#### ➕ Aggiungi un capo")
    with st.form("wardrobe_add_form", clear_on_submit=True):
        col_name, col_cat = st.columns(2)
        with col_name:
            w_name = st.text_input("Nome", key="w_name",
                                   placeholder="Es. Felpa nera con cappuccio")
        with col_cat:
            w_category = st.selectbox("Categoria", categories, key="w_cat")
        col_color, col_season = st.columns(2)
        with col_color:
            w_color = st.text_input("Colore", key="w_color",
                                    placeholder="Es. nero")
        with col_season:
            w_season = st.selectbox("Stagione", seasons, key="w_season")
        w_photo = st.file_uploader("Foto del capo (facoltativa)",
                                   type=["png", "jpg", "jpeg", "webp"],
                                   key="w_photo")
        w_submitted = st.form_submit_button("Aggiungi all'armadio",
                                            type="primary",
                                            use_container_width=True)
    if w_submitted:
        if not w_name.strip():
            st.error("Dai un nome al capo.")
        else:
            duplicate = [i for i in items
                         if i["category"] == w_category
                         and (i.get("color") or "").strip().lower()
                         == w_color.strip().lower() and w_color.strip()]
            db.wardrobe_add(
                me["id"], w_name.strip(), w_category, w_color.strip(),
                w_season,
                w_photo.getvalue() if w_photo else None,
                (w_photo.type if w_photo else None))
            if duplicate:
                st.session_state.flash = (
                    f"⚠️ Attenzione doppione: hai già "
                    f"{len(duplicate)} {w_category.lower()} "
                    f"di colore {w_color.strip()} nell'armadio!")
            else:
                st.session_state.flash = f"{w_name.strip()} aggiunto!"
            st.rerun()

    st.markdown(f"#### 🧺 I tuoi capi ({len(items)})")
    if not items:
        st.caption("Nessun capo ancora. Aggiungi i primi qui sopra.")
    for start in range(0, len(items), 3):
        cols = st.columns(3)
        for col, item in zip(cols, items[start:start + 3]):
            with col:
                if item.get("photo"):
                    b64 = base64.b64encode(bytes(item["photo"])).decode()
                    mime = item.get("photo_mime") or "image/png"
                    img = f'<img src="data:{mime};base64,{b64}" alt="">'
                else:
                    img = ('<div style="height:150px;display:flex;'
                           'align-items:center;justify-content:center;'
                           'font-size:54px;background:var(--accent-soft);'
                           'border-radius:14px">👕</div>')
                md_html(f'<div class="wardrobe-card">{img}'
                        f'<div class="name">{esc(item["name"])}</div>'
                        f'<div class="meta">{esc(item["category"])}'
                        f'{(" · " + esc(item["color"])) if item.get("color") else ""}'
                        f' · {esc(item.get("season") or "tutto")}</div></div>')
                if st.button("Elimina", key=f"w_del_{item['id']}",
                             use_container_width=True):
                    db.wardrobe_delete(me["id"], item["id"])
                    st.rerun()

# ----------------------------------------------------------------------
# Scheda Profilo e impostazioni
# ----------------------------------------------------------------------
elif nav_index == 3:
    st.caption(t("db_online_note") if db.is_postgres else t("db_local_note"))

    render_settings("profile")

    st.subheader(t("profile_photo"))
    photo = st.file_uploader(t("choose_photo"), type=["png", "jpg", "jpeg", "webp"],
                             key="profile_photo_upload")
    if photo is not None:
        if photo.size > 2 * 1024 * 1024:
            st.error(t("photo_too_big"))
        elif st.button(t("save_photo"), type="primary", key="save_photo_button"):
            mime = photo.type or "image/png"
            db.set_avatar(me["id"], photo.getvalue(), mime)
            st.session_state.user["avatar"] = photo.getvalue()
            st.session_state.user["avatar_mime"] = mime
            st.session_state.flash = t("photo_saved")
            st.rerun()
    if me.get("avatar") and st.button(t("remove_photo"), key="remove_photo_button"):
        db.set_avatar(me["id"], None, None)
        st.session_state.user["avatar"] = None
        st.session_state.user["avatar_mime"] = None
        st.rerun()

    st.subheader(t("change_password"))
    with st.form("change_password_form"):
        current = st.text_input(t("current_password"), type="password",
                                key="current_password")
        new = st.text_input(t("new_password"), type="password",
                            key="new_password")
        new2 = st.text_input(t("repeat_new_password"), type="password",
                             key="new_password2")
        changed = st.form_submit_button(t("change_password"),
                                        use_container_width=True)
    if changed:
        if new != new2:
            st.error(t("passwords_differ"))
        else:
            error = db.change_password(me["id"], current, new)
            if error:
                st.error(err_text(error))
            else:
                st.success(t("password_changed"))

    st.subheader(t("delete_account"))
    st.caption(t("delete_note"))
    with st.form("delete_account_form"):
        delete_password = st.text_input(t("delete_password"), type="password",
                                        key="delete_password")
        confirm = st.checkbox(t("delete_confirm"), key="delete_confirm")
        deleted = st.form_submit_button(t("delete_button"),
                                        use_container_width=True)
    if deleted:
        if not confirm:
            st.warning(t("delete_check"))
        else:
            error = db.delete_account(me["id"], delete_password)
            if error:
                st.error(err_text(error))
            else:
                st.session_state.user = None
                st.session_state.flash = t("account_deleted")
                st.rerun()
