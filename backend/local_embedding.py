import logging
from typing import List
from langchain_huggingface import HuggingFaceEmbeddings
from pyvi import ViTokenizer

logger = logging.getLogger(__name__)

class VietnameseHuggingFaceEmbeddings(HuggingFaceEmbeddings):
    """
    Class này tự động tách từ (segmentation) bằng PyVi trước khi đưa vào model.
    Giúp tương thích với cách train của model DEk21_hcmute_embedding.
    """
    def __init__(self, model_name: str, device: str = "cpu"):
        super().__init__(
            model_name=model_name,
            model_kwargs={'device': device},
            encode_kwargs={'normalize_embeddings': True} # Cosine similarity needs normalization
        )

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        # Tokenize each document before embedding
        processed_texts = [ViTokenizer.tokenize(text) for text in texts]
        return super().embed_documents(processed_texts)

    def embed_query(self, text: str) -> List[float]:
        # Tokenize the query text
        processed_text = ViTokenizer.tokenize(text)
        return super().embed_query(processed_text)

