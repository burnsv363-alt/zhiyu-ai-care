"""
讯飞星火方言语音识别模型 (Spark ASR Dialect)

基于非自回归架构的多方言中文语音识别系统。
支持 8 种主流方言: 粤语、四川话、闽南话、上海话、客家话、赣语、湘语、河南话

架构: Conformer Encoder + Dialect Embedding + CIF Predictor + Bidirectional Decoder
"""

from .spark_asr import SparkASRModel
from .encoder import DialectConformerEncoder
from .predictor import CIFPredictor
from .sampler import SparkSampler
from .decoder import BidirectionalDecoder
from .loss import SparkASRLoss
from .dialect_classifier import DialectClassifier

__all__ = [
    "SparkASRModel",
    "DialectConformerEncoder",
    "CIFPredictor",
    "SparkSampler",
    "BidirectionalDecoder",
    "SparkASRLoss",
    "DialectClassifier",
]
