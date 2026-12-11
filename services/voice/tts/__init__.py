"""本地亲情音色 TTS 适配层（仅院内推理，不出院）。"""
from .audio8 import Audio8TtsAdapter, make_tts_adapter

__all__ = ["Audio8TtsAdapter", "make_tts_adapter"]
