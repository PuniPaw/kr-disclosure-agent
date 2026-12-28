"""scripts/ 에서 저장소 루트의 kdisclose 를 import 하기 위한 경로 설정."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "out")
