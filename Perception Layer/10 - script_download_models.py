#!/usr/bin/env python3
"""
下载所需的 NLP 模型
"""

import os
import sys
import requests
from pathlib import Path
import spacy

def download_file(url, dest_path):
    """下载文件"""
    dest_path = Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    
    if dest_path.exists():
        print(f"File already exists: {dest_path}")
        return
        
    print(f"Downloading {url} to {dest_path}...")
    response = requests.get(url, stream=True)
    response.raise_for_status()
    
    with open(dest_path, 'wb') as f:
        for chunk in response.iter_content(chunk_size=8192):
            f.write(chunk)
    print("Done")

def main():
    """主函数"""
    print("Downloading models for Perception Layer...")
    
    # 创建数据目录
    data_dir = Path("data")
    data_dir.mkdir(exist_ok=True)
    
    # 1. 下载 fasttext 语言检测模型
    fasttext_dir = data_dir / "fasttext"
    fasttext_dir.mkdir(exist_ok=True)
    
    fasttext_model = fasttext_dir / "lid.176.bin"
    if not fasttext_model.exists():
        download_file(
            "https://dl.fbaipublicfiles.com/fasttext/supervised-models/lid.176.bin",
            fasttext_model
        )
    
    # 2. 下载 spaCy 模型
    print("\nDownloading spaCy models...")
    spacy.cli.download("en_core_web_sm")
    spacy.cli.download("zh_core_web_sm")
    
    # 3. 创建自定义词典文件（如果不存在）
    custom_dict = data_dir / "custom_entities.txt"
    if not custom_dict.exists():
        with open(custom_dict, 'w', encoding='utf-8') as f:
            f.write("# 格式: 实体文本\t类型\n")
            f.write("OKR\tPROJECT_CODE\n")
            f.write("飞书\tORGANIZATION\n")
            f.write("张一鸣\tPERSON\n")
        print(f"Created custom dictionary: {custom_dict}")
    
    print("\nAll models downloaded successfully!")
    print("\nNext steps:")
    print("1. Set up environment variables (cp .env.example .env)")
    print("2. Ensure Redis is running")
    print("3. Run: python main.py")

if __name__ == "__main__":
    main()