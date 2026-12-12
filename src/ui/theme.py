"""Shared Streamlit presentation styles.

Visual direction: the approved mockup (docs/design/travel-planner-preview.html) — light header,
warm paper background, one green accent, white rounded cards for the form, the stops and the budget.
"""

import streamlit as st

_CSS = """
@import url("https://fonts.googleapis.com/css2?family=Golos+Text:wght@400;450;500;600;700&family=Manrope:wght@400;500;600;700;800&display=swap");
:root {
    color-scheme: light;
    --bg: #f7f5ef;
    --surface: #ffffff;
    --ink: #202c27;
    --muted: #637168;
    --accent: #24634b;
    --accent-dark: #1b4f3b;
    --soft: #e8eee6;
    --line: #e3e5dc;
    --warm: #93502d;
    --warm-soft: #faf0e4;
    --danger: #8f2f20;
    --danger-soft: #fbece8;
    --head: "Manrope", "Golos Text", "Segoe UI", system-ui, sans-serif;
    --body: "Golos Text", "Segoe UI", system-ui, sans-serif;
}
html, body, [data-testid="stAppViewContainer"] {
    background: var(--bg);
    color: var(--ink);
    font-family: var(--body);
    font-size: 14px;
}
[data-testid="stHeader"] { display: none; }
[data-testid="stMainBlockContainer"] { max-width: 1510px; padding: 0 36px 56px; }
::selection { background: var(--soft); color: var(--ink); }
* { caret-color: var(--accent); accent-color: var(--accent); scrollbar-color: #c5cdc3 transparent; }

/* ---------- type ---------- */
[data-testid="stAppViewContainer"] h1,
[data-testid="stAppViewContainer"] h2,
[data-testid="stAppViewContainer"] h3 {
    color: var(--ink);
    font-family: var(--head);
    font-weight: 700;
    letter-spacing: -0.01em;
    line-height: 1.25;
    margin: 0;
    padding: 0;
}
[data-testid="stAppViewContainer"] h2,
[data-testid="stAppViewContainer"] h3 { font-size: 15px; }
[data-testid="stAppViewContainer"] p,
[data-testid="stAppViewContainer"] label,
[data-testid="stAppViewContainer"] li { color: var(--ink); font-size: 14px; line-height: 1.55; }
[data-testid="stAppViewContainer"] [data-testid="stCaptionContainer"],
[data-testid="stAppViewContainer"] [data-testid="stCaptionContainer"] p {
    color: var(--muted);
    font-size: 12px;
    line-height: 1.6;
}
[data-testid="stAppViewContainer"] [data-testid="stCaptionContainer"] { opacity: 1; }
[data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }
[data-testid="stMarkdownContainer"] p { margin: 0 0 8px; }
[data-testid="stMarkdownContainer"] p:last-child { margin-bottom: 0; }
a { color: var(--accent); text-underline-offset: 3px; }

/* ---------- header and page title ---------- */
.travel-header {
    position: relative;
    left: 50%;
    width: 100vw;
    height: 80px;
    margin: 0 0 30px;
    transform: translateX(-50%);
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 max(36px, calc((100vw - 1510px) / 2 + 36px));
    border-bottom: 1px solid var(--line);
    background: var(--surface);
    box-sizing: border-box;
}
.travel-brand {
    display: inline-flex;
    align-items: center;
    gap: 11px;
    font: 800 25px/1 var(--head);
    letter-spacing: -1px;
    text-decoration: none;
}
a.travel-brand:link, a.travel-brand:visited, a.travel-brand:hover, a.travel-brand:focus {
    color: var(--ink) !important;
    text-decoration: none !important;
}
.travel-brand svg { width: 29px; color: var(--accent); }
.travel-header-meta { color: var(--muted); font-size: 13px; }
.page-intro { margin: 0 0 27px; }
[data-testid="stAppViewContainer"] .page-intro h1 {
    margin: 0 0 8px;
    font: 700 34px/1.15 var(--head);
    letter-spacing: -1.2px;
}
.page-intro p { margin: 0; color: var(--muted) !important; font-size: 14px; }

/* ---------- three-column layout ---------- */
.st-key-trip-layout > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] {
    display: grid !important;
    grid-template-columns: 248px minmax(400px, 1fr) 306px;
    align-items: start;
    gap: 25px;
}
.st-key-trip-layout > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
    width: auto !important; min-width: 0 !important; flex: initial !important; padding: 0;
}
@media (min-width: 1450px) {
    .st-key-trip-layout > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] {
        grid-template-columns: 260px minmax(460px, 1fr) 330px;
        gap: 30px;
    }
}

/* ---------- cards: form, map, budget ---------- */
.st-key-form-panel, .st-key-map-panel, .st-key-budget-panel {
    border: 1px solid var(--line) !important;
    border-radius: 14px !important;
    background: var(--surface) !important;
    box-shadow: none !important;
}
.st-key-form-panel { padding: 23px 20px !important; gap: 18px; }
.st-key-map-panel { padding: 18px !important; gap: 10px; }
.st-key-budget-panel { padding: 20px !important; margin-top: 18px; gap: 12px; }
.st-key-trip-layout [data-testid="stColumn"]:nth-child(3) { display: flex; flex-direction: column; }
.st-key-form-panel h3 { font: 700 18px/1.25 var(--head); margin-bottom: 4px; }
.st-key-map-panel h3, .st-key-budget-panel h3 { font: 700 15px/1.25 var(--head); }

/* ---------- trip form ---------- */
[data-testid="stForm"] { padding: 0; border: 0; }
[data-testid="stForm"] [data-testid="stVerticalBlock"] { gap: 16px; }
[data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label {
    font-size: 12px; font-weight: 500; color: var(--ink);
}
[data-testid="stDateInput"] > div > div,
[data-testid="stNumberInput"] > div > div,
[data-testid="stMultiSelect"] > div > div { border-radius: 8px; }
[data-testid="stDateInput"] input,
[data-testid="stNumberInput"] input,
[data-testid="stMultiSelect"] [role="combobox"] {
    border-color: var(--line);
    background: var(--surface);
    color: var(--ink);
}
[data-testid="stDateInput"] input { font-size: 12px; padding: 10px 8px; min-width: 0; }
[data-testid="stDateInput"] svg { display: none; }
[data-testid="stNumberInput"] input { font: 600 19px var(--body); padding: 10px 12px; }
[data-testid="stMultiSelect"] [data-baseweb="tag"] {
    border-radius: 7px;
    background: var(--soft) !important;
    color: var(--accent) !important;
    font-size: 12px;
    font-weight: 500;
}
[data-testid="stMultiSelect"] [data-baseweb="tag"] * { color: var(--accent) !important; }
[data-testid="stAppViewContainer"] button[kind^="primary"] {
    border: 0 !important;
    border-radius: 8px;
    background-color: var(--accent) !important;
    color: #ffffff !important;
    -webkit-text-fill-color: #ffffff;
    padding: 13px 16px;
    font: 500 14px var(--body);
}
[data-testid="stAppViewContainer"] button[kind^="primary"] *,
[data-testid="stAppViewContainer"] button[kind^="primary"]:hover *,
[data-testid="stAppViewContainer"] button[kind^="primary"]:focus *,
[data-testid="stAppViewContainer"] button[kind^="primary"]:active *,
[data-testid="stAppViewContainer"] button[kind^="primary"]:disabled * {
    color: #ffffff !important;
    -webkit-text-fill-color: #ffffff;
}
[data-testid="stAppViewContainer"] button[kind^="primary"]:hover,
[data-testid="stAppViewContainer"] button[kind^="primary"]:focus,
[data-testid="stAppViewContainer"] button[kind^="primary"]:active { background-color: var(--accent-dark) !important; }
[data-testid="stAppViewContainer"] button[kind^="primary"]:disabled {
    background-color: #7d9a8d !important;
    cursor: not-allowed;
}
[data-testid="stAppViewContainer"] button:focus-visible,
[data-testid="stAppViewContainer"] a:focus-visible,
[data-testid="stAppViewContainer"] input:focus-visible,
[data-testid="stAppViewContainer"] [role="radio"]:focus-visible,
[data-testid="stAppViewContainer"] summary:focus-visible {
    outline: 2px solid var(--accent) !important;
    outline-offset: 4px !important;
    box-shadow: none !important;
}

/* messages: quiet, in the palette */
[data-testid="stAlert"] { margin: 0; }
[data-testid="stAlertContainer"] {
    border: 0 !important;
    border-radius: 10px !important;
    padding: 12px 16px !important;
    background: var(--soft) !important;
}
[data-testid="stAlertContainer"] p { font-size: 13px; line-height: 1.6; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) { background: var(--warm-soft) !important; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) { background: var(--danger-soft) !important; }
[data-testid="stAlertContainer"] [data-testid="stAlertDynamicIcon"] { display: none; }

[data-testid="stExpander"] { border: 1px solid var(--line) !important; border-radius: 8px !important; background: var(--surface); }
[data-testid="stExpander"] details { border: 0 !important; border-radius: 8px !important; }
[data-testid="stExpander"] summary { font-size: 12px; padding: 9px 12px; }
[data-testid="stExpander"] summary p { font-size: 12px; }

/* ---------- route column ---------- */
.st-key-destination-hero {
    gap: 6px;
    margin-bottom: 24px;
    padding: 24px 26px !important;
    border-radius: 13px;
    background: var(--accent);
}
.st-key-destination-hero h3,
.st-key-destination-hero p { color: #ffffff !important; }
.st-key-destination-hero h3 { font: 600 31px/1.15 var(--head) !important; letter-spacing: -0.8px; }
.st-key-destination-hero p { margin: 0; font-size: 13px; opacity: .88; }
.st-key-route-panel { gap: 14px; }
.st-key-route-panel > [data-testid="stElementContainer"] h3,
.st-key-route-panel > [data-testid="stHeading"] h3 { font: 700 20px/1.25 var(--head); letter-spacing: -0.4px; }
.st-key-route-panel [data-testid="stHeading"] { margin-top: 4px; }
.st-key-mobile-budget-summary, .st-key-mobile-map-content { display: none; }

/* day tiles */
[data-testid="stElementContainer"]:has(> [data-testid="stRadio"]) { width: 100% !important; }
[data-testid="stRadio"], [data-testid="stRadio"] > div { width: 100% !important; }
[data-testid="stRadioGroup"] {
    width: 100% !important;
    display: flex !important;
    flex-wrap: nowrap;
    gap: 8px;
}
[data-testid="stRadioGroup"] > div { flex: 1 1 0; min-width: 0; }
[data-testid="stRadioOption"] {
    margin: 0;
    padding: 11px 9px;
    width: 100%;
    box-sizing: border-box;
    align-items: center;
    border: 1px solid var(--line);
    border-radius: 8px;
    background: var(--surface);
    cursor: pointer;
}
[data-testid="stRadioOption"] > div > div:first-child { display: none; }
[data-testid="stRadioOption"] p { font-size: 12px; color: var(--ink); font-weight: 500; }
[data-testid="stRadioOption"]:has(input:checked) { background: var(--accent); border-color: var(--accent); }
[data-testid="stRadioOption"]:has(input:checked) p { color: #ffffff !important; }
[data-testid="stRadioOption"]:has(input:focus-visible) { outline: 2px solid var(--accent); outline-offset: 3px; }

/* stops: white rounded cards, the time in a quiet left rail, the place name leads */
[class*="st-key-place-card-"] {
    position: relative;
    display: flow-root !important;
    box-sizing: border-box;
    width: calc(100% - 64px) !important;
    margin-left: 64px;
    padding: 16px !important;
    border: 1px solid var(--line);
    border-radius: 11px;
    background: var(--surface);
    gap: 0 !important;
}
[class*="st-key-place-card-"] > [data-testid="stElementContainer"] { margin: 0 0 3px; }
[class*="st-key-place-card-"] > [data-testid="stElementContainer"]:has([data-testid="stHeading"]) { margin-bottom: 4px; }
[class*="st-key-place-card-"] [data-testid="stMarkdownContainer"] p { margin-bottom: 0; }
[class*="st-key-place-card-"] > [data-testid="stElementContainer"]:first-child {
    position: absolute;
    left: -64px;
    top: 16px;
    width: 52px;
    margin: 0;
}
[class*="st-key-place-card-"] > [data-testid="stElementContainer"]:first-child [data-testid="stCaptionContainer"],
[class*="st-key-place-card-"] > [data-testid="stElementContainer"]:first-child p {
    color: var(--ink) !important;
    font-size: 12px;
    font-weight: 500;
    line-height: 1.35;
    font-variant-numeric: tabular-nums;
}
[class*="st-key-place-card-"]::before {
    content: "";
    position: absolute;
    left: -57px;
    top: 52px;
    bottom: -13px;
    width: 1px;
    background: var(--line);
}
[class*="st-key-place-card-"][class*="-last"]::before { display: none; }
[class*="st-key-place-card-"] h3 { font: 700 15px/1.3 var(--head); margin: 0 0 5px; }
[class*="st-key-place-card-"] p { margin: 0 0 4px; font-size: 12px; line-height: 1.6; color: var(--muted); }
[class*="st-key-place-card-"] strong { color: var(--ink); font-weight: 600; }
[class*="st-key-place-card-"] [data-testid="stCaptionContainer"] { font-size: 12px; }
[class*="st-key-place-card-"] [data-testid="stExpander"] { clear: both; margin-top: 8px; }
[class*="st-key-place-card-"] [data-testid="stAlert"] { margin: 6px 0; }
/* text must be allowed to flow beside the floated photo, so no full-width boxes inside the card */
[class*="st-key-place-card-"] > [data-testid="stElementContainer"] > *,
[class*="st-key-place-card-"] [data-testid="stMarkdown"],
[class*="st-key-place-card-"] [data-testid="stMarkdown"] > div { width: auto !important; max-width: none !important; }
/* photo floats left; a photo that failed to load has no size, so it takes no room */
[class*="st-key-place-card-"] > [data-testid="stElementContainer"]:has(.place-photo) {
    float: left;
    width: auto !important;
    max-width: 112px;
    margin: 0 16px 0 0;
}
.place-photo { margin: 0; }
.place-photo img {
    display: block;
    max-width: 112px;
    max-height: 150px;
    height: auto;
    object-fit: cover;
    border-radius: 8px;
}
/* transfers between stops */
[class*="st-key-walk-"] { box-sizing: border-box; width: calc(100% - 64px) !important; margin: 0 0 0 64px; padding: 0 0 0 4px; }
[class*="st-key-walk-"] [data-testid="stCaptionContainer"] { display: flex; gap: 8px; align-items: center; }
[class*="st-key-walk-"] [data-testid="stCaptionContainer"]::before {
    content: "";
    flex: none;
    width: 4px; height: 4px;
    border-radius: 50%;
    background: var(--muted);
}

/* travel mode in the form: the same chips as day tabs, 2 × 2 in the narrow column */
.st-key-travel_mode [data-testid="stRadioGroup"] { flex-wrap: wrap; }
.st-key-travel_mode [data-testid="stRadioGroup"] > * { flex: 1 1 calc(50% - 4px); }
/* routing legs between stops: estimate, separate reserve, unknown reasons */
[class*="st-key-route-leg-"] {
    box-sizing: border-box;
    width: calc(100% - 64px) !important;
    margin: 0 0 0 64px;
    padding: 6px 0 6px 12px;
    border-left: 2px solid var(--soft);
    gap: 1px;
}
[class*="st-key-route-leg-"] p { margin: 0; font-size: 12px; line-height: 1.55; overflow-wrap: anywhere; }
/* Streamlit pulls captions up by -1rem; with zero p margins that overlaps lines. */
[class*="st-key-route-leg-"] [data-testid="stCaptionContainer"],
.st-key-route-logistics [data-testid="stCaptionContainer"] { margin-bottom: 0 !important; }
[class*="st-key-route-leg-"] strong { color: var(--ink); font-weight: 600; }
[class*="st-key-route-leg-"][class*="-bridge"] {
    padding: 8px 12px;
    border-left: 2px dashed var(--warm);
    border-radius: 0 8px 8px 0;
    background: var(--warm-soft);
}
.st-key-route-logistics {
    padding: 12px 14px;
    border: 1px solid var(--line);
    border-radius: 10px;
    background: var(--surface);
    gap: 3px;
}
.st-key-route-logistics p { margin: 0; font-size: 12px; line-height: 1.55; overflow-wrap: anywhere; }
.st-key-route-logistics [data-testid="stExpander"] { margin-top: 6px; }

/* ---------- right column: map + budget ---------- */
.st-key-map-panel [data-testid="stFullScreenFrame"] { position: relative; border-radius: 10px; overflow: hidden; background: var(--soft); }
.st-key-map-panel [data-testid="stFullScreenFrame"]::before {
    content: "Фон карты не загрузился. Маркеры показаны по координатам из каталога; район можно открыть по ссылке ниже.";
    position: absolute;
    inset: auto 12px 12px 12px;
    z-index: 0;
    color: var(--muted);
    font-size: 12px;
    line-height: 1.5;
    text-align: center;
}
.st-key-map-panel [data-testid="stDeckGlJsonChart"] { position: relative; z-index: 1; background: transparent !important; }
.st-key-map-panel [data-testid="stDeckGlJsonChart"] > div { background: transparent !important; }
.st-key-map-panel [data-testid="stMarkdownContainer"] a { font-size: 12px; font-weight: 500; }
.st-key-map-panel [data-testid="stCaptionContainer"] { font-size: 12px; }

[data-testid="stMetric"] { padding: 0; }
[data-testid="stMetricValue"], [data-testid="stMetricValue"] p {
    font: 600 30px/1.15 var(--head) !important;
    letter-spacing: -1px;
    font-variant-numeric: tabular-nums;
}
[data-testid="stMetricLabel"] p { font-size: 12px; color: var(--muted); }
[data-testid="stProgress"] [role="progressbar"] > div { background: var(--accent); }
.st-key-budget-panel [data-testid="stHorizontalBlock"] { gap: 8px; align-items: baseline; }
.st-key-budget-panel [data-testid="stHorizontalBlock"] p { margin: 0; font-size: 12px; }
.st-key-budget-panel [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child p { color: var(--muted); }
.st-key-budget-panel [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child p { text-align: right; font-weight: 500; }
.st-key-budget-panel [data-testid="stExpander"] { margin-bottom: 4px; }
.st-key-budget-panel [data-testid="stMarkdownContainer"] a { font-size: 12px; }

.day-budget { padding: 0 0 16px; border-bottom: 1px solid var(--line); }
.day-budget-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 14px; }
.day-budget-head h4 { margin: 0; font: 700 15px/1.2 var(--head); color: var(--ink); }
.day-budget-badge { padding: 4px 6px; border-radius: 4px; background: var(--warm-soft); color: var(--warm); font-size: 12px; white-space: nowrap; }
.day-budget-label { color: var(--muted); font-size: 12px; margin-bottom: 2px; }
.day-budget-total { font: 600 30px/1.1 var(--head); letter-spacing: -1px; color: var(--ink); margin: 4px 0 12px; font-variant-numeric: tabular-nums; }
.day-budget-total small { font-size: 13px; letter-spacing: 0; }
.day-budget-total .unknown { color: var(--muted); font-weight: 400; }
.day-budget-row { display: flex; justify-content: space-between; gap: 8px; padding: 6px 0; font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
.day-budget-row b { color: var(--ink); font-weight: 500; }
.day-budget-bar { height: 5px; margin: 14px 0 8px; border-radius: 5px; background: var(--soft); overflow: hidden; }
.day-budget-bar i { display: block; height: 100%; background: var(--accent); }
.day-budget-meta, .day-budget-note { color: var(--muted); font-size: 12px; line-height: 1.7; }
.day-budget-note { margin-top: 8px; }

/* ---------- breakpoints ---------- */
@media (max-width: 1120px) {
    .st-key-trip-layout > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] {
        grid-template-columns: 220px minmax(0, 1fr);
    }
    .st-key-trip-layout > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) { grid-column: 1 / -1; }
}
@media (min-width: 721px) {
    [data-testid="stForm"] [data-testid="stHorizontalBlock"] { gap: 7px; }
}
@media (max-width: 720px) {
    [data-testid="stMainBlockContainer"] { padding: 0 16px 36px; }
    .travel-header { height: 68px; margin-bottom: 22px; padding: 0 18px; }
    .travel-brand { font-size: 22px; }
    .travel-header-meta { font-size: 11px; }
    [data-testid="stAppViewContainer"] .page-intro h1 { font-size: 26px; }
    .page-intro p { font-size: 12px; line-height: 1.6; }
    .st-key-trip-layout > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] {
        display: flex !important; flex-direction: column; gap: 23px;
    }
    .st-key-trip-layout > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
        width: 100% !important; flex: 1 1 auto !important;
    }
    .st-key-form-panel { padding: 18px !important; }
    .st-key-destination-hero { padding: 20px !important; }
    .st-key-destination-hero h3 { font-size: 26px !important; }
    .st-key-mobile-budget-summary {
        display: block;
        padding: 14px 16px 10px;
        border: 1px solid var(--line);
        border-radius: 14px;
        background: var(--surface);
    }
    .st-key-desktop-map-content { display: none; }
    .st-key-mobile-map-content { display: block; }
    [data-testid="stRadioOption"] { padding: 10px 4px; justify-content: center; }
    [data-testid="stRadioOption"] p { font-size: 11px; text-align: center; }
    [class*="st-key-place-card-"] { width: calc(100% - 46px) !important; margin-left: 46px; padding: 13px !important; }
    [class*="st-key-place-card-"] > [data-testid="stElementContainer"]:first-child { left: -46px; top: 13px; width: 38px; }
    [class*="st-key-place-card-"] > [data-testid="stElementContainer"]:first-child p { font-size: 11px; }
    [class*="st-key-place-card-"]::before { left: -40px; top: 52px; }
    [class*="st-key-place-card-"] > [data-testid="stElementContainer"]:has(.place-photo) { max-width: 88px; margin-right: 12px; }
    .place-photo img { max-width: 88px; max-height: 120px; }
    [class*="st-key-walk-"] { width: calc(100% - 46px) !important; margin-left: 46px; }
    [class*="st-key-route-leg-"] { width: calc(100% - 46px) !important; margin-left: 46px; }
    [data-testid="stMetricValue"], [data-testid="stMetricValue"] p { font-size: 26px !important; }
    .st-key-budget-panel [data-testid="stHorizontalBlock"] { flex-direction: row !important; flex-wrap: nowrap !important; }
    .st-key-budget-panel [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { min-width: 0 !important; width: auto !important; }
    .st-key-budget-panel [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child { flex: 0 0 28% !important; }
    .st-key-budget-panel [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child { flex: 1 1 auto !important; }
}
@media (prefers-reduced-motion: reduce) {
    * { transition: none !important; animation: none !important; }
}
"""


def apply_theme() -> None:
    st.markdown(f"<style>{_CSS}</style>", unsafe_allow_html=True)
