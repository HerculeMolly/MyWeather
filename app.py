import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
import math
import random
import time
from urllib.parse import quote
from zoneinfo import ZoneInfo
import requests
import streamlit as st
import streamlit.components.v1 as components

# 1. Page Configuration & Pre-Boot Styling
st.set_page_config(
    page_title="MyWeather — 24h Rolling Forecast", page_icon="🌤️", layout="centered"
)

st.markdown(
    """
    <style>
    html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
        background-color: #161616 !important;
        color: #ffffff !important;
    }
    header, .stAppHeader, #MainMenu, footer {
        display: none !important;
        visibility: hidden !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Handle instant cache-clear refresh trigger from header button
if "refresh" in st.query_params:
    st.cache_data.clear()
    del st.query_params["refresh"]
    st.rerun()

# 2. Persistent State Defaults & Startup Loaders
DEFAULT_GRAPH_ORDER = ["temp", "precip_hum", "wind", "vis", "press", "uv_pollen"]

if "unit_temp" not in st.session_state:
    st.session_state.unit_temp = "C"
if "unit_wind" not in st.session_state:
    st.session_state.unit_wind = "mph"
if "lang" not in st.session_state:
    st.session_state.lang = "en"
if "active_expander" not in st.session_state:
    st.session_state.active_expander = None
if "swap_locs" not in st.session_state:
    st.session_state.swap_locs = st.query_params.get("swap_locs", "0") == "1"
if "preferred_source" not in st.session_state:
    st.session_state.preferred_source = "open_meteo"
if "has_seen_splash" not in st.session_state:
    st.session_state.has_seen_splash = False
if "pending_loc_choices" not in st.session_state:
    st.session_state.pending_loc_choices = None
if "pending_nick1" not in st.session_state:
    st.session_state.pending_nick1 = ""
if "pending_is_loc2" not in st.session_state:
    st.session_state.pending_is_loc2 = False

# Load Saved Location Nicknames from Query Params if present
if "saved_locs_json" in st.query_params:
    try:
        parsed = json.loads(st.query_params["saved_locs_json"])
        if isinstance(parsed, dict):
            st.session_state.saved_locs = parsed
    except Exception:
        if "saved_locs" not in st.session_state:
            st.session_state.saved_locs = {}
elif "saved_locs" not in st.session_state:
    st.session_state.saved_locs = {}

# Load Graph Order from Query Params if present
if "g_order" in st.query_params:
    raw_order = st.query_params["g_order"].split(",")
    valid_order = [g for g in raw_order if g in DEFAULT_GRAPH_ORDER]
    for g in DEFAULT_GRAPH_ORDER:
        if g not in valid_order:
            valid_order.append(g)
    st.session_state.graph_order = valid_order
elif "graph_order" not in st.session_state:
    st.session_state.graph_order = list(DEFAULT_GRAPH_ORDER)

# Load 2nd Location & Toggle State from Query Params immediately at startup if present
if "loc2_lat" in st.query_params and "loc2_lon" in st.query_params:
    try:
        st.session_state.loc2 = {
            "lat": float(st.query_params["loc2_lat"]),
            "lon": float(st.query_params["loc2_lon"]),
            "name": st.query_params.get("loc2_name", "2nd Location"),
        }
        st.session_state.loc2_enabled = st.query_params.get("loc2_en", "1") == "1"
    except Exception:
        st.session_state.loc2 = None
        st.session_state.loc2_enabled = True
elif "loc2" not in st.session_state:
    st.session_state.loc2 = None
    st.session_state.loc2_enabled = True

# Primary Geolocation & Persistent State
if "lat" in st.query_params and "lon" in st.query_params:
    try:
        st.session_state.lat = float(st.query_params["lat"])
        st.session_state.lon = float(st.query_params["lon"])
        st.session_state.city = st.query_params.get("city", "Custom Location")
    except Exception:
        pass

if "lat" not in st.session_state:
    try:
        res = requests.get("https://ipapi.co/json/", timeout=2.0)
        if res.status_code == 200:
            data = res.json()
            if "latitude" in data and "longitude" in data:
                st.session_state.lat = float(data["latitude"])
                st.session_state.lon = float(data["longitude"])
                st.session_state.city = data.get("city", data.get("region", "Current Location"))
                country_code = data.get("country_code", "GB")
                if country_code not in ["GB", "US"]:
                    st.session_state.unit_wind = "km/h"
                if country_code == "US":
                    st.session_state.unit_temp = "F"
    except Exception:
        pass

if "lat" not in st.session_state:
    st.session_state.lat = 52.5583
    st.session_state.lon = -0.1319
    st.session_state.city = "Whittlesey"

base_lat = st.session_state.lat
base_lon = st.session_state.lon
base_city = st.session_state.city

# Determine Effective Locations based on Swap toggle
if st.session_state.swap_locs and st.session_state.loc2:
    lat = st.session_state.loc2["lat"]
    lon = st.session_state.loc2["lon"]
    city_name = st.session_state.loc2["name"]
    effective_loc2 = {"lat": base_lat, "lon": base_lon, "name": base_city}
else:
    lat = base_lat
    lon = base_lon
    city_name = base_city
    effective_loc2 = st.session_state.loc2

# LocalStorage Sync Bridge (Locations, Nicknames, Graph Order)
loc2_js_lat = str(st.session_state.loc2["lat"]) if st.session_state.loc2 else ""
loc2_js_lon = str(st.session_state.loc2["lon"]) if st.session_state.loc2 else ""
loc2_js_name = st.session_state.loc2["name"].replace('"', '\\"') if st.session_state.loc2 else ""
loc2_js_en = "1" if st.session_state.loc2_enabled else "0"
has_loc2_url = "true" if ("loc2_lat" in st.query_params) else "false"
has_loc1_url = "true" if ("lat" in st.query_params) else "false"
g_order_str = ",".join(st.session_state.graph_order)
has_gorder_url = "true" if ("g_order" in st.query_params) else "false"
saved_locs_str = json.dumps(st.session_state.saved_locs)
has_saved_url = "true" if ("saved_locs_json" in st.query_params) else "false"

components.html(
    f"""
    <script>
    (function() {{
        const p = window.parent;
        const url = new URL(p.location.href);
        let changed = false;

        if ({has_loc1_url}) {{
            localStorage.setItem('mw_lat', url.searchParams.get('lat'));
            localStorage.setItem('mw_lon', url.searchParams.get('lon'));
            localStorage.setItem('mw_city', url.searchParams.get('city') || '');
        }} else if (localStorage.getItem('mw_lat') && localStorage.getItem('mw_lon')) {{
            url.searchParams.set('lat', localStorage.getItem('mw_lat'));
            url.searchParams.set('lon', localStorage.getItem('mw_lon'));
            if (localStorage.getItem('mw_city')) url.searchParams.set('city', localStorage.getItem('mw_city'));
            changed = true;
        }}

        if ({has_loc2_url}) {{
            localStorage.setItem('mw_loc2_lat', "{loc2_js_lat}");
            localStorage.setItem('mw_loc2_lon', "{loc2_js_lon}");
            localStorage.setItem('mw_loc2_name', "{loc2_js_name}");
            localStorage.setItem('mw_loc2_en', "{loc2_js_en}");
        }} else if (localStorage.getItem('mw_loc2_lat') && localStorage.getItem('mw_loc2_lon')) {{
            url.searchParams.set('loc2_lat', localStorage.getItem('mw_loc2_lat'));
            url.searchParams.set('loc2_lon', localStorage.getItem('mw_loc2_lon'));
            if (localStorage.getItem('mw_loc2_name')) url.searchParams.set('loc2_name', localStorage.getItem('mw_loc2_name'));
            url.searchParams.set('loc2_en', localStorage.getItem('mw_loc2_en') || '1');
            changed = true;
        }}

        if ({has_gorder_url}) {{
            localStorage.setItem('mw_g_order', "{g_order_str}");
        }} else if (localStorage.getItem('mw_g_order')) {{
            url.searchParams.set('g_order', localStorage.getItem('mw_g_order'));
            changed = true;
        }}

        if ({has_saved_url}) {{
            localStorage.setItem('mw_saved_locs', {json.dumps(saved_locs_str)});
        }} else if (localStorage.getItem('mw_saved_locs')) {{
            url.searchParams.set('saved_locs_json', localStorage.getItem('mw_saved_locs'));
            changed = true;
        }}

        if (changed) {{
            p.location.replace(url.toString());
        }}
    }})();
    </script>
    """,
    height=0,
    width=0,
)

# 3. Lightweight Multilingual Dictionary
TRANSLATIONS = {
    "en": {
        "loc1_head": "Primary Location",
        "loc2_head": "2nd Location Overlay (Dotted Line)",
        "loc_placeholder": "City, UK Postcode, or Lat,Lon",
        "nick_placeholder": "Optional Nickname (e.g. Home, Harry)",
        "saved_head": "Saved Nicknames",
        "set_btn": "Set Location",
        "clear_btn": "Clear 2nd Location",
        "reset_btn": "Reset Default",
        "toggle_loc2": "Show 2nd Location Overlays",
        "swap_label": "Swap Locations",
        "units_head": "Units, Lang & Graph Order (Top 4 Main)",
        "graphs": {
            "temp": "Temp & Feels",
            "precip_hum": "Rain & Humid",
            "wind": "Wind & Gusts",
            "vis": "Visibility",
            "press": "Pressure",
            "uv_pollen": "UV & Pollen",
        },
        "guide_md": """
* **Temp / Feels-Like:** Red line is air temp; orange line & delta pill show feels-like variance. Shaded blue band highlights freezing ($0^\\circ\\text{C}$) conditions.
* **Precip / Humidity:** Blue curve shows rain probability & peak mm/hr; teal line tracks humidity.
* **Wind:** Slate grey lines track speed and gusts with direction arrows.
* **Visibility:** Teal gradient highlights tracking haze and hazard thresholds.
* **Pressure / UV / Pollen:** Supplemental environmental metrics.
        """,
    },
    "fr": {
        "loc1_head": "Lieu Principal",
        "loc2_head": "2e Lieu Superposé",
        "loc_placeholder": "Ville, Code Postal ou Lat,Lon",
        "nick_placeholder": "Surnom optionnel (ex. Maison, Harry)",
        "saved_head": "Lieux Enregistrés",
        "set_btn": "Définir",
        "clear_btn": "Effacer 2e Lieu",
        "reset_btn": "Réinitialiser",
        "toggle_loc2": "Afficher les courbes du 2e lieu",
        "swap_label": "Inverser les emplacements",
        "units_head": "Unités, Langue & Ordre (4 Principaux)",
        "graphs": {
            "temp": "Temp & Ressenti",
            "precip_hum": "Pluie & Humidité",
            "wind": "Vent & Rafales",
            "vis": "Visibilité",
            "press": "Pression",
            "uv_pollen": "UV & Pollen",
        },
        "guide_md": """
* **Température & Ressenti :** Ligne rouge (réel) & orange (ressenti).
* **Précipitations & Humidité :** Risque de pluie, cumul mm/h & taux d'humidité.
* **Vent :** Vitesse, rafales et orientation.
* **Visibilité :** Suivi des seuils de brume et de brouillard.
        """,
    },
    "de": {
        "loc1_head": "Hauptstandort",
        "loc2_head": "2. Standort-Overlay",
        "loc_placeholder": "Weltstadt, PLZ oder Lat,Lon",
        "nick_placeholder": "Spitzname optional (z.B. Zuhause, Harry)",
        "saved_head": "Gespeicherte Orte",
        "set_btn": "Speichern",
        "clear_btn": "Löschen",
        "reset_btn": "Zurücksetzen",
        "toggle_loc2": "2. Standort einblenden",
        "swap_label": "Standorte tauschen",
        "units_head": "Einheiten, Sprache & Folge (Top 4)",
        "graphs": {
            "temp": "Temp & Gefühlt",
            "precip_hum": "Regen & Feuchte",
            "wind": "Wind & Böen",
            "vis": "Sichtweite",
            "press": "Luftdruck",
            "uv_pollen": "UV & Pollen",
        },
        "guide_md": """
* **Temperatur:** Rot = Lufttemperatur, Orange = Gefühlt.
* **Niederschlag & Feuchte:** Regenwahrscheinlichkeit & Luftfeuchtigkeit.
* **Wind:** Geschwindigkeit, Böen & Windrichtung.
* **Sichtweite:** Horizontale Sicht und Warnschwellen.
        """,
    },
    "es": {
        "loc1_head": "Ubicación Principal",
        "loc2_head": "2ª Ubicación",
        "loc_placeholder": "Ciudad Global, Código Postal o Lat,Lon",
        "nick_placeholder": "Apodo opcional (ej. Casa, Harry)",
        "saved_head": "Ubicaciones Guardadas",
        "set_btn": "Guardar",
        "clear_btn": "Quitar",
        "reset_btn": "Restablecer",
        "toggle_loc2": "Mostrar superposición 2ª ubicación",
        "swap_label": "Intercambiar ubicaciones",
        "units_head": "Unidades, Idioma y Orden (Top 4)",
        "graphs": {
            "temp": "Temp y Sens.",
            "precip_hum": "Lluvia y Hum.",
            "wind": "Viento y Ráf.",
            "vis": "Visibilidad",
            "press": "Presión",
            "uv_pollen": "UV y Polen",
        },
        "guide_md": """
* **Temperatura:** Roja = real; naranja = sensación térmica.
* **Precipitación y Humedad:** Probabilidad de lluvia y humedad relativa.
* **Viento:** Velocidad, ráfagas y dirección.
* **Visibilidad:** Seguimiento de calima y niebla.
        """,
    },
}

T = TRANSLATIONS.get(st.session_state.lang, TRANSLATIONS["en"])

# 4. Shared WashDry CSS Architecture & Scrollable Expanders (High-Contrast Dark Theme Fixed)
st.markdown(
    """
    <style>
    .block-container {
        padding-top: 0.1rem;
        padding-bottom: 0.05rem;
        max-width: 600px;
        margin: 0 auto;
    }
    
    /* Splash Screen Styling */
    .splash-container {
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        align-items: center;
        height: 82vh;
        width: 100%;
        background-color: #161616;
        color: #ffffff;
        padding: 20px 14px;
        box-sizing: border-box;
        border-radius: 8px;
        border: 1px solid rgba(128,128,128,0.3);
        font-family: -apple-system, BlinkMacSystemFont, sans-serif;
    }
    .splash-half {
        display: flex;
        align-items: center;
        gap: 12px;
        width: 100%;
        padding: 12px 16px;
        background: rgba(255,255,255,0.03);
        border-radius: 6px;
    }
    .splash-half.top { justify-content: flex-start; }
    .splash-half.bottom { justify-content: flex-end; }
    
    .chat-bubble {
        position: relative;
        background: #2d2d2d;
        border: 1px solid rgba(255,255,255,0.2);
        padding: 9px 13px;
        border-radius: 8px;
        font-size: 0.86rem;
        font-weight: 600;
        max-width: 76%;
        box-shadow: 0 4px 12px rgba(0,0,0,0.4);
        animation: popIn 0.22s ease-out forwards;
    }
    .chat-bubble.summer-tint {
        border-color: rgba(243, 156, 18, 0.45);
    }
    .chat-bubble.winter-tint {
        border-color: rgba(59, 130, 246, 0.45);
    }
    
    @keyframes popIn {
        from { opacity: 0; transform: translateY(4px) scale(0.97); }
        to { opacity: 1; transform: translateY(0) scale(1); }
    }

    .st-key-top_nav_bar div[data-testid="stHorizontalBlock"] {
        display: flex !important;
        flex-direction: row !important;
        flex-wrap: nowrap !important;
        gap: 6px !important;
        width: 100% !important;
        align-items: center !important;
        margin-bottom: -6px !important;
    }
    .st-key-top_nav_bar div[data-testid="stColumn"] {
        flex: 0 0 calc(25% - 4.5px) !important;
        width: calc(25% - 4.5px) !important;
        min-width: 0 !important;
        max-width: calc(25% - 4.5px) !important;
    }
    .st-key-top_nav_bar button {
        width: 100% !important;
        white-space: nowrap !important;
        overflow: hidden !important;
        text-overflow: ellipsis !important;
        font-size: 1.05rem !important;
        padding: 1px 2px !important;
        min-height: 30px !important;
        height: 30px !important;
        background-color: #262626 !important;
        color: #ffffff !important;
        border: 1px solid rgba(255,255,255,0.2) !important;
    }

    /* Scrollable Expander Containers */
    .st-key-loc_box, .st-key-units_box, .st-key-guide_box {
        background-color: #1e1e1e !important;
        color: #ffffff !important;
        border: 1px solid rgba(128,128,128,0.5) !important;
        border-radius: 6px !important;
        padding: 8px 10px !important;
        margin-top: 2px !important;
        margin-bottom: 4px !important;
        box-shadow: 0 10px 25px rgba(0,0,0,0.5) !important;
        width: 100% !important;
        max-height: 330px !important;
        overflow-y: auto !important;
        box-sizing: border-box !important;
    }
    .st-key-loc_box p, .st-key-loc_box span, .st-key-loc_box div, .st-key-loc_box label,
    .st-key-units_box p, .st-key-units_box span, .st-key-units_box div, .st-key-units_box label,
    .st-key-guide_box p, .st-key-guide_box li, .st-key-guide_box strong {
        color: #ffffff !important;
    }
    /* Explicit Dark Inputs & Buttons inside Expanders (Prevents White-on-White) */
    .st-key-loc_box input, .st-key-loc_box [data-baseweb="input"], .st-key-loc_box [data-baseweb="base-input"] {
        background-color: #2d2d2d !important;
        color: #ffffff !important;
        -webkit-text-fill-color: #ffffff !important;
        caret-color: #ffffff !important;
        border-color: rgba(255,255,255,0.28) !important;
    }
    .st-key-loc_box input::placeholder {
        color: rgba(255,255,255,0.55) !important;
        -webkit-text-fill-color: rgba(255,255,255,0.55) !important;
    }
    .st-key-loc_box button, .st-key-units_box button {
        background-color: #2d2d2d !important;
        color: #ffffff !important;
        border: 1px solid rgba(255,255,255,0.28) !important;
    }
    .st-key-loc_box button p, .st-key-units_box button p {
        color: #ffffff !important;
    }
    .st-key-loc_box [data-testid="stForm"] {
        border: 1px solid rgba(255,255,255,0.14) !important;
        background-color: rgba(255,255,255,0.02) !important;
        padding: 8px !important;
        border-radius: 6px !important;
        margin-bottom: 6px !important;
    }

    /* Compact Saved Nickname Rows */
    div[class*="st-key-saved_row_"] div[data-testid="stHorizontalBlock"] {
        display: flex !important;
        flex-direction: row !important;
        flex-wrap: nowrap !important;
        align-items: center !important;
        gap: 4px !important;
        width: 100% !important;
        margin-bottom: -10px !important;
    }
    div[class*="st-key-saved_row_"] div[data-testid="stColumn"]:nth-child(1) {
        flex: 0 0 calc(50% - 4px) !important;
        width: calc(50% - 4px) !important;
        min-width: 0 !important;
        max-width: calc(50% - 4px) !important;
    }
    div[class*="st-key-saved_row_"] div[data-testid="stColumn"]:nth-child(2),
    div[class*="st-key-saved_row_"] div[data-testid="stColumn"]:nth-child(3) {
        flex: 0 0 calc(17% - 2px) !important;
        width: calc(17% - 2px) !important;
        min-width: 0 !important;
        max-width: calc(17% - 2px) !important;
    }
    div[class*="st-key-saved_row_"] div[data-testid="stColumn"]:nth-child(4) {
        flex: 0 0 calc(16% - 2px) !important;
        width: calc(16% - 2px) !important;
        min-width: 0 !important;
        max-width: calc(16% - 2px) !important;
    }
    div[class*="st-key-saved_row_"] button {
        min-height: 24px !important;
        height: 24px !important;
        padding: 0px 2px !important;
        font-size: 0.72rem !important;
        line-height: 1 !important;
        width: 100% !important;
    }

    .st-key-units_selects div[data-testid="stHorizontalBlock"] {
        display: flex !important;
        flex-direction: row !important;
        flex-wrap: nowrap !important;
        gap: 6px !important;
        width: 100% !important;
    }
    .st-key-units_selects div[data-testid="stColumn"] {
        flex: 0 0 calc(33.33% - 4px) !important;
        width: calc(33.33% - 4px) !important;
        min-width: 0 !important;
        max-width: calc(33.33% - 4px) !important;
    }
    .st-key-units_box div[data-testid="stSelectbox"] {
        margin-bottom: -10px !important;
    }
    .st-key-units_box div[data-testid="stSelectbox"] label {
        font-size: 0.7rem !important;
        min-height: 0 !important;
        margin-bottom: 1px !important;
    }
    .st-key-units_box div[data-testid="stSelectbox"] div[data-baseweb="select"] > div {
        min-height: 26px !important;
        height: 26px !important;
        font-size: 0.78rem !important;
        padding-top: 0 !important;
        padding-bottom: 0 !important;
        padding-left: 6px !important;
        padding-right: 4px !important;
        background-color: #2d2d2d !important;
        color: #ffffff !important;
    }

    div[class*="st-key-sort_row_"] div[data-testid="stHorizontalBlock"] {
        display: flex !important;
        flex-direction: row !important;
        flex-wrap: nowrap !important;
        align-items: center !important;
        gap: 4px !important;
        width: 100% !important;
        margin-bottom: -10px !important;
    }
    div[class*="st-key-sort_row_"] div[data-testid="stColumn"]:nth-child(1) {
        flex: 0 0 calc(62% - 4px) !important;
        width: calc(62% - 4px) !important;
        min-width: 0 !important;
        max-width: calc(62% - 4px) !important;
    }
    div[class*="st-key-sort_row_"] div[data-testid="stColumn"]:nth-child(2),
    div[class*="st-key-sort_row_"] div[data-testid="stColumn"]:nth-child(3) {
        flex: 0 0 calc(19% - 2px) !important;
        width: calc(19% - 2px) !important;
        min-width: 0 !important;
        max-width: calc(19% - 2px) !important;
    }
    div[class*="st-key-sort_row_"] button {
        min-height: 24px !important;
        height: 24px !important;
        padding: 0px !important;
        font-size: 0.75rem !important;
        line-height: 1 !important;
        width: 100% !important;
    }

    .stale-badge {
        background-color: rgba(217, 119, 6, 0.2);
        color: #b45309;
        border: 1px solid rgba(217, 119, 6, 0.5);
        padding: 0px 5px;
        border-radius: 4px;
    }

    .charts-wrapper {
        border: 1px solid rgba(128, 128, 128, 0.75);
        border-radius: 6px;
        overflow: hidden;
        margin-top: 2px;
        margin-bottom: 2px;
        background-color: rgba(128, 128, 128, 0.03);
    }

    .charts-desaturated {
        filter: saturate(35%) opacity(0.75);
    }

    .footer-container {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding-top: 2px;
        border-top: 1px solid rgba(128, 128, 128, 0.3);
        margin-top: 2px;
        margin-bottom: 2px;
    }
    .brand-text {
        display: flex;
        flex-direction: column;
        line-height: 1.15;
        text-align: right;
    }
    .brand-name {
        text-decoration: none;
        color: inherit;
        font-weight: 700;
        font-size: 0.85rem;
    }
    .brand-sub {
        font-size: 0.68rem;
        opacity: 0.8;
        font-weight: 600;
    }

    @media (min-width: 768px) {
        .block-container { max-width: 768px !important; padding-top: 0.8rem; }
        .footer-container { padding-top: 3px; margin-top: 2px; }
        .brand-name { font-size: 0.95rem !important; }
        .brand-sub { font-size: 0.75rem !important; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# 5. Smart API Router & Weather Fetchers
@st.cache_data(ttl=1800)
def fetch_open_meteo(latitude, longitude):
    url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={latitude}&longitude={longitude}"
        "&hourly=temperature_2m,apparent_temperature,relative_humidity_2m,precipitation_probability,"
        "precipitation,wind_speed_10m,wind_gusts_10m,wind_direction_10m,visibility,surface_pressure,uv_index"
        "&daily=sunrise,sunset&timezone=auto&forecast_days=2"
    )
    headers = {"User-Agent": "MyWeatherApp/1.0"}
    response = requests.get(url, headers=headers, timeout=2.0)
    response.raise_for_status()
    return response.json()


@st.cache_data(ttl=1800)
def fetch_met_norway(latitude, longitude):
    url = f"https://api.met.no/weatherapi/locationforecast/2.0/compact?lat={latitude}&lon={longitude}"
    headers = {"User-Agent": "MyWeatherApp/1.0 contact@herculemolly.co.uk"}
    response = requests.get(url, headers=headers, timeout=2.5)
    response.raise_for_status()
    j = response.json()
    timeseries = j["properties"]["timeseries"]

    times, temps, app_temps, hums, p_probs, precips = [], [], [], [], [], []
    winds, gusts, w_dirs, vis_list, press_list, uv_list = [], [], [], [], [], []

    for entry in timeseries:
        t_str = entry["time"].replace("Z", "")[:16]
        details = entry["data"]["instant"]["details"]
        next_1h = entry["data"].get("next_1_hours", {}).get("details", {})
        precip_amt = next_1h.get("precipitation_amount", 0.0)

        t_c = details.get("air_temperature", 15.0)
        rh = details.get("relative_humidity", 70.0)
        w_ms = details.get("wind_speed", 3.0)
        w_kmh = w_ms * 3.6
        e_hpa = (rh / 100.0) * 6.105 * math.exp((17.27 * t_c) / (237.7 + t_c))
        app_c = t_c + 0.33 * e_hpa - 0.70 * w_ms - 4.00

        times.append(t_str)
        temps.append(t_c)
        app_temps.append(round(app_c, 1))
        hums.append(rh)
        p_probs.append(100 if precip_amt > 0.1 else 10)
        precips.append(precip_amt)
        winds.append(w_kmh)
        gusts.append(details.get("wind_speed_of_gust", w_ms * 1.4) * 3.6)
        w_dirs.append(details.get("wind_from_direction", 180))
        vis_list.append(10000.0)
        press_list.append(details.get("air_pressure_at_sea_level", 1013.0))
        uv_list.append(1.0)

    return {
        "timezone": "UTC",
        "hourly": {
            "time": times,
            "temperature_2m": temps,
            "apparent_temperature": app_temps,
            "relative_humidity_2m": hums,
            "precipitation_probability": p_probs,
            "precipitation": precips,
            "wind_speed_10m": winds,
            "wind_gusts_10m": gusts,
            "wind_direction_10m": w_dirs,
            "visibility": vis_list,
            "surface_pressure": press_list,
            "uv_index": uv_list,
        },
        "daily": {"sunrise": [], "sunset": []},
    }


@st.cache_data(ttl=1800)
def fetch_air_quality(latitude, longitude):
    url = (
        f"https://air-quality-api.open-meteo.com/v1/air-quality?latitude={latitude}&longitude={longitude}"
        "&hourly=alder_pollen,birch_pollen,grass_pollen,mugwort_pollen,olive_pollen,ragweed_pollen"
        "&timezone=auto&forecast_days=2"
    )
    headers = {"User-Agent": "MyWeatherApp/1.0"}
    try:
        response = requests.get(url, headers=headers, timeout=2.5)
        if response.status_code == 200:
            return response.json()
    except Exception:
        pass
    return None


def get_weather_smart_router(latitude, longitude, preferred="open_meteo"):
    sources = [("open_meteo", fetch_open_meteo), ("norway", fetch_met_norway)]
    if preferred == "norway":
        sources = [("norway", fetch_met_norway), ("open_meteo", fetch_open_meteo)]

    for name, fn in sources:
        try:
            res = fn(latitude, longitude)
            if res and "hourly" in res:
                return res, False, name
        except Exception:
            continue

    for name, fn in sources:
        try:
            res = fn(latitude, longitude)
            if res and "hourly" in res:
                return res, False, name
        except Exception:
            continue

    return None, True, preferred


# 6. Natural Snappy Splash Sequence (No Artificial Delay)
def get_encoded_logo(filename, label, size_px=50):
    try:
        with open(filename, "rb") as f:
            encoded = base64.b64encode(f.read()).decode("utf-8")
            return f'<img src="data:image/png;base64,{encoded}" style="width:{size_px}px; height:auto; flex-shrink:0;" title="{label}"/>'
    except Exception:
        return f'<div style="border: 1.5px dashed rgba(128,128,128,0.4); border-radius: 50%; width: {size_px}px; height: {size_px}px; display: flex; align-items: center; justify-content: center; font-size: 0.5rem; opacity: 0.6; flex-shrink:0;" title="{label}">{label}</div>'


def render_splash_frame(placeholder, summer_logo, winter_logo, w_line1, s_line, w_line2=None, status_footer="LIVE API ROUTER"):
    w_bubble_2 = f'<div class="chat-bubble winter-tint">{w_line2}</div>' if w_line2 else ""
    placeholder.markdown(
        f"""
        <div class="splash-container">
            <div class="splash-half top">
                {summer_logo}
                <div class="chat-bubble summer-tint">{s_line}</div>
            </div>
            <div style="font-size:0.72rem; opacity:0.55; font-weight:700; letter-spacing:1.2px;">{status_footer}</div>
            <div class="splash-half bottom">
                <div style="display:flex; flex-direction:column; align-items:flex-end; gap:8px; width:100%;">
                    <div class="chat-bubble winter-tint">{w_line1}</div>
                    {w_bubble_2}
                </div>
                {winter_logo}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


if not st.session_state.has_seen_splash:
    logo_summer_splash = get_encoded_logo("logo_summer.png", "Summer", 50)
    logo_winter_splash = get_encoded_logo("logo_winter.png", "Winter", 50)
    splash_placeholder = st.empty()

    pref_src = st.session_state.preferred_source
    primary_label = "Open-Meteo" if pref_src == "open_meteo" else "MET Norway"
    backup_label = "MET Norway" if pref_src == "open_meteo" else "Open-Meteo"

    opening_winter = random.choice([
        f"Hello! Make it quick, {city_name} is freezing.",
        f"Brrr... checking {city_name} again?",
        f"Morning! Tell me {city_name} is warming up.",
    ])
    opening_summer = f"Reaching out to {primary_label} for {city_name}..."

    render_splash_frame(
        splash_placeholder,
        logo_summer_splash,
        logo_winter_splash,
        w_line1=opening_winter,
        s_line=opening_summer,
        status_footer=f"CONNECTING • {primary_label.upper()}",
    )

    with ThreadPoolExecutor(max_workers=2) as executor:
        weather_future = executor.submit(get_weather_smart_router, lat, lon, pref_src)
        aq_future = executor.submit(fetch_air_quality, lat, lon)

        start_ts = time.time()
        pivoted_ui = False

        while not weather_future.done():
            elapsed = time.time() - start_ts
            if elapsed >= 1.25 and not pivoted_ui:
                pivoted_ui = True
                render_splash_frame(
                    splash_placeholder,
                    logo_summer_splash,
                    logo_winter_splash,
                    w_line1=f"{primary_label} is taking its time...",
                    s_line=f"Pivoting to {backup_label}, hold tight...",
                    w_line2="Well hurry up, my whiskers are frosted!",
                    status_footer=f"FAST-FAIL PIVOT • {backup_label.upper()}",
                )
            time.sleep(0.10)

        data, is_stale, winning_source = weather_future.result()
        st.session_state.preferred_source = winning_source
        try:
            aq_data = aq_future.result(timeout=0.35)
        except Exception:
            aq_data = None

    st.session_state.has_seen_splash = True
    st.rerun()
else:
    data, is_stale, winning_source = get_weather_smart_router(lat, lon, st.session_state.preferred_source)
    st.session_state.preferred_source = winning_source
    aq_data = fetch_air_quality(lat, lon)

tz_name = data.get("timezone", "Europe/London") if data else "Europe/London"
try:
    tz = ZoneInfo(tz_name)
except Exception:
    tz = ZoneInfo("Europe/London")

now = datetime.now(tz)
timestamp_str = now.strftime("%H%M %d-%b-%y").lower()

if is_stale or not data or "hourly" not in data:
    is_stale = True
    base_time = now.replace(minute=0, second=0, microsecond=0)
    slice_times = [(base_time + timedelta(hours=i)).strftime("%Y-%m-%dT%H:00") for i in range(25)]
    slice_data = {
        "times": slice_times,
        "temp": [14.0] * 25,
        "feels": [12.5] * 25,
        "precip_prob": [10] * 25,
        "precip_mm": [0.0] * 25,
        "wind": [12.0] * 25,
        "gust": [18.0] * 25,
        "wind_dir": [220] * 25,
        "vis": [15.0] * 25,
        "hum": [72] * 25,
        "press": [1014] * 25,
        "uv": [2.0] * 25,
        "pollen": [2.0] * 25,
    }
    sunrise_hours = [7]
    sunset_hours = [17]
else:
    h_data = data["hourly"]
    all_times = h_data["time"]
    current_hour_prefix = now.strftime("%Y-%m-%dT%H")
    start_idx = 0
    for idx, t in enumerate(all_times):
        if t.startswith(current_hour_prefix):
            start_idx = idx
            break
    end_idx = min(start_idx + 25, len(all_times))

    def get_slice(key, default_val=0.0):
        arr = h_data.get(key, [default_val] * len(all_times))
        sliced = [arr[i] if arr[i] is not None else default_val for i in range(start_idx, end_idx)]
        while len(sliced) < 25:
            sliced.append(sliced[-1] if sliced else default_val)
        return sliced

    uv_raw = get_slice("uv_index", 0.0)

    pollen_raw = [2.0] * 25
    if aq_data and "hourly" in aq_data:
        aq_h = aq_data["hourly"]
        aq_times = aq_h.get("time", [])
        try:
            aq_start = 0
            for idx, t in enumerate(aq_times):
                if t.startswith(current_hour_prefix):
                    aq_start = idx
                    break
            aq_end = min(aq_start + 25, len(aq_times))

            alder = aq_h.get("alder_pollen", [0] * len(aq_times))
            birch = aq_h.get("birch_pollen", [0] * len(aq_times))
            grass = aq_h.get("grass_pollen", [0] * len(aq_times))
            mugwort = aq_h.get("mugwort_pollen", [0] * len(aq_times))
            olive = aq_h.get("olive_pollen", [0] * len(aq_times))
            ragweed = aq_h.get("ragweed_pollen", [0] * len(aq_times))

            pollen_combined = []
            for i in range(aq_start, aq_end):
                total = (
                    (alder[i] or 0)
                    + (birch[i] or 0)
                    + (grass[i] or 0)
                    + (mugwort[i] or 0)
                    + (olive[i] or 0)
                    + (ragweed[i] or 0)
                )
                pollen_combined.append(round(min(5.0, total / 20.0), 1))

            while len(pollen_combined) < 25:
                pollen_combined.append(pollen_combined[-1] if pollen_combined else 2.0)
            pollen_raw = pollen_combined
        except Exception:
            pass

    slice_data = {
        "times": get_slice("time", now.strftime("%Y-%m-%dT%H:00")),
        "temp": get_slice("temperature_2m", 15.0),
        "feels": get_slice("apparent_temperature", 14.0),
        "precip_prob": get_slice("precipitation_probability", 0),
        "precip_mm": get_slice("precipitation", 0.0),
        "wind": get_slice("wind_speed_10m", 10.0),
        "gust": get_slice("wind_gusts_10m", 15.0),
        "wind_dir": get_slice("wind_direction_10m", 180),
        "vis": [round(min(20.0, v / 1000.0), 2) for v in get_slice("visibility", 10000.0)],
        "hum": get_slice("relative_humidity_2m", 70),
        "press": [round(p) for p in get_slice("surface_pressure", 1013)],
        "uv": uv_raw,
        "pollen": pollen_raw,
    }

    sunrise_hours, sunset_hours = [], []
    daily = data.get("daily", {})
    for sr in daily.get("sunrise", []):
        if "T" in sr:
            sunrise_hours.append(int(sr.split("T")[1][:2]))
    for ss in daily.get("sunset", []):
        if "T" in ss:
            sunset_hours.append(int(ss.split("T")[1][:2]))
    if not sunrise_hours:
        sunrise_hours = [7]
    if not sunset_hours:
        sunset_hours = [17]

slice_data_2 = None
if effective_loc2 and st.session_state.loc2_enabled:
    d2, stale2, _ = get_weather_smart_router(effective_loc2["lat"], effective_loc2["lon"], st.session_state.preferred_source)
    if d2 and "hourly" in d2 and not stale2:
        h2 = d2["hourly"]
        t2 = h2["time"]
        s_idx2 = min(start_idx if not is_stale else 0, max(0, len(t2) - 25))
        e_idx2 = min(s_idx2 + 25, len(t2))

        def get_slice2(key, default_val=0.0):
            arr = h2.get(key, [default_val] * len(t2))
            sliced = [arr[i] if arr[i] is not None else default_val for i in range(s_idx2, e_idx2)]
            while len(sliced) < 25:
                sliced.append(sliced[-1] if sliced else default_val)
            return sliced

        slice_data_2 = {
            "temp": get_slice2("temperature_2m", 15.0),
            "precip_prob": get_slice2("precipitation_probability", 0),
            "wind": get_slice2("wind_speed_10m", 10.0),
            "vis": [round(min(20.0, v / 1000.0), 2) for v in get_slice2("visibility", 10000.0)],
            "hum": get_slice2("relative_humidity_2m", 70),
            "press": [round(p) for p in get_slice2("surface_pressure", 1013)],
            "uv": get_slice2("uv_index", 0.0),
        }

if st.session_state.unit_temp == "F":
    slice_data["temp"] = [round(c * 9 / 5 + 32, 1) for c in slice_data["temp"]]
    slice_data["feels"] = [round(c * 9 / 5 + 32, 1) for c in slice_data["feels"]]
    if slice_data_2:
        slice_data_2["temp"] = [round(c * 9 / 5 + 32, 1) for c in slice_data_2["temp"]]

if st.session_state.unit_wind == "mph":
    slice_data["wind"] = [round(k * 0.621371, 1) for k in slice_data["wind"]]
    slice_data["gust"] = [round(k * 0.621371, 1) for k in slice_data["gust"]]
    if slice_data_2:
        slice_data_2["wind"] = [round(k * 0.621371, 1) for k in slice_data_2["wind"]]
    slice_data["vis"] = [round(v * 0.621371, 2) for v in slice_data["vis"]]
    if slice_data_2:
        slice_data_2["vis"] = [round(v * 0.621371, 2) for v in slice_data_2["vis"]]

# 7. Header Row
badge_cls = "stale-badge" if is_stale else ""
loc2_pill_name = effective_loc2["name"] if effective_loc2 else ""
loc2_pill = (
    f'<span style="font-size:0.68rem; opacity:0.75; margin-left:6px;">⋯ {loc2_pill_name}</span>'
    if (effective_loc2 and st.session_state.loc2_enabled)
    else ""
)

logo_summer_html = get_encoded_logo("logo_summer.png", "Summer", 32)
logo_winter_html = get_encoded_logo("logo_winter.png", "Winter", 32)

st.markdown(
    f"""
    <div style="display: flex; align-items: center; justify-content: space-between; width: 100%; margin-bottom: 2px;">
        <div style="display: flex; flex-direction: column; min-width: 0; flex: 1;">
            <div style="display: flex; align-items: baseline; gap: 6px; white-space: nowrap;">
                <span style="font-size: 1.25rem; font-weight: 800; line-height: 1.1; letter-spacing: -0.3px;">MyWeather</span>
                <span class="{badge_cls}" style="font-size: 0.72rem; opacity: 0.8; font-weight: 700; letter-spacing: -0.2px;">{timestamp_str}</span>
                <a href="?refresh=1" target="_self" title="Refresh" style="font-size: 0.8rem; text-decoration: none; background: rgba(128,128,128,0.12); padding: 1px 6px; border-radius: 4px; color: inherit; opacity: 0.85; margin-left: 4px;">🔄</a>
            </div>
            <div style="display: flex; justify-content: space-between; align-items: center; margin-top: 1px; white-space: nowrap;">
                <div style="font-size: 0.76rem; font-weight: 600; opacity: 0.85; overflow: hidden; text-overflow: ellipsis;">📍 {city_name}{loc2_pill}</div>
            </div>
        </div>
        <div style="display: flex; align-items: center; gap: 6px; margin-left: 6px;">
            {logo_summer_html}
            {logo_winter_html}
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)


# 8. Synchronized SVG Chart Builder (Tighter 68px Heights)
def build_svg_block(charts_to_render):
    W = 360
    PAD_L = 6
    PAD_R = 6
    PLOT_W = W - PAD_L - PAD_R
    HEADER_H = 16
    STRIP_H = 68

    TOTAL_H = HEADER_H + len(charts_to_render) * STRIP_H

    def x_pos(i):
        return PAD_L + (i / 24.0) * PLOT_W

    sr_h = sunrise_hours[0]
    ss_h = sunset_hours[0]
    night_rects = []
    day_rects = []

    in_night = False
    n_start = 0
    in_day = False
    d_start = 0

    for i in range(25):
        h_val = int(slice_data["times"][i].split("T")[1][:2])
        is_night = (h_val >= ss_h) or (h_val < sr_h)

        if is_night and not in_night:
            in_night = True
            n_start = i
        elif not is_night and in_night:
            in_night = False
            night_rects.append((x_pos(n_start), x_pos(i)))

        if not is_night and not in_day:
            in_day = True
            d_start = i
        elif is_night and in_day:
            in_day = False
            day_rects.append((x_pos(d_start), x_pos(i)))

    if in_night:
        night_rects.append((x_pos(n_start), x_pos(24)))
    if in_day:
        day_rects.append((x_pos(d_start), x_pos(24)))

    midnight_x = x_pos(12)
    for i in range(25):
        if slice_data["times"][i].endswith("T00:00"):
            midnight_x = x_pos(i)
            break
    icon_x = max(PAD_L + 16, min(W - PAD_R - 70, midnight_x - 14))

    svg_parts = [
        f'<svg viewBox="0 0 {W} {TOTAL_H}" width="100%" height="auto" xmlns="http://www.w3.org/2000/svg" style="display:block; font-family: -apple-system, BlinkMacSystemFont, sans-serif; color: inherit;">'
    ]

    svg_parts.append(f'<rect x="0" y="0" width="{W}" height="{HEADER_H}" fill="rgba(128,128,128,0.08)"/>')

    for idx, (dx1, dx2) in enumerate(day_rects):
        grad_id = f"dayHeadGrad_{idx}"
        span_w = max(1.0, dx2 - dx1)
        svg_parts.append(f'<defs><linearGradient id="{grad_id}" gradientUnits="userSpaceOnUse" x1="{dx1}" y1="0" x2="{dx2}" y2="0">')
        svg_parts.append(f'<stop offset="0%" stop-color="#d35400" stop-opacity="0.6"/>')
        svg_parts.append(f'<stop offset="12.5%" stop-color="#f1c40f" stop-opacity="0.5"/>')
        svg_parts.append(f'<stop offset="87.5%" stop-color="#f1c40f" stop-opacity="0.5"/>')
        svg_parts.append(f'<stop offset="100%" stop-color="#d35400" stop-opacity="0.6"/>')
        svg_parts.append(f'</linearGradient></defs>')
        svg_parts.append(f'<rect x="{dx1:.1f}" y="2" width="{span_w:.1f}" height="12" rx="2" fill="url(#{grad_id})"/>')

    svg_parts.append(f'<line x1="0" y1="{HEADER_H}" x2="{W}" y2="{HEADER_H}" stroke="rgba(128,128,128,0.55)" stroke-width="1"/>')
    for i in range(0, 25, 4):
        lbl = slice_data["times"][i].split("T")[1].replace(":", "")
        xp = x_pos(i)
        anchor = "start" if i == 0 else ("end" if i == 24 else "middle")
        weight = "800" if i == 0 else "600"
        svg_parts.append(f'<text x="{xp}" y="11.5" font-size="9" font-weight="{weight}" fill="currentColor" opacity="0.85" text-anchor="{anchor}">{lbl}</text>')

    def make_points(vals, min_v, max_v, top_y, bot_y):
        span = max(max_v - min_v, 0.1)
        pts = []
        for idx, v in enumerate(vals):
            xp = x_pos(idx)
            yp = bot_y - ((v - min_v) / span) * (bot_y - top_y)
            pts.append((xp, yp))
        return pts

    def get_pollen_label(val):
        if val >= 3.5:
            return "High"
        elif val >= 2.0:
            return "Med"
        elif val >= 0.5:
            return "Low"
        return "None"

    for row_idx, metric in enumerate(charts_to_render):
        y0 = HEADER_H + row_idx * STRIP_H
        y1 = y0 + STRIP_H
        top_pad = y0 + 22
        bot_pad = y1 - 8

        for dx1, dx2 in day_rects:
            svg_parts.append(f'<rect x="{dx1:.1f}" y="{y0}" width="{max(1, dx2 - dx1):.1f}" height="{STRIP_H}" fill="rgba(255, 255, 255, 0.08)"/>')
        for nx1, nx2 in night_rects:
            svg_parts.append(f'<rect x="{nx1:.1f}" y="{y0}" width="{max(1, nx2 - nx1):.1f}" height="{STRIP_H}" fill="rgba(0, 0, 0, 0.22)"/>')

        if row_idx > 0:
            svg_parts.append(f'<line x1="0" y1="{y0}" x2="{W}" y2="{y0}" stroke="rgba(128,128,128,0.55)" stroke-width="1"/>')

        svg_parts.append(f'<line x1="{midnight_x:.1f}" y1="{y0}" x2="{midnight_x:.1f}" y2="{y1}" stroke="currentColor" stroke-width="1" opacity="0.25"/>')

        if metric == "temp":
            all_t = slice_data["temp"] + slice_data["feels"]
            if slice_data_2:
                all_t += slice_data_2["temp"]
            min_t = math.floor(min(all_t) - 2)
            max_t = math.ceil(max(all_t) + 2)

            freeze_val_c = 0.0
            freeze_val = freeze_val_c if st.session_state.unit_temp == "C" else (freeze_val_c * 9 / 5 + 32)
            if min_t < freeze_val:
                y_freeze = bot_pad - max(0.0, min(1.0, (freeze_val - min_t) / max(max_t - min_t, 0.1))) * (bot_pad - top_pad)
                y_freeze = max(top_pad, min(bot_pad, y_freeze))

                freeze_grad_id = f"freezeGrad_{row_idx}"
                svg_parts.append(
                    f'<defs>'
                    f'<linearGradient id="{freeze_grad_id}" gradientUnits="userSpaceOnUse" x1="0" y1="{y_freeze}" x2="0" y2="{bot_pad}">'
                    f'<stop offset="0%" stop-color="#3b82f6" stop-opacity="0.22"/>'
                    f'<stop offset="100%" stop-color="#2563eb" stop-opacity="0.38"/>'
                    f'</linearGradient>'
                    f'</defs>'
                )
                svg_parts.append(f'<rect x="{PAD_L}" y="{y_freeze}" width="{PLOT_W}" height="{bot_pad - y_freeze}" fill="url(#{freeze_grad_id})"/>')

            pts_t = make_points(slice_data["temp"], min_t, max_t, top_pad, bot_pad)
            pts_f = make_points(slice_data["feels"], min_t, max_t, top_pad, bot_pad)

            area_str = f"M {pts_t[0][0]:.1f},{bot_pad} " + " ".join(f"L {x:.1f},{y:.1f}" for x, y in pts_t) + f" L {pts_t[-1][0]:.1f},{bot_pad} Z"
            svg_parts.append(f'<path d="{area_str}" fill="rgba(239, 68, 68, 0.12)"/>')

            f_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_f)
            svg_parts.append(f'<polyline points="{f_str}" fill="none" stroke="#d97706" stroke-width="1.3" opacity="0.9"/>')

            t_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_t)
            svg_parts.append(f'<polyline points="{t_str}" fill="none" stroke="#ef4444" stroke-width="2.2"/>')

            if slice_data_2:
                pts_t2 = make_points(slice_data_2["temp"], min_t, max_t, top_pad, bot_pad)
                t2_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_t2)
                svg_parts.append(f'<polyline points="{t2_str}" fill="none" stroke="#3b82f6" stroke-width="1.3" stroke-dasharray="3,3"/>')

            temps_raw = slice_data["temp"]
            max_val = int(round(max(temps_raw)))
            min_val = int(round(min(temps_raw)))
            max_idx = temps_raw.index(max(temps_raw))
            min_idx = temps_raw.index(min(temps_raw))

            hx, hy = pts_t[max_idx]
            lx, ly = pts_t[min_idx]
            hx = max(PAD_L + 22, min(W - PAD_R - 22, hx))
            lx = max(PAD_L + 22, min(W - PAD_R - 22, lx))

            svg_parts.append(f'<rect x="{hx-19}" y="{hy-7.5}" width="38" height="15" fill="#1f1f1f" stroke="#ef4444" stroke-width="0.75" rx="3"/>')
            svg_parts.append(f'<text x="{hx}" y="{hy+3.5}" font-size="11" font-weight="600" fill="#ffffff" text-anchor="middle">{max_val}°</text>')

            svg_parts.append(f'<rect x="{lx-19}" y="{ly-7.5}" width="38" height="15" fill="#1f1f1f" stroke="#ef4444" stroke-width="0.75" rx="3"/>')
            svg_parts.append(f'<text x="{lx}" y="{ly+3.5}" font-size="11" font-weight="600" fill="#ffffff" text-anchor="middle">{min_val}°</text>')

            diffs = [f_v - t_v for f_v, t_v in zip(slice_data["feels"], slice_data["temp"])]
            max_diff = max(diffs, key=abs)
            diff_idx = diffs.index(max_diff)

            best_idx = diff_idx
            candidate_indices = sorted(range(1, 24), key=lambda idx: abs(idx - diff_idx))
            for cand_idx in candidate_indices:
                cand_x = max(PAD_L + 22, min(W - PAD_R - 22, pts_f[cand_idx][0]))
                if abs(cand_x - hx) >= 44 and abs(cand_x - lx) >= 44:
                    best_idx = cand_idx
                    break

            dx, dy = pts_f[best_idx]
            dx = max(PAD_L + 22, min(W - PAD_R - 22, dx))

            is_up = (max_diff >= 0)
            poly_points = "0,-6 4.5,1.5 -4.5,1.5" if is_up else "0,6 4.5,-1.5 -4.5,-1.5"
            arrow_svg = f'<polygon points="{poly_points}" fill="#ef4444"/>'
            abs_diff_str = f"{abs(int(round(max_diff)))}°"

            svg_parts.append(f'<rect x="{dx-20}" y="{dy-6.5}" width="40" height="13" fill="#d1d5db" stroke="#d97706" stroke-width="0.85" rx="2.5"/>')
            svg_parts.append(f'<g transform="translate({dx-11}, {dy})">{arrow_svg}</g>')
            svg_parts.append(f'<text x="{dx+4}" y="{dy+3.5}" font-size="9.5" font-weight="700" fill="#ef4444" text-anchor="middle">{abs_diff_str}</text>')

            svg_parts.append(f'<rect x="{icon_x}" y="{y0+3}" width="18" height="18" rx="3" fill="#1f1f1f" stroke="currentColor" stroke-width="0.75" opacity="0.85"/>')
            svg_parts.append(f'<g transform="translate({icon_x+9}, {y0+12})">')
            svg_parts.append('<path d="M0 -6 v5.5 a2 2 0 1 1 -1.5 0 v-5.5 a1.5 1.5 0 1 1 3 0 z" fill="#ef4444"/>')
            svg_parts.append('<circle cx="0" cy="4" r="1.2" fill="#ef4444"/>')
            svg_parts.append('</g>')
            svg_parts.append(f'<text x="{icon_x + 22}" y="{y0 + 15.5}" font-size="12" font-weight="700" fill="currentColor">°{st.session_state.unit_temp}</text>')

        elif metric == "precip_hum":
            probs = slice_data["precipitation_probability"] if "precipitation_probability" in slice_data else slice_data["precip_prob"]
            mms = slice_data["precipitation"] if "precipitation" in slice_data else slice_data["precip_mm"]
            hums_raw = slice_data["hum"]

            pts_p = make_points(probs, 0, 100, top_pad, bot_pad)
            pts_h = make_points(hums_raw, 0, 100, top_pad, bot_pad)

            area_str = f"M {pts_p[0][0]:.1f},{bot_pad} " + " ".join(f"L {x:.1f},{y:.1f}" for x, y in pts_p) + f" L {pts_p[-1][0]:.1f},{bot_pad} Z"
            svg_parts.append(f'<path d="{area_str}" fill="rgba(52, 152, 219, 0.22)"/>')

            p_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_p)
            svg_parts.append(f'<polyline points="{p_str}" fill="none" stroke="#2980b9" stroke-width="2"/>')

            if slice_data_2:
                pts_p2 = make_points(slice_data_2["precip_prob"], 0, 100, top_pad, bot_pad)
                p2_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_p2)
                svg_parts.append(f'<polyline points="{p2_str}" fill="none" stroke="#3b82f6" stroke-width="1.3" stroke-dasharray="3,3"/>')

            h_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_h)
            svg_parts.append(f'<polyline points="{h_str}" fill="none" stroke="#16a085" stroke-width="2.2"/>')

            max_prob = int(round(max(probs)))
            max_prob_idx = probs.index(max(probs))
            px_prob, py_prob = pts_p[max_prob_idx]
            px_prob = max(PAD_L + 22, min(W - PAD_R - 22, px_prob))

            svg_parts.append(f'<rect x="{px_prob-19}" y="{py_prob-7.5}" width="38" height="15" fill="#1f1f1f" stroke="#2980b9" stroke-width="0.75" rx="3"/>')
            svg_parts.append(f'<text x="{px_prob}" y="{py_prob+3.5}" font-size="11" font-weight="600" fill="#ffffff" text-anchor="middle">{max_prob}</text>')

            # Peak Rain Rate Pill (Xmm/hr) with downward arrow shifted cleanly to the LEFT of the text
            max_mm = max(mms)
            total_24h = sum(mms[:24])
            peak_pill_x = -999
            if max_mm > 0.0:
                peak_idx = mms.index(max_mm)
                px_mm = pts_p[peak_idx][0]
                px_mm = max(PAD_L + 26, min(W - PAD_R - 26, px_mm))

                peak_pill_y = y0 + 3
                peak_pill_x = px_mm

                tot_pill_x = W - PAD_R - 24 if total_24h >= 0.05 else -999
                if tot_pill_x > 0 and abs(peak_pill_x - tot_pill_x) < 52:
                    peak_pill_x = max(PAD_L + 26, peak_pill_x - 50)

                if abs(peak_pill_x - (icon_x + 9)) < 46:
                    peak_pill_x = icon_x - 28

                svg_parts.append(f'<rect x="{peak_pill_x-26}" y="{peak_pill_y}" width="52" height="14" fill="#d1d5db" stroke="#2980b9" stroke-width="0.85" rx="2.5"/>')
                svg_parts.append(f'<g transform="translate({peak_pill_x-20}, {peak_pill_y+7})"><polygon points="0,3.5 -3,-2 3,-2" fill="#2980b9"/></g>')
                svg_parts.append(f'<text x="{peak_pill_x+4}" y="{peak_pill_y+10.5}" font-size="9" font-weight="700" fill="#1f1f1f" text-anchor="middle">{max_mm:.1f}mm/hr</text>')

            max_h_val = max(hums_raw)
            min_h_val = min(hums_raw)
            max_h_int = int(round(max_h_val))
            min_h_int = int(round(min_h_val))
            max_h_idx = hums_raw.index(max_h_val)
            min_h_idx = hums_raw.index(min_h_val)

            hhx, hhy = pts_h[max_h_idx]
            lhx, lhy = pts_h[min_h_idx]
            hhx = max(PAD_L + 22, min(W - PAD_R - 22, hhx))
            lhx = max(PAD_L + 22, min(W - PAD_R - 22, lhx))

            if hhx > W - PAD_R - 45:
                hhx = W - PAD_R - 45

            tot_pill_x = W - PAD_R - 22 if total_24h >= 0.05 else -999

            if abs(hhx - px_prob) < 42 and abs(hhy - py_prob) < 18:
                hhx = min(W - PAD_R - 22, hhx + 46) if hhx + 46 <= W - PAD_R - 22 else max(PAD_L + 22, hhx - 46)
            if peak_pill_x > 0 and abs(hhx - peak_pill_x) < 48:
                hhx = max(PAD_L + 22, hhx - 50)
            if tot_pill_x > 0 and abs(hhx - tot_pill_x) < 48 and abs(hhy - (y0 + 9.5)) < 20:
                hhx = max(PAD_L + 22, hhx - 52)

            if abs(lhx - px_prob) < 42 and abs(lhy - py_prob) < 18:
                lhx = min(W - PAD_R - 22, lhx + 46) if lhx + 46 <= W - PAD_R - 22 else max(PAD_L + 22, lhx - 46)

            svg_parts.append(f'<rect x="{hhx-19}" y="{hhy-6.5}" width="38" height="13" fill="#1f1f1f" stroke="#16a085" stroke-width="0.85" rx="2.5"/>')
            svg_parts.append(f'<text x="{hhx}" y="{hhy+3.5}" font-size="9.5" font-weight="700" fill="#ffffff" text-anchor="middle">{max_h_int}</text>')

            svg_parts.append(f'<rect x="{lhx-19}" y="{lhy-6.5}" width="38" height="13" fill="#1f1f1f" stroke="#16a085" stroke-width="0.85" rx="2.5"/>')
            svg_parts.append(f'<text x="{lhx}" y="{lhy+3.5}" font-size="9.5" font-weight="700" fill="#ffffff" text-anchor="middle">{min_h_int}</text>')

            svg_parts.append(f'<rect x="{icon_x}" y="{y0+3}" width="18" height="18" rx="3" fill="#1f1f1f" stroke="currentColor" stroke-width="0.75" opacity="0.85"/>')
            svg_parts.append(f'<g transform="translate({icon_x+9}, {y0+12})">')
            svg_parts.append('<path d="M-5 1 C-5 -3.5, 5 -3.5, 5 1 C 2.5 0, -2.5 0, -5 1 Z" fill="#2980b9"/>')
            svg_parts.append('<path d="M0 -1 v3.5 a1.2 1.2 0 0 1 -1.2 1.2" fill="none" stroke="#2980b9" stroke-width="1.1" stroke-linecap="round"/>')
            svg_parts.append('</g>')
            svg_parts.append(f'<text x="{icon_x + 22}" y="{y0 + 15.5}" font-size="12" font-weight="700" fill="currentColor">%</text>')

            if total_24h >= 0.05:
                if abs(tot_pill_x - icon_x) < 48:
                    tot_pill_x = icon_x - 24
                svg_parts.append(f'<rect x="{tot_pill_x - 21}" y="{y0+3}" width="42" height="13" fill="#1f1f1f" stroke="#2980b9" stroke-width="0.85" rx="2"/>')
                svg_parts.append(f'<text x="{tot_pill_x}" y="{y0+12}" font-size="8.5" font-weight="600" fill="#ffffff" text-anchor="middle">{total_24h:.1f}mm/24</text>')

        elif metric == "wind":
            winds_raw = slice_data["wind"]
            gusts_raw = slice_data["gust"]
            all_w = winds_raw + gusts_raw
            if slice_data_2:
                all_w += slice_data_2["wind"]
            max_w = max(25, math.ceil(max(all_w) / 10.0) * 10)

            pts_w = make_points(winds_raw, 0, max_w, top_pad, bot_pad)
            pts_g = make_points(gusts_raw, 0, max_w, top_pad, bot_pad)

            area_str = f"M {pts_w[0][0]:.1f},{bot_pad} " + " ".join(f"L {x:.1f},{y:.1f}" for x, y in pts_w) + f" L {pts_w[-1][0]:.1f},{bot_pad} Z"
            svg_parts.append(f'<path d="{area_str}" fill="rgba(100, 116, 139, 0.22)"/>')

            g_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_g)
            svg_parts.append(f'<polyline points="{g_str}" fill="none" stroke="#94a3b8" stroke-width="1.2"/>')

            w_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_w)
            svg_parts.append(f'<polyline points="{w_str}" fill="none" stroke="#64748b" stroke-width="2.2"/>')

            if slice_data_2:
                pts_w2 = make_points(slice_data_2["wind"], 0, max_w, top_pad, bot_pad)
                w2_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_w2)
                svg_parts.append(f'<polyline points="{w2_str}" fill="none" stroke="#64748b" stroke-width="1.3" stroke-dasharray="3,3"/>')

            max_wind_val = max(winds_raw)
            min_wind_val = min(winds_raw)
            max_gust_val = max(gusts_raw)
            max_wind = int(round(max_wind_val))
            min_wind = int(round(min_wind_val))
            max_gust = int(round(max_gust_val))
            max_w_idx = winds_raw.index(max_wind_val)
            min_w_idx = winds_raw.index(min_wind_val)
            max_g_idx = gusts_raw.index(max_gust_val)

            hwx, hwy = pts_w[max_w_idx]
            lwx, lwy = pts_w[min_w_idx]
            hwx = max(PAD_L + 22, min(W - PAD_R - 22, hwx))
            lwx = max(PAD_L + 22, min(W - PAD_R - 22, lwx))

            svg_parts.append(f'<rect x="{hwx-21}" y="{hwy-7.5}" width="42" height="15" fill="#1f1f1f" stroke="#64748b" stroke-width="0.75" rx="3"/>')
            svg_parts.append(f'<text x="{hwx}" y="{hwy+3.5}" font-size="11" font-weight="600" fill="#ffffff" text-anchor="middle">{max_wind}</text>')

            svg_parts.append(f'<rect x="{lwx-21}" y="{lwy-7.5}" width="42" height="15" fill="#1f1f1f" stroke="#64748b" stroke-width="0.75" rx="3"/>')
            svg_parts.append(f'<text x="{lwx}" y="{lwy+3.5}" font-size="11" font-weight="600" fill="#ffffff" text-anchor="middle">{min_wind}</text>')

            sust_thresh = 35.0 if st.session_state.unit_wind == "mph" else 56.0
            gust_thresh = 50.0 if st.session_state.unit_wind == "mph" else 80.0
            is_wind_warning = (max_wind_val >= sust_thresh) or (max_gust_val >= gust_thresh)

            if is_wind_warning:
                warn_txt = f"⚠ G{max_gust}" if max_gust_val >= gust_thresh else f"⚠ {max_wind}"
                svg_parts.append(f'<rect x="{icon_x - 4}" y="{y0+23}" width="44" height="14" fill="#f59e0b" stroke="#1f1f1f" stroke-width="0.9" rx="2.5"/>')
                svg_parts.append(f'<text x="{icon_x + 18}" y="{y0+33}" font-size="9" font-weight="800" fill="#1f1f1f" text-anchor="middle">{warn_txt}</text>')
            else:
                gx, gy = pts_g[max_g_idx]
                gx = max(PAD_L + 20, min(W - PAD_R - 20, gx))

                if abs(gx - hwx) < 44 and abs(gy - hwy) < 18:
                    gx = hwx + 46 if (hwx + 46 <= W - PAD_R - 20) else hwx - 46
                elif abs(gx - lwx) < 44 and abs(gy - lwy) < 18:
                    gx = lwx + 46 if (lwx + 46 <= W - PAD_R - 20) else lwx - 46

                svg_parts.append(f'<rect x="{gx-19}" y="{gy-6.5}" width="38" height="13" fill="#d1d5db" stroke="#94a3b8" stroke-width="0.85" rx="2.5"/>')
                svg_parts.append(f'<text x="{gx}" y="{gy+3.5}" font-size="9.5" font-weight="700" fill="#1f1f1f" text-anchor="middle">{max_gust}</text>')

            for i in range(1, 24, 3):
                ax = x_pos(i)
                ay = y0 + 8
                if abs(ax - (icon_x + 9)) < 35 or abs(ax - hwx) < 28 or abs(ax - lwx) < 28:
                    continue
                deg = slice_data["wind_dir"][i]
                svg_parts.append(
                    f'<g transform="translate({ax:.1f},{ay}) rotate({deg})">'
                    f'<line x1="0" y1="-4" x2="0" y2="4" stroke="#64748b" stroke-width="1.2"/>'
                    f'<polyline points="-2,1.5 0,3.5 2,1.5" fill="none" stroke="#64748b" stroke-width="1.2"/>'
                    f"</g>"
                )

            svg_parts.append(f'<rect x="{icon_x}" y="{y0+3}" width="18" height="18" rx="3" fill="#1f1f1f" stroke="currentColor" stroke-width="0.75" opacity="0.85"/>')
            svg_parts.append(f'<g transform="translate({icon_x+9}, {y0+12})">')
            svg_parts.append('<path d="M-5 -2 c3 0 5 -1.8 5 -3.8 a1.5 1.5 0 0 0 -3 -1.5 c-2 0 -3.5 2 -3.5 4.5 h6.5" fill="none" stroke="#64748b" stroke-width="1.2" stroke-linecap="round"/>')
            svg_parts.append('<path d="M-6 3 c4 0 6 -1.8 6 -3.8 a1.5 1.5 0 0 0 -3 -1.2 c-1.5 0 -3 1.5 -3 3.5 h9" fill="none" stroke="#64748b" stroke-width="1.2" stroke-linecap="round"/>')
            svg_parts.append('</g>')
            svg_parts.append(f'<text x="{icon_x + 22}" y="{y0 + 15.5}" font-size="12" font-weight="700" fill="currentColor">{st.session_state.unit_wind}</text>')

        elif metric == "vis":
            vis_raw = slice_data["vis"]
            all_v = vis_raw + (slice_data_2["vis"] if slice_data_2 else [])
            max_v = max(20, math.ceil(max(all_v) / 5.0) * 5)

            pts_v = make_points(vis_raw, 0, max_v, top_pad, bot_pad)

            is_miles = st.session_state.unit_wind == "mph"
            thresh_caution = 3.1 if is_miles else 5.0
            thresh_danger = 0.6 if is_miles else 1.0
            unit_label = "mi" if is_miles else "km"

            y_caution = bot_pad - (thresh_caution / max_v) * (bot_pad - top_pad)
            y_danger = bot_pad - (thresh_danger / max_v) * (bot_pad - top_pad)

            grad_id = f"visGrad_{row_idx}"
            stop_c = max(0.0, min(1.0, (y_caution - top_pad) / max(bot_pad - top_pad, 1.0)))
            stop_d = max(stop_c, min(1.0, (y_danger - top_pad) / max(bot_pad - top_pad, 1.0)))

            svg_parts.append(
                f'<defs>'
                f'<linearGradient id="{grad_id}" gradientUnits="userSpaceOnUse" x1="0" y1="{top_pad}" x2="0" y2="{bot_pad}">'
                f'<stop offset="0%" stop-color="#16a085" stop-opacity="0.14"/>'
                f'<stop offset="{stop_c*100:.1f}%" stop-color="#16a085" stop-opacity="0.14"/>'
                f'<stop offset="{stop_c*100:.1f}%" stop-color="#d97706" stop-opacity="0.22"/>'
                f'<stop offset="{stop_d*100:.1f}%" stop-color="#d97706" stop-opacity="0.22"/>'
                f'<stop offset="{stop_d*100:.1f}%" stop-color="#ef4444" stop-opacity="0.28"/>'
                f'<stop offset="100%" stop-color="#ef4444" stop-opacity="0.28"/>'
                f'</linearGradient>'
                f'</defs>'
            )

            area_str = f"M {pts_v[0][0]:.1f},{bot_pad} " + " ".join(f"L {x:.1f},{y:.1f}" for x, y in pts_v) + f" L {pts_v[-1][0]:.1f},{bot_pad} Z"
            svg_parts.append(f'<path d="{area_str}" fill="url(#{grad_id})"/>')

            v_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_v)
            svg_parts.append(f'<polyline points="{v_str}" fill="none" stroke="#16a085" stroke-width="2.2"/>')

            if slice_data_2:
                pts_v2 = make_points(slice_data_2["vis"], 0, max_v, top_pad, bot_pad)
                v2_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_v2)
                svg_parts.append(f'<polyline points="{v2_str}" fill="none" stroke="#3b82f6" stroke-width="1.3" stroke-dasharray="3,3"/>')

            max_vis_val = max(vis_raw)
            min_vis_val = min(vis_raw)
            max_vis_int = int(round(max_vis_val))
            min_vis_int = int(round(min_vis_val))
            max_vis_label = f"{min(20, max_vis_int)}+" if max_vis_int >= 20 else str(max_vis_int)

            max_vis_idx = vis_raw.index(max_vis_val)
            min_vis_idx = vis_raw.index(min_vis_val)

            hvx, hvy = pts_v[max_vis_idx]
            lvx, lwy = pts_v[min_vis_idx]
            hvx = max(PAD_L + 22, min(W - PAD_R - 22, hvx))
            lvx = max(PAD_L + 22, min(W - PAD_R - 22, lvx))

            svg_parts.append(f'<rect x="{hvx-19}" y="{hvy-7.5}" width="38" height="15" fill="#1f1f1f" stroke="#16a085" stroke-width="0.75" rx="3"/>')
            svg_parts.append(f'<text x="{hvx}" y="{hvy+3.5}" font-size="11" font-weight="600" fill="#ffffff" text-anchor="middle">{max_vis_label}</text>')

            svg_parts.append(f'<rect x="{lvx-19}" y="{lwy-7.5}" width="38" height="15" fill="#1f1f1f" stroke="#16a085" stroke-width="0.75" rx="3"/>')
            svg_parts.append(f'<text x="{lvx}" y="{lwy+3.5}" font-size="11" font-weight="600" fill="#ffffff" text-anchor="middle">{min_vis_int}</text>')

            if min_vis_val < thresh_caution:
                svg_parts.append(f'<line x1="{PAD_L}" y1="{y_caution:.1f}" x2="{W-PAD_R}" y2="{y_caution:.1f}" stroke="#d97706" stroke-width="1" stroke-dasharray="3,3" opacity="0.85"/>')
                svg_parts.append(f'<line x1="{PAD_L}" y1="{y_danger:.1f}" x2="{W-PAD_R}" y2="{y_danger:.1f}" stroke="#ef4444" stroke-width="1" stroke-dasharray="3,3" opacity="0.9"/>')

                left_clearance = abs(vis_raw[0] - thresh_caution) + abs(vis_raw[1] - thresh_caution)
                right_clearance = abs(vis_raw[-1] - thresh_caution) + abs(vis_raw[-2] - thresh_caution)
                badge_x = (PAD_L + 12) if left_clearance >= right_clearance else (W - PAD_R - 12)

                c_label = "3" if is_miles else "5"
                d_label = "1"

                svg_parts.append(f'<rect x="{badge_x-9}" y="{y_caution-11:.1f}" width="18" height="11" fill="#d1d5db" stroke="#d97706" stroke-width="0.9" rx="2"/>')
                svg_parts.append(f'<text x="{badge_x}" y="{y_caution-3:.1f}" font-size="8.5" font-weight="600" fill="#1f1f1f" text-anchor="middle">{c_label}</text>')

                svg_parts.append(f'<rect x="{badge_x-9}" y="{y_danger-11:.1f}" width="18" height="11" fill="#d1d5db" stroke="#ef4444" stroke-width="0.9" rx="2"/>')
                svg_parts.append(f'<text x="{badge_x}" y="{y_danger-3:.1f}" font-size="8.5" font-weight="600" fill="#1f1f1f" text-anchor="middle">{d_label}</text>')

            svg_parts.append(f'<rect x="{icon_x}" y="{y0+3}" width="18" height="18" rx="3" fill="#1f1f1f" stroke="currentColor" stroke-width="0.75" opacity="0.85"/>')
            svg_parts.append(f'<g transform="translate({icon_x+9}, {y0+12})">')
            svg_parts.append('<path d="M-5.5 0 C-3 -3.5, 3 -3.5, 5.5 0 C 3 3.5, -3 3.5, -5.5 0 Z" fill="none" stroke="#16a085" stroke-width="1.2"/>')
            svg_parts.append('<circle cx="0" cy="0" r="1.8" fill="#16a085"/>')
            svg_parts.append('</g>')
            svg_parts.append(f'<text x="{icon_x + 22}" y="{y0 + 15.5}" font-size="12" font-weight="700" fill="currentColor">{unit_label}</text>')

        elif metric == "press":
            press_raw = slice_data["press"]
            all_p = press_raw + (slice_data_2["press"] if slice_data_2 else [])
            min_p = math.floor(min(all_p) - 2)
            max_p = math.ceil(max(all_p) + 10)
            pts_p = make_points(press_raw, min_p, max_p, top_pad, bot_pad)

            p_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_p)
            svg_parts.append(f'<polyline points="{p_str}" fill="none" stroke="#8e44ad" stroke-width="2.2"/>')

            if slice_data_2:
                pts_p2 = make_points(slice_data_2["press"], min_p, max_p, top_pad, bot_pad)
                p2_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_p2)
                svg_parts.append(f'<polyline points="{p2_str}" fill="none" stroke="#3b82f6" stroke-width="1.3" stroke-dasharray="3,3"/>')

            max_p_val = max(press_raw)
            min_p_val = min(press_raw)
            max_p_int = int(round(max_p_val))
            min_p_int = int(round(min_p_val))
            max_p_idx = press_raw.index(max_p_val)
            min_p_idx = press_raw.index(min_p_val)

            hpx, hpy = pts_p[max_p_idx]
            lpx, lpy = pts_p[min_p_idx]
            hpx = max(PAD_L + 24, min(W - PAD_R - 24, hpx))
            lpx = max(PAD_L + 24, min(W - PAD_R - 24, lpx))

            svg_parts.append(f'<rect x="{hpx-22}" y="{hpy-6.5}" width="44" height="13" fill="#1f1f1f" stroke="#8e44ad" stroke-width="0.85" rx="2.5"/>')
            svg_parts.append(f'<text x="{hpx}" y="{hpy+3.5}" font-size="9.5" font-weight="700" fill="#ffffff" text-anchor="middle">{max_p_int}</text>')

            svg_parts.append(f'<rect x="{lpx-22}" y="{lpy-6.5}" width="44" height="13" fill="#1f1f1f" stroke="#8e44ad" stroke-width="0.85" rx="2.5"/>')
            svg_parts.append(f'<text x="{lpx}" y="{lpy+3.5}" font-size="9.5" font-weight="700" fill="#ffffff" text-anchor="middle">{min_p_int}</text>')

            if len(press_raw) >= 4:
                diff_3h = press_raw[3] - press_raw[0]
                if abs(diff_3h) >= 3.0:
                    arrow_sym = "↓" if diff_3h < 0 else "↑"
                    trend_txt = f"{arrow_sym} {abs(int(round(diff_3h)))}"

                    tx, ty = pts_p[3]
                    tx = max(PAD_L + 20, min(W - PAD_R - 20, tx))
                    if abs(tx - hpx) < 35 or abs(tx - lpx) < 35:
                        tx = min(W - PAD_R - 20, tx + 38) if tx + 38 <= W - PAD_R - 20 else max(PAD_L + 20, tx - 38)

                    svg_parts.append(f'<rect x="{tx-18}" y="{ty+5}" width="36" height="13" fill="#1f1f1f" stroke="#8e44ad" stroke-width="0.85" rx="2.5"/>')
                    svg_parts.append(f'<text x="{tx}" y="{ty+14.5}" font-size="9" font-weight="700" fill="#ffffff" text-anchor="middle">{trend_txt}</text>')

            svg_parts.append(f'<rect x="{icon_x}" y="{y0+3}" width="18" height="18" rx="3" fill="#1f1f1f" stroke="currentColor" stroke-width="0.75" opacity="0.85"/>')
            svg_parts.append(f'<g transform="translate({icon_x+9}, {y0+12})">')
            svg_parts.append('<path d="M0 -5.5 L0 -2 M-1.5 -3.5 L0 -2 L1.5 -3.5" fill="none" stroke="#8e44ad" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/>')
            svg_parts.append('<path d="M-5 -1 C-2.5 -2, 2.5 -2, 5 -1" fill="none" stroke="#8e44ad" stroke-width="1.2" stroke-linecap="round"/>')
            svg_parts.append('<path d="M-5 1 C-2.5 2, 2.5 2, 5 1" fill="none" stroke="#8e44ad" stroke-width="1.2" stroke-linecap="round"/>')
            svg_parts.append('<path d="M0 5.5 L0 2 M-1.5 3.5 L0 2 L1.5 3.5" fill="none" stroke="#8e44ad" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/>')
            svg_parts.append('</g>')
            svg_parts.append(f'<text x="{icon_x + 22}" y="{y0 + 15.5}" font-size="12" font-weight="700" fill="currentColor">hPa</text>')

        elif metric == "uv_pollen":
            uv_raw = slice_data["uv"]
            uv_masked = []
            for i in range(25):
                h_val = int(slice_data["times"][i].split("T")[1][:2])
                is_night = (h_val >= ss_h) or (h_val < sr_h)
                uv_masked.append(0.0 if is_night else uv_raw[i])

            pts_uv = make_points(uv_masked, 0, 12, top_pad, bot_pad)

            uv_area = f"M {pts_uv[0][0]:.1f},{bot_pad} " + " ".join(f"L {x:.1f},{y:.1f}" for x, y in pts_uv) + f" L {pts_uv[-1][0]:.1f},{bot_pad} Z"
            svg_parts.append(f'<path d="{uv_area}" fill="rgba(243, 156, 18, 0.12)"/>')

            uv_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_uv)
            svg_parts.append(f'<polyline points="{uv_str}" fill="none" stroke="#f39c12" stroke-width="2"/>')

            if slice_data_2:
                uv2_masked = []
                for i in range(25):
                    h_val = int(slice_data["times"][i].split("T")[1][:2])
                    is_night = (h_val >= ss_h) or (h_val < sr_h)
                    uv2_masked.append(0.0 if is_night else slice_data_2["uv"][i])
                pts_uv2 = make_points(uv2_masked, 0, 12, top_pad, bot_pad)
                uv2_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_uv2)
                svg_parts.append(f'<polyline points="{uv2_str}" fill="none" stroke="#3b82f6" stroke-width="1.3" stroke-dasharray="3,3"/>')

            uv_peaks = []
            max_uv = max(uv_masked)
            if max_uv > 0.5:
                uv_peaks.append(uv_masked.index(max_uv))

            for p_idx in uv_peaks:
                ux, uy = pts_uv[p_idx]
                ux = max(PAD_L + 20, min(W - PAD_R - 20, ux))
                u_val = int(round(uv_masked[p_idx]))
                svg_parts.append(f'<rect x="{ux-18}" y="{uy-6.5}" width="36" height="13" fill="#1f1f1f" stroke="#f39c12" stroke-width="0.85" rx="2.5"/>')
                svg_parts.append(f'<text x="{ux}" y="{uy+3.5}" font-size="9.5" font-weight="700" fill="#ffffff" text-anchor="middle">UV {u_val}</text>')

            pollen_raw = slice_data["pollen"]
            pts_pol = make_points(pollen_raw, 0, 5, top_pad, bot_pad)

            pol_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_pol)
            svg_parts.append(f'<polyline points="{pol_str}" fill="none" stroke="#27ae60" stroke-width="2.2"/>')

            poll_pill_indices = [4, 12, 20]
            last_x = -999
            for p_idx in poll_pill_indices:
                px, py = pts_pol[p_idx]
                px = max(PAD_L + 22, min(W - PAD_R - 22, px))

                if abs(px - last_x) < 42:
                    px = min(W - PAD_R - 22, px + 22)

                rating_label = get_pollen_label(pollen_raw[p_idx])
                svg_parts.append(f'<rect x="{px-20}" y="{py-6.5}" width="40" height="13" fill="#1f1f1f" stroke="#27ae60" stroke-width="0.85" rx="2.5"/>')
                svg_parts.append(f'<text x="{px}" y="{py+3.5}" font-size="9.5" font-weight="700" fill="#ffffff" text-anchor="middle">{rating_label}</text>')
                last_x = px

            svg_parts.append(f'<rect x="{icon_x}" y="{y0+3}" width="18" height="18" rx="3" fill="#1f1f1f" stroke="currentColor" stroke-width="0.75" opacity="0.85"/>')
            svg_parts.append(f'<g transform="translate({icon_x+9}, {y0+12})">')
            svg_parts.append('<circle cx="0" cy="-2" r="2.2" fill="#f39c12"/>')
            svg_parts.append('<circle cx="-0.8" cy="-2.8" r="0.6" fill="#27ae60"/>')
            svg_parts.append('<circle cx="0.8" cy="-1.2" r="0.6" fill="#27ae60"/>')
            svg_parts.append('<polygon points="0,-6 0.7,-4.5 -0.7,-4.5" fill="#f39c12"/>')
            svg_parts.append('<polygon points="4,-2 2.6,-1.3 2.6,-2.7" fill="#f39c12"/>')
            svg_parts.append('<polygon points="-4,-2 -2.6,-1.3 -2.6,-2.7" fill="#f39c12"/>')
            svg_parts.append('</g>')
            svg_parts.append(f'<text x="{icon_x + 22}" y="{y0 + 15.5}" font-size="12" font-weight="700" fill="currentColor">UV/Pol</text>')

    svg_parts.append("</svg>")
    wrapper_cls = "charts-wrapper charts-desaturated" if is_stale else "charts-wrapper"
    st.markdown(f'<div class="{wrapper_cls}">{"".join(svg_parts)}</div>', unsafe_allow_html=True)


# ==========================================
# 4-BUTTON ICON ROW (KEYED FOR MOBILE LOCK)
# ==========================================
with st.container(key="top_nav_bar"):
    col_b1, col_b2, col_b3, col_b4 = st.columns(4)

    with col_b1:
        open_1 = (st.session_state.active_expander == "loc")
        if st.button("📍", use_container_width=True, key="btn_loc"):
            st.session_state.active_expander = None if open_1 else "loc"
            st.session_state.pending_loc_choices = None
            st.rerun()

    with col_b2:
        open_2 = (st.session_state.active_expander == "units")
        if st.button("⚙️", use_container_width=True, key="btn_units"):
            st.session_state.active_expander = None if open_2 else "units"
            st.rerun()

    with col_b3:
        open_3 = (st.session_state.active_expander == "guide")
        if st.button("📖❓", use_container_width=True, key="btn_guide"):
            st.session_state.active_expander = None if open_3 else "guide"
            st.rerun()

    with col_b4:
        open_4 = (st.session_state.active_expander == "overlay")
        if st.button("▾", use_container_width=True, key="btn_overlay"):
            st.session_state.active_expander = None if open_4 else "overlay"
            st.rerun()


# ==========================================
# UK-AWARE SMART LOCATION RESOLVER
# ==========================================
def resolve_location_string(query_str):
    q = query_str.strip()
    filter_tokens = []
    search_name = q

    # 1. Check lat,lon coordinates
    if "," in q:
        parts = q.split(",", 1)
        if len(parts) == 2:
            try:
                lat_val = float(parts[0].strip())
                lon_val = float(parts[1].strip())
                return [(lat_val, lon_val, f"{lat_val}, {lon_val}", True)]
            except ValueError:
                search_name = parts[0].strip()
                filter_tokens = [t.strip().lower() for t in parts[1].replace(",", " ").split() if t.strip()]

    # 2. Check UK Postcode
    try:
        q_up = search_name.upper().replace(" ", "")
        if 5 <= len(q_up) <= 7 and any(c.isdigit() for c in q_up):
            res = requests.get(f"https://api.postcodes.io/postcodes/{quote(q_up)}", timeout=3)
            if res.status_code == 200 and res.json().get("result"):
                r = res.json()["result"]
                return [(r["latitude"], r["longitude"], f"{r.get('admin_district', q_up)} ({search_name.upper()})", True)]
    except Exception:
        pass

    # If space-separated query without comma (e.g. "Greenwich London England"), pull filter tokens from extra words
    if not filter_tokens and " " in search_name:
        words = search_name.split()
        search_name = words[0]
        filter_tokens = [w.lower() for w in words[1:]]

    # 3. Query Open-Meteo Geocoding
    try:
        geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={quote(search_name)}&count=20&language=en&format=json"
        geo_res = requests.get(geo_url, timeout=3.5)
        if geo_res.status_code == 200:
            g_data = geo_res.json()
            if "results" in g_data and len(g_data["results"]) > 0:
                candidates = g_data["results"]
                scored = []
                has_strong_hint_match = False

                for loc in candidates:
                    name = loc.get("name", "")
                    country = loc.get("country", "")
                    admin1 = loc.get("admin1", "")
                    admin2 = loc.get("admin2", "")
                    admin3 = loc.get("admin3", "")
                    pop = loc.get("population", 0) or 0
                    c_code = loc.get("country_code", "").upper()

                    label_parts = [name]
                    if admin2 and admin2 != name:
                        label_parts.append(admin2)
                    elif admin1 and admin1 != name:
                        label_parts.append(admin1)
                    if country:
                        label_parts.append(country)
                    label = ", ".join(label_parts)

                    score = math.log10(pop + 10)
                    
                    combined_meta = f"{admin1} {admin2} {admin3} {country} {c_code}".lower()

                    # Heavy boost for UK / Greater London / England matching intent
                    if c_code in ["GB", "UK"] or "england" in combined_meta or "greater london" in combined_meta:
                        score += 25.0

                    matched_hints = 0
                    if filter_tokens:
                        for tok in filter_tokens:
                            if tok in ["uk", "britain", "england", "london"]:
                                if tok == "uk" and (c_code in ["GB", "UK"] or "united kingdom" in combined_meta):
                                    matched_hints += 2
                                elif tok == "england" and ("england" in combined_meta or c_code in ["GB", "UK"]):
                                    matched_hints += 2
                                elif tok == "london" and ("london" in combined_meta or "greater london" in combined_meta):
                                    matched_hints += 3
                            elif tok in combined_meta:
                                matched_hints += 1

                        if matched_hints > 0:
                            score += 40.0 * matched_hints
                            has_strong_hint_match = True

                    scored.append((score, loc["latitude"], loc["longitude"], label))

                scored.sort(key=lambda x: x[0], reverse=True)

                seen_coords = set()
                top_results = []
                for score, lat_v, lon_v, lbl in scored:
                    coord_key = (round(lat_v, 2), round(lon_v, 2))
                    if coord_key not in seen_coords:
                        seen_coords.add(coord_key)
                        top_results.append((lat_v, lon_v, lbl, has_strong_hint_match))
                        if len(top_results) >= 3:
                            break
                return top_results
    except Exception:
        pass
    return []


# ==========================================
# IN-PLACE CONTENT SWAP: GRAPHS OR SCROLLABLE EXPANDER
# ==========================================
if st.session_state.active_expander == "loc":
    with st.container(key="loc_box"):
        # Saved Nicknames Quick-Select Section
        if st.session_state.saved_locs:
            st.markdown(f"<div style='font-size:0.78rem; font-weight:700; margin-bottom:2px;'>{T['saved_head']}</div>", unsafe_allow_html=True)
            for s_idx, (nick, coords) in enumerate(list(st.session_state.saved_locs.items())):
                with st.container(key=f"saved_row_{s_idx}"):
                    sc1, sc2, sc3, sc4 = st.columns([5.0, 1.7, 1.7, 1.6])
                    with sc1:
                        st.markdown(
                            f"<div style='font-size:0.75rem; line-height:24px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;'>"
                            f"🏷️ <b>{nick}</b> <span style='opacity:0.6; font-size:0.66rem;'>({coords['place']})</span></div>",
                            unsafe_allow_html=True,
                        )
                    with sc2:
                        if st.button("1st", key=f"use1_{s_idx}", use_container_width=True):
                            st.session_state.lat = coords["lat"]
                            st.session_state.lon = coords["lon"]
                            st.session_state.city = nick
                            st.query_params["lat"] = str(coords["lat"])
                            st.query_params["lon"] = str(coords["lon"])
                            st.query_params["city"] = nick
                            st.session_state.active_expander = None
                            st.rerun()
                    with sc3:
                        if st.button("2nd", key=f"use2_{s_idx}", use_container_width=True):
                            st.session_state.loc2 = {"lat": coords["lat"], "lon": coords["lon"], "name": nick}
                            st.session_state.loc2_enabled = True
                            st.query_params["loc2_lat"] = str(coords["lat"])
                            st.query_params["loc2_lon"] = str(coords["lon"])
                            st.query_params["loc2_name"] = nick
                            st.query_params["loc2_en"] = "1"
                            st.session_state.active_expander = None
                            st.rerun()
                    with sc4:
                        if st.button("✕", key=f"del_nick_{s_idx}", use_container_width=True):
                            del st.session_state.saved_locs[nick]
                            st.query_params["saved_locs_json"] = json.dumps(st.session_state.saved_locs)
                            st.rerun()
            st.markdown("<hr style='margin: 6px 0 4px 0; border-color: rgba(255,255,255,0.18);'/>", unsafe_allow_html=True)

        # Pending Disambiguation Picker (Top 3 Choices)
        if st.session_state.pending_loc_choices:
            st.markdown("<div style='font-size:0.78rem; font-weight:700; color:#fbbf24; margin-bottom:4px;'>Multiple matches found — tap one:</div>", unsafe_allow_html=True)
            for c_idx, (c_lat, c_lon, c_lbl, _) in enumerate(st.session_state.pending_loc_choices):
                if st.button(f"📌 {c_lbl}", key=f"pick_loc_{c_idx}", use_container_width=True):
                    display_name = st.session_state.pending_nick1.strip() if st.session_state.pending_nick1.strip() else c_lbl
                    if st.session_state.pending_is_loc2:
                        st.session_state.loc2 = {"lat": c_lat, "lon": c_lon, "name": display_name}
                        st.session_state.loc2_enabled = True
                        st.query_params["loc2_lat"] = str(c_lat)
                        st.query_params["loc2_lon"] = str(c_lon)
                        st.query_params["loc2_name"] = display_name
                        st.query_params["loc2_en"] = "1"
                    else:
                        st.session_state.lat, st.session_state.lon, st.session_state.city = c_lat, c_lon, display_name
                        st.query_params["lat"] = str(c_lat)
                        st.query_params["lon"] = str(c_lon)
                        st.query_params["city"] = display_name

                    if st.session_state.pending_nick1.strip():
                        st.session_state.saved_locs[st.session_state.pending_nick1.strip()] = {
                            "lat": c_lat, "lon": c_lon, "place": c_lbl
                        }
                        st.query_params["saved_locs_json"] = json.dumps(st.session_state.saved_locs)

                    st.session_state.pending_loc_choices = None
                    st.session_state.pending_nick1 = ""
                    st.session_state.active_expander = None
                    st.rerun()

            if st.button("Cancel Search", key="cancel_picker", use_container_width=True):
                st.session_state.pending_loc_choices = None
                st.rerun()
            st.markdown("<hr style='margin: 6px 0 4px 0; border-color: rgba(255,255,255,0.18);'/>", unsafe_allow_html=True)

        st.markdown(f"**{T['loc1_head']}**")
        with st.form(key="loc1_form"):
            q1 = st.text_input("Primary Location", placeholder=T["loc_placeholder"], label_visibility="collapsed")
            nick1 = st.text_input("Nickname 1", placeholder=T["nick_placeholder"], label_visibility="collapsed")
            submitted1 = st.form_submit_button(T["set_btn"], use_container_width=True)
            if submitted1 and q1.strip():
                results = resolve_location_string(q1)
                if results:
                    is_direct = (len(results) == 1) or results[0][3]
                    if is_direct:
                        c_lat, c_lon, c_lbl, _ = results[0]
                        display_name = nick1.strip() if nick1.strip() else c_lbl
                        st.session_state.lat, st.session_state.lon, st.session_state.city = c_lat, c_lon, display_name
                        st.query_params["lat"] = str(c_lat)
                        st.query_params["lon"] = str(c_lon)
                        st.query_params["city"] = display_name
                        if nick1.strip():
                            st.session_state.saved_locs[nick1.strip()] = {"lat": c_lat, "lon": c_lon, "place": c_lbl}
                            st.query_params["saved_locs_json"] = json.dumps(st.session_state.saved_locs)
                        st.session_state.pending_loc_choices = None
                        st.session_state.active_expander = None
                        st.rerun()
                    else:
                        st.session_state.pending_loc_choices = results
                        st.session_state.pending_nick1 = nick1
                        st.session_state.pending_is_loc2 = False
                        st.rerun()
                else:
                    st.error("Location not found.")

        if st.session_state.city != "Whittlesey":
            if st.button(T["reset_btn"], use_container_width=True, key="reset_loc_btn"):
                st.session_state.lat = 52.5583
                st.session_state.lon = -0.1319
                st.session_state.city = "Whittlesey"
                st.session_state.swap_locs = False
                st.session_state.pending_loc_choices = None
                loc2_cache = st.session_state.loc2
                loc2_en_cache = st.session_state.loc2_enabled
                g_order_cache = ",".join(st.session_state.graph_order)
                saved_cache = json.dumps(st.session_state.saved_locs)
                st.query_params.clear()
                st.query_params["g_order"] = g_order_cache
                st.query_params["saved_locs_json"] = saved_cache
                if loc2_cache:
                    st.query_params["loc2_lat"] = str(loc2_cache["lat"])
                    st.query_params["loc2_lon"] = str(loc2_cache["lon"])
                    st.query_params["loc2_name"] = loc2_cache["name"]
                    st.query_params["loc2_en"] = "1" if loc2_en_cache else "0"
                components.html(
                    "<script>localStorage.removeItem('mw_lat'); localStorage.removeItem('mw_lon'); localStorage.removeItem('mw_city');</script>",
                    height=0, width=0
                )
                st.session_state.active_expander = None
                st.rerun()

        st.markdown(f"**{T['loc2_head']}**")
        with st.form(key="loc2_form"):
            q2 = st.text_input("2nd Location", placeholder=T["loc_placeholder"], label_visibility="collapsed")
            nick2 = st.text_input("Nickname 2", placeholder=T["nick_placeholder"], label_visibility="collapsed")
            submitted2 = st.form_submit_button(T["set_btn"], use_container_width=True)
            if submitted2 and q2.strip():
                results2 = resolve_location_string(q2)
                if results2:
                    is_direct2 = (len(results2) == 1) or results2[0][3]
                    if is_direct2:
                        c_lat, c_lon, c_lbl, _ = results2[0]
                        display_name2 = nick2.strip() if nick2.strip() else c_lbl
                        st.session_state.loc2 = {"lat": c_lat, "lon": c_lon, "name": display_name2}
                        st.session_state.loc2_enabled = True
                        st.query_params["loc2_lat"] = str(c_lat)
                        st.query_params["loc2_lon"] = str(c_lon)
                        st.query_params["loc2_name"] = display_name2
                        st.query_params["loc2_en"] = "1"
                        if nick2.strip():
                            st.session_state.saved_locs[nick2.strip()] = {"lat": c_lat, "lon": c_lon, "place": c_lbl}
                            st.query_params["saved_locs_json"] = json.dumps(st.session_state.saved_locs)
                        st.session_state.pending_loc_choices = None
                        st.session_state.active_expander = None
                        st.rerun()
                    else:
                        st.session_state.pending_loc_choices = results2
                        st.session_state.pending_nick1 = nick2
                        st.session_state.pending_is_loc2 = True
                        st.rerun()
                else:
                    st.error("2nd Location not found.")

        if st.session_state.loc2:
            toggle_state = st.checkbox(T["toggle_loc2"], value=st.session_state.loc2_enabled, key="cb_loc2_toggle")
            if toggle_state != st.session_state.loc2_enabled:
                st.session_state.loc2_enabled = toggle_state
                st.query_params["loc2_en"] = "1" if toggle_state else "0"
                st.rerun()

            swap_state = st.checkbox(T["swap_label"], value=st.session_state.swap_locs, key="cb_swap_toggle")
            if swap_state != st.session_state.swap_locs:
                st.session_state.swap_locs = swap_state
                st.query_params["swap_locs"] = "1" if swap_state else "0"
                st.rerun()

            if st.button(f"{T['clear_btn']} ({st.session_state.loc2['name']})", use_container_width=True, key="clear_loc2_btn"):
                st.session_state.loc2 = None
                st.session_state.loc2_enabled = True
                st.session_state.swap_locs = False
                for p in ["loc2_lat", "loc2_lon", "loc2_name", "loc2_en", "swap_locs"]:
                    if p in st.query_params:
                        del st.query_params[p]
                components.html(
                    "<script>localStorage.removeItem('mw_loc2_lat'); localStorage.removeItem('mw_loc2_lon'); localStorage.removeItem('mw_loc2_name'); localStorage.removeItem('mw_loc2_en');</script>",
                    height=0, width=0
                )
                st.session_state.active_expander = None
                st.rerun()

elif st.session_state.active_expander == "units":
    with st.container(key="units_box"):
        st.markdown(f"<div style='font-size:0.78rem; font-weight:700; margin-bottom:2px;'>{T['units_head']}</div>", unsafe_allow_html=True)

        with st.container(key="units_selects"):
            u_col1, u_col2, u_col3 = st.columns(3)
            with u_col1:
                t_choice = st.selectbox("Temp", ["C", "F"], index=0 if st.session_state.unit_temp == "C" else 1, key="sel_temp")
                if t_choice != st.session_state.unit_temp:
                    st.session_state.unit_temp = t_choice
                    st.rerun()
            with u_col2:
                w_choice = st.selectbox("Speed", ["mph", "km/h"], index=0 if st.session_state.unit_wind == "mph" else 1, key="sel_wind")
                if w_choice != st.session_state.unit_wind:
                    st.session_state.unit_wind = w_choice
                    st.rerun()
            with u_col3:
                lang_keys = ["en", "fr", "de", "es"]
                l_choice = st.selectbox(
                    "Lang",
                    lang_keys,
                    index=lang_keys.index(st.session_state.lang),
                    format_func=lambda x: x.upper(),
                    key="sel_lang",
                )
                if l_choice != st.session_state.lang:
                    st.session_state.lang = l_choice
                    st.rerun()

        st.markdown("<hr style='margin: 6px 0 4px 0; border-color: rgba(255,255,255,0.18);'/>", unsafe_allow_html=True)

        order = st.session_state.graph_order
        for idx, g_key in enumerate(order):
            g_label = T["graphs"].get(g_key, g_key)
            screen_tag = "Main" if idx < 4 else "More"
            badge_bg = "rgba(39, 174, 96, 0.35)" if idx < 4 else "rgba(128, 128, 128, 0.25)"

            with st.container(key=f"sort_row_{idx}"):
                r_col1, r_col2, r_col3 = st.columns([6.2, 1.9, 1.9])
                with r_col1:
                    st.markdown(
                        f"<div style='font-size:0.76rem; line-height:24px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;'>"
                        f"<span style='opacity:0.65; font-weight:700;'>{idx+1}.</span> <b>{g_label}</b> "
                        f"<span style='font-size:0.6rem; background:{badge_bg}; padding:1px 3px; border-radius:3px;'>{screen_tag}</span>"
                        f"</div>",
                        unsafe_allow_html=True,
                    )
                with r_col2:
                    if st.button("▲", key=f"up_{g_key}", disabled=(idx == 0), use_container_width=True):
                        order[idx], order[idx - 1] = order[idx - 1], order[idx]
                        st.session_state.graph_order = order
                        st.query_params["g_order"] = ",".join(order)
                        st.rerun()
                with r_col3:
                    if st.button("▼", key=f"dn_{g_key}", disabled=(idx == len(order) - 1), use_container_width=True):
                        order[idx], order[idx + 1] = order[idx + 1], order[idx]
                        st.session_state.graph_order = order
                        st.query_params["g_order"] = ",".join(order)
                        st.rerun()

elif st.session_state.active_expander == "guide":
    with st.container(key="guide_box"):
        st.markdown(T["guide_md"])

else:
    if st.session_state.active_expander != "overlay":
        build_svg_block(st.session_state.graph_order[:4])
    else:
        build_svg_block(st.session_state.graph_order[4:])


# 9. Footer Branding
st.markdown(
    """
    <div class="footer-container">
        <div>
            <a href="https://buymeacoffee.com/herculemolly" target="_blank" style="text-decoration: none; background-color: #ffdd00; color: #000; padding: 2px 6px; border-radius: 5px; font-weight: 700; font-size: 0.7rem; white-space: nowrap;">☕ Buy me a coffee</a>
        </div>
        <div class="brand-text">
            <a href="https://herculemolly.co.uk" target="_blank" class="brand-name">Hercule Molly</a>
            <span class="brand-sub">Quality Woodcraft Gifts</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)
