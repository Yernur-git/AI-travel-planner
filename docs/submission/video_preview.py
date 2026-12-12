"""Read-only archive presentation. No Gemini or routing requests are allowed."""

import hashlib
import json
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

import streamlit as st


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
ARCHIVE = ROOT / "eval/results/live-e2e-2026-12-02/trip-result.json"

st.set_page_config(page_title="По пути · архив для видео", layout="wide")
st.warning(
    "АРХИВНЫЙ ПОКАЗ: настоящий результат Gemini от 2 декабря 2026. "
    "Новый запрос не выполняется. Форма отключена; показ не демонстрирует новую логистику ORS."
)
payload = json.loads(ARCHIVE.read_text(encoding="utf-8"))
st.session_state["trip_result"] = payload
st.session_state["test_fixture"] = False
original_submit = st.form_submit_button


def disabled_submit(*args, **kwargs):
    kwargs["disabled"] = True
    original_submit(*args, **kwargs)
    return False


def reject_live_call(*args, **kwargs):
    raise RuntimeError("Live generation is disabled in the archive viewer")


with patch.object(st, "form_submit_button", disabled_submit), patch(
    "src.planner.service.plan_trip", reject_live_call
):
    runpy.run_path(str(ROOT / "app.py"), run_name="__main__")

with st.expander("Какой именно результат показан"):
    st.caption("Архив: eval/results/live-e2e-2026-12-02/trip-result.json")
    st.caption(f"SHA-256 архива: {hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()}")
    st.caption(
        "Версия интерфейса берётся из текущего checkout. Даты, режим и данные архива "
        "не переписаны под текущую версию каталога. Несовпадение версий может отключать "
        "дополнительные описания и координаты."
    )
