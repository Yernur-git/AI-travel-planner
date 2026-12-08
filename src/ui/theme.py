"""Shared Streamlit presentation styles."""

import streamlit as st


def apply_theme() -> None:
    st.markdown(
        """
        <style>
        :root {
            color-scheme: light;
            --travel-bg: #f7f5ef;
            --travel-surface: #ffffff;
            --travel-ink: #202c27;
            --travel-muted: #52635a;
            --travel-accent: #24634b;
            --travel-soft: #e8eee6;
            --travel-line: #d7ddd4;
        }
        html, body, [data-testid="stAppViewContainer"] {
            background: var(--travel-bg);
            color: var(--travel-ink);
            font-family: "Golos Text", "Segoe UI", system-ui, sans-serif;
        }
        [data-testid="stMain"] .block-container {
            max-width: 1660px;
            padding: 1.6rem 2rem 3rem;
        }
        [data-testid="stAppViewContainer"] h1,
        [data-testid="stAppViewContainer"] h2,
        [data-testid="stAppViewContainer"] h3 {
            color: var(--travel-ink);
            font-family: "Manrope", "Segoe UI", system-ui, sans-serif;
            letter-spacing: -0.025em;
        }
        [data-testid="stAppViewContainer"] p,
        [data-testid="stAppViewContainer"] label,
        [data-testid="stAppViewContainer"] li,
        [data-testid="stAppViewContainer"] [data-testid="stCaptionContainer"] {
            color: var(--travel-ink);
            line-height: 1.55;
        }
        [data-testid="stAppViewContainer"] [data-testid="stCaptionContainer"] {
            color: var(--travel-muted);
        }
        [data-testid="stAppViewContainer"] [data-testid="stHorizontalBlock"] {
            display: grid !important;
            grid-template-columns: minmax(245px, 0.88fr) minmax(430px, 1.72fr) minmax(285px, 1.08fr);
            align-items: start;
            gap: 1.15rem;
        }
        [data-testid="stAppViewContainer"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
            width: auto !important;
            min-width: 0 !important;
            flex: initial !important;
            padding: 0;
        }
        [data-testid="stVerticalBlockBorderWrapper"] {
            border-color: var(--travel-line);
            border-radius: 0.85rem;
            background: var(--travel-surface);
        }
        [data-testid="stTextInput"] input,
        [data-testid="stNumberInput"] input,
        [data-testid="stDateInput"] input,
        [data-testid="stMultiSelect"] [role="combobox"] {
            border-color: var(--travel-line);
            background: var(--travel-surface);
            color: var(--travel-ink);
        }
        [data-testid="stAppViewContainer"] button[kind^="primary"] {
            border: 1px solid var(--travel-accent) !important;
            background-color: var(--travel-accent) !important;
            color: #ffffff !important;
            -webkit-text-fill-color: #ffffff;
            font-weight: 650;
        }
        [data-testid="stAppViewContainer"] button[kind^="primary"] *,
        [data-testid="stAppViewContainer"] button[kind^="primary"] > div,
        [data-testid="stAppViewContainer"] button[kind^="primary"]:hover,
        [data-testid="stAppViewContainer"] button[kind^="primary"]:hover *,
        [data-testid="stAppViewContainer"] button[kind^="primary"]:focus,
        [data-testid="stAppViewContainer"] button[kind^="primary"]:focus *,
        [data-testid="stAppViewContainer"] button[kind^="primary"]:active,
        [data-testid="stAppViewContainer"] button[kind^="primary"]:active *,
        [data-testid="stAppViewContainer"] button[kind^="primary"]:disabled,
        [data-testid="stAppViewContainer"] button[kind^="primary"]:disabled * {
            color: #ffffff !important;
            -webkit-text-fill-color: #ffffff;
        }
        [data-testid="stAppViewContainer"] button[kind^="primary"]:hover,
        [data-testid="stAppViewContainer"] button[kind^="primary"]:focus,
        [data-testid="stAppViewContainer"] button[kind^="primary"]:active {
            border-color: #174b37 !important;
            background-color: #174b37 !important;
        }
        [data-testid="stAppViewContainer"] button[kind^="primary"]:disabled {
            border-color: #52635a !important;
            background-color: #52635a !important;
            cursor: not-allowed;
        }
        [data-testid="stAppViewContainer"] button:focus-visible,
        [data-testid="stAppViewContainer"] a:focus-visible,
        [data-testid="stAppViewContainer"] input:focus-visible,
        [data-testid="stAppViewContainer"] [role="radio"]:focus-visible,
        [data-testid="stAppViewContainer"] summary:focus-visible {
            outline: 3px solid #24634b !important;
            outline-offset: 3px !important;
            box-shadow: none !important;
        }
        [data-testid="stAlert"] {
            border-radius: 0.7rem;
        }
        [data-testid="stExpander"] {
            border-color: var(--travel-line);
            border-radius: 0.7rem;
        }
        a {
            color: #18543d;
            text-underline-offset: 3px;
        }
        @media (max-width: 1200px) {
            [data-testid="stAppViewContainer"] [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]:nth-child(3)) {
                grid-template-columns: minmax(235px, 0.86fr) minmax(0, 1.55fr);
            }
            [data-testid="stAppViewContainer"] [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]:nth-child(3)) > [data-testid="stColumn"]:nth-child(3) {
                grid-column: 1 / -1;
            }
        }
        @media (max-width: 760px) {
            [data-testid="stMain"] .block-container {
                padding: 1rem 0.85rem 2rem;
            }
            [data-testid="stAppViewContainer"] [data-testid="stHorizontalBlock"] {
                display: flex !important;
                flex-direction: column;
                gap: 1rem;
            }
            [data-testid="stAppViewContainer"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
                width: 100% !important;
                flex: 1 1 auto !important;
            }
            [data-testid="stAppViewContainer"] h1 {
                font-size: 1.8rem;
            }
            [data-testid="stRadio"] [role="radiogroup"] {
                flex-wrap: wrap;
                gap: 0.4rem;
            }
            [data-testid="stAppViewContainer"] [data-testid="stMetricValue"] {
                font-size: 1.5rem;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
