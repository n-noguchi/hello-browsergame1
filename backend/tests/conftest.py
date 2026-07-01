"""テスト実行時に app パッケージを import 可能にする。"""
import os
import sys

# テスト用DB（本番データと分離）
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_data/test.db")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
