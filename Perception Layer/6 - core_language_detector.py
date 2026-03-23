import fasttext
import re
from pathlib import Path

class LanguageDetector:
    """语言检测器 - 使用 fasttext 预训练模型"""
    
    def __init__(self, model_path: str = "data/fasttext/lid.176.bin"):
        self.model_path = Path(model_path)
        if not self.model_path.exists():
            raise FileNotFoundError(
                f"Language detection model not found at {model_path}. "
                "Run scripts/download_models.py first."
            )
        self.model = fasttext.load_model(str(model_path))
        
    def detect(self, text: str) -> dict:
        """
        检测文本语言
        返回: {"language": "en", "confidence": 0.95}
        """
        if not text or not text.strip():
            return {"language": "unknown", "confidence": 0.0}
            
        # 清理文本：fasttext 对长文本更好
        clean_text = re.sub(r'\s+', ' ', text.strip())[:1000]
        
        # 预测
        predictions = self.model.predict(clean_text, k=1)
        lang = predictions[0][0].replace('__label__', '')
        confidence = float(predictions[1][0])
        
        # 只支持中英文，其他归为英文（兜底）
        if lang not in ['en', 'zh']:
            lang = 'en'
            confidence = confidence * 0.8  # 降低置信度
            
        return {
            "language": lang,
            "confidence": round(confidence, 3)
        }