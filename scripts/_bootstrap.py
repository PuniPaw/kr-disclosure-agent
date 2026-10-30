"""scripts/ 에서 pip install 없이 src/ 를 import 하기 위한 경로 설정."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
CACHE = os.path.join(ROOT, ".cache")
OUT = os.path.join(ROOT, "out")
