from __future__ import annotations

import re

from common.models import Sentiment


class SentimentAnalyzer:
    POSITIVE_WORDS = {"on track", "thanks", "great", "good", "resolved", "success", "appreciate"}
    NEGATIVE_WORDS = {"delay", "behind", "issue", "problem", "blocked", "risk", "complaint", "unhappy"}
    URGENT_WORDS = {"urgent", "asap", "deadline", "immediately", "today"}
    FRUSTRATION_WORDS = {"frustrated", "angry", "unhappy", "disappointed", "blocked", "complaint"}

    def __init__(self):
        self._vader = None
        self._snownlp = None
        try:
            from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

            self._vader = SentimentIntensityAnalyzer()
        except Exception:
            self._vader = None
        try:
            from snownlp import SnowNLP

            self._snownlp = SnowNLP
        except Exception:
            self._snownlp = None

    def analyze(self, text: str, language: str) -> Sentiment:
        text_lower = text.lower()
        if not text_lower.strip():
            return Sentiment(0.5, 0.0, 0.0, 0.5, 0.0)

        positive_hits = sum(1 for word in self.POSITIVE_WORDS if word in text_lower)
        negative_hits = sum(1 for word in self.NEGATIVE_WORDS if word in text_lower)
        urgency_hits = sum(1 for word in self.URGENT_WORDS if word in text_lower)
        frustration_hits = sum(1 for word in self.FRUSTRATION_WORDS if word in text_lower)

        polarity = 0.5
        if language == "en" and self._vader is not None:
            try:
                vader = self._vader.polarity_scores(text)
                polarity = round((vader["compound"] + 1) / 2, 3)
            except Exception:
                polarity = 0.5
        elif language == "zh" and self._snownlp is not None:
            try:
                polarity = round(float(self._snownlp(text).sentiments), 3)
            except Exception:
                polarity = 0.5

        if positive_hits or negative_hits:
            polarity += min(positive_hits * 0.12, 0.35)
            polarity -= min(negative_hits * 0.15, 0.4)
        polarity = max(0.0, min(1.0, polarity))

        urgency = min(1.0, urgency_hits * 0.25)
        frustration = min(1.0, frustration_hits * 0.25)

        sentences = [segment for segment in re.split(r"[.!?\u3002\uff01\uff1f]", text) if segment.strip()]
        words = re.findall(r"[\w-]+", text)
        avg_word_length = sum(len(word) for word in words) / max(1, len(words))
        formality = min(1.0, 0.3 + (avg_word_length / 10) + (len(sentences) / 10))
        confidence = min(0.95, 0.55 + (len(words) / 200) + ((positive_hits + negative_hits + urgency_hits) / 10))

        return Sentiment(
            polarity=round(polarity, 3),
            urgency=round(urgency, 3),
            frustration=round(frustration, 3),
            formality=round(formality, 3),
            confidence=round(confidence, 3),
        )

    def backend_name(self) -> str:
        if self._vader is not None and self._snownlp is not None:
            return "vader+snownlp"
        if self._vader is not None:
            return "vader+rules"
        if self._snownlp is not None:
            return "snownlp+rules"
        return "rules"

    def runtime_status(self) -> dict:
        return {
            "component": "sentiment_analysis",
            "backend": self.backend_name(),
            "english_ready": self._vader is not None,
            "chinese_ready": self._snownlp is not None,
        }
