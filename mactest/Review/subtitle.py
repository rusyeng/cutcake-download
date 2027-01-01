#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CutCake 자막 디자인 — 글을 디자인된 투명 PNG 로 만듭니다.

  python3 Review/subtitle.py list
  python3 Review/subtitle.py render --design cinema --role title --text "서울, 3박 4일" --frame 1080x1920 --out Exports/cap/01.png
  python3 Review/subtitle.py render --design interview --role name --text "김찬호" --sub "시네마서울 대표" --frame 1920x1080 --out Exports/cap/02.png

결과(JSON)의 "overlay" 를 EDL 의 overlays 에 그대로 넣고 start·end 만 채우면 됩니다.
글 안에서 *별표로 감싼 말* 은 강조색으로, 줄바꿈은 \\n 으로 적습니다.
글꼴은 모두 SIL Open Font License 글꼴이고, 처음 쓸 때 _build/fonts 에 내려받습니다.
"""
import argparse
import hashlib
import json
import math
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR = ROOT / "_build" / "fonts"

try:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import platform_util  # noqa: F401  (맥 인증서·UTF-8 설정)
except Exception:
    pass

_GF = "https://raw.githubusercontent.com/google/fonts/99c71a05dd6b9e1224bd42d3ecef52ad91f72f65/ofl/"
_PR = "https://raw.githubusercontent.com/orioncactus/pretendard/7aeb0698819be2b4097dae8ec8fe6a795e5cf3ae/packages/pretendard/dist/public/static/"
# 이름: (받는 곳, 저장 파일 이름, 크기 확인용 바이트 수)
FONTS = {
    "pretendard-light": (_PR + "Pretendard-Light.otf", "Pretendard-Light.otf", 1599968),
    "pretendard-regular": (_PR + "Pretendard-Regular.otf", "Pretendard-Regular.otf", 1574352),
    "pretendard-medium": (_PR + "Pretendard-Medium.otf", "Pretendard-Medium.otf", 1584068),
    "pretendard-semibold": (_PR + "Pretendard-SemiBold.otf", "Pretendard-SemiBold.otf", 1583704),
    "pretendard-bold": (_PR + "Pretendard-Bold.otf", "Pretendard-Bold.otf", 1576660),
    "pretendard-extrabold": (_PR + "Pretendard-ExtraBold.otf", "Pretendard-ExtraBold.otf", 1568512),
    "pretendard-black": (_PR + "Pretendard-Black.otf", "Pretendard-Black.otf", 1559552),
    "myeongjo": (_GF + "nanummyeongjo/NanumMyeongjo-Regular.ttf", "NanumMyeongjo-Regular.ttf", 3058408),
    "myeongjo-extrabold": (_GF + "nanummyeongjo/NanumMyeongjo-ExtraBold.ttf", "NanumMyeongjo-ExtraBold.ttf", 3180888),
    "hahmlet": (_GF + "hahmlet/Hahmlet%5Bwght%5D.ttf", "Hahmlet-VF.ttf", 3559144),
    "gaegu-bold": (_GF + "gaegu/Gaegu-Bold.ttf", "Gaegu-Bold.ttf", 2962664),
    "jua": (_GF + "jua/Jua-Regular.ttf", "Jua-Regular.ttf", 2119352),
    "blackhan": (_GF + "blackhansans/BlackHanSans-Regular.ttf", "BlackHanSans-Regular.ttf", 998424),
    "dohyeon": (_GF + "dohyeon/DoHyeon-Regular.ttf", "DoHyeon-Regular.ttf", 879764),
    "gasoek": (_GF + "gasoekone/GasoekOne-Regular.ttf", "GasoekOne-Regular.ttf", 1061372),
    "orbit": (_GF + "orbit/Orbit-Regular.ttf", "Orbit-Regular.ttf", 784480),
    "cormorant": (_GF + "cormorantgaramond/CormorantGaramond%5Bwght%5D.ttf", "CormorantGaramond-VF.ttf", 1195560),
    "cormorant-italic": (_GF + "cormorantgaramond/CormorantGaramond-Italic%5Bwght%5D.ttf", "CormorantGaramond-Italic-VF.ttf", 715644),
    "playfair-italic": (_GF + "playfairdisplay/PlayfairDisplay-Italic%5Bwght%5D.ttf", "PlayfairDisplay-Italic-VF.ttf", 278688),
    "dmserif": (_GF + "dmserifdisplay/DMSerifDisplay-Regular.ttf", "DMSerifDisplay-Regular.ttf", 76580),
    "montserrat": (_GF + "montserrat/Montserrat%5Bwght%5D.ttf", "Montserrat-VF.ttf", 744936),
    "anton": (_GF + "anton/Anton-Regular.ttf", "Anton-Regular.ttf", 170812),
    "bebas": (_GF + "bebasneue/BebasNeue-Regular.ttf", "BebasNeue-Regular.ttf", 61400),
    "spacemono": (_GF + "spacemono/SpaceMono-Regular.ttf", "SpaceMono-Regular.ttf", 99356),
}
_SYS_FALLBACK = ["/System/Library/Fonts/AppleSDGothicNeo.ttc", "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
                 "C:/Windows/Fonts/malgunbd.ttf", "C:/Windows/Fonts/malgun.ttf",
                 "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf"]

ROLES = ["title", "caption", "point", "name", "label"]
ROLE_KO = {"title": "제목", "caption": "기본 자막", "point": "강조", "name": "이름표", "label": "장소·날짜"}

W_, K_ = "#FFFFFF", "#0B0B0C"


def _sh(op=0.55, blur=0.5, dy=0.12, dx=0.0, color="#000000"):
    return {"color": color, "opacity": op, "blur": blur, "dx": dx, "dy": dy}


# 크기·간격 단위 u = sqrt(가로×세로)/100 (1920×1080 과 1080×1920 모두 14.4px). size 는 u 배수.
DESIGNS = [
    {"id": "clean", "name": "클린", "en": "Clean", "for": "어디에나 · 기본", "accent": "#FFD84D",
     "desc": "흰 고딕에 부드러운 그림자. 화면을 가리지 않는 기본형입니다.",
     "roles": {
         "title": {"font": "pretendard-bold", "size": 7.2, "fill": W_, "tracking": -0.01, "shadow": _sh(0.5, 0.9, 0.16)},
         "caption": {"font": "pretendard-semibold", "size": 3.7, "fill": W_, "shadow": _sh(0.7, 0.45, 0.1), "stroke": {"color": "#000000", "width": 0.06, "opacity": 0.35}},
         "point": {"font": "pretendard-extrabold", "size": 5.0, "fill": "accent", "shadow": _sh(0.7, 0.5, 0.12)},
         "name": {"font": "pretendard-bold", "size": 3.9, "fill": W_, "shadow": _sh(0.65, 0.5, 0.1),
                  "sub": {"font": "pretendard-regular", "size": 2.5, "fill": "#FFFFFFD9", "gap": 0.5}, "align": "left"},
         "label": {"font": "pretendard-medium", "size": 2.6, "fill": W_, "tracking": 0.08, "shadow": _sh(0.6, 0.4, 0.08), "align": "left"},
     }},
    {"id": "cinema", "name": "시네마", "en": "Cinema", "for": "스케치 · 여행 · 브랜드 필름", "accent": "#E9D8B4",
     "desc": "넓은 자간의 명조와 가는 선. 영화 타이틀처럼 조용하고 고급스럽습니다.",
     "roles": {
         "title": {"font": "myeongjo", "latin": "cormorant", "latin_scale": 1.16, "size": 6.6, "fill": "#F7F3EA", "tracking": 0.22,
                   "shadow": _sh(0.6, 0.8, 0.1), "rule": {"where": "below", "width": 0.42, "thickness": 0.07, "gap": 1.25, "color": "accent"},
                   "sub": {"font": "cormorant-italic", "wght": 500, "size": 3.0, "fill": "accent", "tracking": 0.1, "gap": 2.3}},
         "caption": {"font": "myeongjo", "latin": "cormorant", "latin_scale": 1.14, "size": 3.3, "fill": "#F7F3EA", "tracking": 0.05, "shadow": _sh(0.75, 0.45, 0.08)},
         "point": {"font": "myeongjo-extrabold", "latin": "cormorant", "latin_wght": 700, "latin_scale": 1.14, "size": 4.8, "fill": "accent", "tracking": 0.08, "shadow": _sh(0.7, 0.5, 0.1)},
         "name": {"font": "myeongjo-extrabold", "latin": "cormorant", "latin_wght": 700, "latin_scale": 1.14, "size": 3.8, "fill": "#F7F3EA", "tracking": 0.12, "shadow": _sh(0.7, 0.5, 0.08),
                  "bar": {"side": "left", "color": "accent", "thickness": 0.09, "gap": 1.1},
                  "sub": {"font": "cormorant-italic", "hangul": "myeongjo", "wght": 500, "size": 2.6, "fill": "accent", "tracking": 0.06, "gap": 0.6}, "align": "left"},
         "label": {"font": "cormorant", "hangul": "myeongjo", "hangul_scale": 0.86, "wght": 500, "size": 2.9, "fill": "#F7F3EA", "tracking": 0.3, "upper": True,
                   "shadow": _sh(0.6, 0.4, 0.06), "align": "left"},
     }},
    {"id": "wedding", "name": "웨딩 클래식", "en": "Wedding Classic", "for": "웨딩 본식 · 식전 영상", "accent": "#E7CFA6",
     "desc": "필기체 영문과 명조 한글, 가는 선 장식. 청첩장 같은 격식을 냅니다.",
     "roles": {
         "title": {"font": "cormorant-italic", "hangul": "myeongjo", "hangul_scale": 0.8, "wght": 500, "size": 8.6, "fill": "#FBF6EC", "tracking": 0.02,
                   "shadow": _sh(0.6, 0.9, 0.1), "ornament": {"color": "accent", "width": 0.5, "thickness": 0.06, "gap": 2.4},
                   "sub": {"font": "myeongjo", "latin": "cormorant", "latin_scale": 1.15, "size": 2.7, "fill": "accent", "tracking": 0.34, "gap": 3.4}},
         "caption": {"font": "myeongjo", "latin": "cormorant-italic", "latin_scale": 1.18, "size": 3.3, "fill": "#FBF6EC", "tracking": 0.04, "shadow": _sh(0.7, 0.5, 0.08)},
         "point": {"font": "cormorant-italic", "hangul": "myeongjo-extrabold", "hangul_scale": 0.8, "wght": 600, "size": 5.6, "fill": "accent", "shadow": _sh(0.65, 0.6, 0.1)},
         "name": {"font": "myeongjo-extrabold", "latin": "cormorant", "latin_wght": 700, "latin_scale": 1.15, "size": 3.8, "fill": "#FBF6EC", "tracking": 0.2, "shadow": _sh(0.65, 0.5, 0.08),
                  "rule": {"where": "above", "width": 1.0, "thickness": 0.06, "gap": 0.9, "color": "accent"},
                  "sub": {"font": "cormorant-italic", "hangul": "myeongjo", "hangul_scale": 0.82, "wght": 500, "size": 2.9, "fill": "accent", "tracking": 0.05, "gap": 0.6}},
         "label": {"font": "cormorant", "hangul": "myeongjo", "hangul_scale": 0.84, "wght": 500, "size": 2.8, "fill": "#FBF6EC", "tracking": 0.36, "upper": True, "shadow": _sh(0.55, 0.4, 0.06)},
     }},
    {"id": "wedding-modern", "name": "웨딩 모던", "en": "Wedding Modern", "for": "웨딩 · 스냅 · 프러포즈", "accent": "#FFFFFF",
     "desc": "얇은 고딕을 넓게 벌려 여백으로 말하는 미니멀 웨딩입니다.",
     "roles": {
         "title": {"font": "pretendard-light", "latin": "montserrat", "latin_wght": 300, "size": 5.6, "fill": W_, "tracking": 0.42, "upper": True, "shadow": _sh(0.6, 0.8, 0.08),
                   "sub": {"font": "pretendard-regular", "latin": "montserrat", "latin_wght": 400, "size": 2.3, "fill": "#FFFFFFE0", "tracking": 0.5, "gap": 2.2, "upper": True}},
         "caption": {"font": "pretendard-regular", "size": 3.2, "fill": W_, "tracking": 0.06, "shadow": _sh(0.7, 0.5, 0.08)},
         "point": {"font": "pretendard-medium", "latin": "montserrat", "latin_wght": 500, "size": 4.4, "fill": W_, "tracking": 0.2,
                   "rule": {"where": "below", "width": 1.0, "thickness": 0.07, "gap": 0.8, "color": "accent"}, "shadow": _sh(0.6, 0.5, 0.08)},
         "name": {"font": "pretendard-medium", "latin": "montserrat", "latin_wght": 500, "size": 3.4, "fill": W_, "tracking": 0.3, "upper": True, "shadow": _sh(0.6, 0.5, 0.08),
                  "sub": {"font": "pretendard-light", "latin": "montserrat", "latin_wght": 300, "size": 2.2, "fill": "#FFFFFFE0", "tracking": 0.34, "gap": 0.8, "upper": True}},
         "label": {"font": "montserrat", "hangul": "pretendard-regular", "wght": 400, "size": 2.2, "fill": W_, "tracking": 0.5, "upper": True, "shadow": _sh(0.55, 0.4, 0.06)},
     }},
    {"id": "vlog", "name": "브이로그", "en": "Vlog", "for": "일상 · 여행 브이로그", "accent": "#FFE066",
     "desc": "손글씨에 형광펜 강조. 친근하지만 지저분하지 않게 다듬었습니다.",
     "roles": {
         "title": {"font": "gaegu-bold", "size": 9.4, "fill": W_, "stroke": {"color": "#1B1B1F", "width": 0.42}, "shadow": _sh(0.35, 0.0, 0.3, 0.14, "#1B1B1F"), "line": 1.0},
         "caption": {"font": "gaegu-bold", "size": 4.8, "fill": W_, "stroke": {"color": "#1B1B1F", "width": 0.3}},
         "point": {"font": "gaegu-bold", "size": 6.2, "fill": "#1B1B1F", "marker": {"color": "accent", "top": -0.16, "bottom": 1.2, "pad": 0.55, "radius": 0.3}, "tilt": -1.5},
         "name": {"font": "gaegu-bold", "size": 4.8, "fill": "#1B1B1F", "box": {"color": "#FFFFFF", "pad_x": 1.0, "pad_y": 0.64, "radius": 0.6, "tilt": -2.0},
                  "shadow": None, "box_shadow": _sh(0.28, 0.0, 0.22, 0.12, "#1B1B1F"),
                  "sub": {"font": "gaegu-bold", "size": 3.2, "fill": "#55555C", "gap": 0.1}},
         "label": {"font": "gaegu-bold", "size": 3.8, "fill": W_, "stroke": {"color": "#1B1B1F", "width": 0.26}, "prefix": "📍", "align": "left"},
     }},
    {"id": "bubble", "name": "말풍선", "en": "Bubble", "for": "브이로그 · 리뷰 · 먹방", "accent": "#FF7A59",
     "desc": "둥근 글자를 알약 모양 바탕에 담았습니다. 어떤 배경에서도 읽힙니다.",
     "roles": {
         "title": {"font": "jua", "size": 7.6, "fill": "#1D1D22", "box": {"color": "#FFFFFF", "pad_x": 1.79, "pad_y": 1.42, "radius": 99},
                   "box_shadow": _sh(0.25, 0.7, 0.3)},
         "caption": {"font": "jua", "size": 3.9, "fill": "#1D1D22", "box": {"color": "#FFFFFFF2", "pad_x": 1.18, "pad_y": 0.98, "radius": 99}, "box_shadow": _sh(0.22, 0.5, 0.2)},
         "point": {"font": "jua", "size": 5.0, "fill": "#FFFFFF", "box": {"color": "accent", "pad_x": 1.34, "pad_y": 1.07, "radius": 99}, "box_shadow": _sh(0.25, 0.5, 0.22)},
         "name": {"font": "jua", "size": 3.9, "fill": "#FFFFFF", "box": {"color": "#1D1D22", "pad_x": 1.23, "pad_y": 0.98, "radius": 99}, "box_shadow": _sh(0.25, 0.5, 0.2),
                  "sub": {"font": "jua", "size": 2.7, "fill": "accent", "gap": 0.15, "inline": True}},
         "label": {"font": "jua", "size": 2.9, "fill": "#1D1D22", "box": {"color": "#FFFFFFEB", "pad_x": 0.95, "pad_y": 0.73, "radius": 99, "dot": "accent"}, "align": "left"},
     }},
    {"id": "bold", "name": "볼드", "en": "Bold", "for": "예능 · 챌린지 · 하이라이트", "accent": "#FFE600",
     "desc": "두꺼운 글자와 굵은 외곽선. 한눈에 꽂히는 예능 자막입니다.",
     "roles": {
         "title": {"font": "blackhan", "size": 9.6, "fill": "accent", "stroke": {"color": "#0A0A0A", "width": 0.55}, "shadow": _sh(1.0, 0.0, 0.42, 0.3, "#0A0A0A"), "line": 1.02},
         "caption": {"font": "blackhan", "size": 4.9, "fill": W_, "stroke": {"color": "#0A0A0A", "width": 0.4}},
         "point": {"font": "blackhan", "size": 6.6, "fill": "accent", "stroke": {"color": "#0A0A0A", "width": 0.46}, "shadow": _sh(1.0, 0.0, 0.32, 0.24, "#0A0A0A"), "tilt": -3.0},
         "name": {"font": "blackhan", "size": 4.4, "fill": "#0A0A0A", "box": {"color": "accent", "pad_x": 0.9, "pad_y": 0.56, "radius": 0.12, "main_only": True},
                  "sub": {"font": "pretendard-extrabold", "size": 2.6, "fill": W_, "gap": 0.5, "stroke": {"color": "#0A0A0A", "width": 0.26}}, "align": "left"},
         "label": {"font": "blackhan", "size": 3.2, "fill": W_, "box": {"color": "#0A0A0A", "pad_x": 0.8, "pad_y": 0.50, "radius": 0.1}, "align": "left"},
     }},
    {"id": "info", "name": "정보", "en": "Info", "for": "정보 · 리뷰 · 튜토리얼", "accent": "#3D8BFF",
     "desc": "검은 바탕과 포인트색 막대. 숫자와 핵심어가 또렷합니다.",
     "roles": {
         "title": {"font": "pretendard-black", "size": 7.2, "fill": W_, "tracking": -0.02, "box": {"color": "#0C0D10F0", "pad_x": 1.4, "pad_y": 1.16, "radius": 0.45},
                   "bar": {"side": "left", "color": "accent", "thickness": 0.42, "gap": 0, "inside": True}, "em_fill": "accent"},
         "caption": {"font": "pretendard-bold", "size": 3.6, "fill": W_, "box": {"color": "#0C0D10E0", "pad_x": 0.95, "pad_y": 0.75, "radius": 0.36}, "em_fill": "accent"},
         "point": {"font": "pretendard-black", "size": 4.8, "fill": "#0C0D10", "box": {"color": "accent", "pad_x": 1.0, "pad_y": 0.75, "radius": 0.36}},
         "name": {"font": "pretendard-extrabold", "size": 3.7, "fill": W_, "box": {"color": "#0C0D10EB", "pad_x": 1.1, "pad_y": 0.89, "radius": 0.4},
                  "bar": {"side": "left", "color": "accent", "thickness": 0.3, "gap": 0, "inside": True},
                  "sub": {"font": "pretendard-medium", "size": 2.4, "fill": "#FFFFFFC8", "gap": 0.4}, "align": "left"},
         "label": {"font": "pretendard-bold", "size": 2.5, "fill": "#0C0D10", "tracking": 0.04, "box": {"color": "accent", "pad_x": 0.7, "pad_y": 0.50, "radius": 0.28}, "align": "left"},
     }},
    {"id": "interview", "name": "인터뷰", "en": "Interview", "for": "인터뷰 · 강연 · 기업 영상", "accent": "#35C2A1",
     "desc": "방송 하단 자막 형식. 이름과 직함을 단정하게 올립니다.",
     "roles": {
         "title": {"font": "pretendard-bold", "size": 6.2, "fill": W_, "tracking": -0.01, "shadow": _sh(0.5, 0.8, 0.12),
                   "bar": {"side": "top", "color": "accent", "thickness": 0.22, "gap": 1.0, "length": 3.2},
                   "sub": {"font": "pretendard-regular", "size": 2.8, "fill": "#FFFFFFD9", "gap": 0.9}, "align": "left"},
         "caption": {"font": "pretendard-medium", "size": 3.5, "fill": W_, "box": {"color": "#00000099", "pad_x": 0.9, "pad_y": 0.64, "radius": 0.2}, "em_fill": "accent"},
         "point": {"font": "pretendard-bold", "size": 4.4, "fill": W_, "shadow": _sh(0.65, 0.5, 0.1),
                   "quote": {"color": "accent", "font": "dmserif", "scale": 2.4}},
         "name": {"font": "pretendard-bold", "size": 4.0, "fill": W_, "plate": {"from": "#000000B8", "to": "#00000000", "pad_x": 1.2, "pad_y": 1.03, "extend": 9.0},
                  "bar": {"side": "left", "color": "accent", "thickness": 0.26, "gap": 0, "inside": True},
                  "sub": {"font": "pretendard-regular", "size": 2.5, "fill": "#FFFFFFD0", "gap": 0.42}, "align": "left"},
         "label": {"font": "pretendard-semibold", "size": 2.4, "fill": W_, "tracking": 0.12, "upper": True,
                   "bar": {"side": "left", "color": "accent", "thickness": 0.16, "gap": 0.6}, "shadow": _sh(0.6, 0.4, 0.06), "align": "left"},
     }},
    {"id": "docu", "name": "다큐", "en": "Documentary", "for": "다큐 · 기록 영상 · 내레이션", "accent": "#D9D2C3",
     "desc": "작은 세리프를 낮게 깔아 화면이 주인공이 되게 합니다.",
     "roles": {
         "title": {"font": "hahmlet", "wght": 300, "size": 5.8, "fill": "#F4F1EA", "tracking": 0.14, "shadow": _sh(0.45, 0.8, 0.08),
                   "sub": {"font": "spacemono", "hangul": "orbit", "size": 2.0, "fill": "accent", "tracking": 0.3, "gap": 1.5, "upper": True}},
         "caption": {"font": "hahmlet", "wght": 400, "size": 3.1, "fill": "#F4F1EA", "tracking": 0.03, "shadow": _sh(0.8, 0.4, 0.07)},
         "point": {"font": "hahmlet", "wght": 600, "size": 4.2, "fill": "#F4F1EA", "tracking": 0.06, "shadow": _sh(0.7, 0.5, 0.08),
                   "rule": {"where": "below", "width": 0.3, "thickness": 0.06, "gap": 1.0, "color": "accent"}},
         "name": {"font": "hahmlet", "wght": 600, "size": 3.5, "fill": "#F4F1EA", "tracking": 0.08, "shadow": _sh(0.7, 0.5, 0.08),
                  "sub": {"font": "spacemono", "hangul": "orbit", "size": 1.9, "fill": "accent", "tracking": 0.24, "gap": 0.6, "upper": True}, "align": "left"},
         "label": {"font": "spacemono", "hangul": "orbit", "size": 2.0, "fill": "#F4F1EA", "tracking": 0.28, "upper": True, "shadow": _sh(0.65, 0.35, 0.05), "align": "left"},
     }},
    {"id": "active", "name": "액티브", "en": "Active", "for": "스포츠 · 아웃도어 · 행사 스케치", "accent": "#FF4B2B",
     "desc": "기울인 굵은 글자와 사선 박스. 속도감 있는 현장 영상에 맞습니다.",
     "roles": {
         "title": {"font": "gasoek", "latin": "anton", "latin_scale": 1.06, "size": 8.4, "fill": W_, "skew": 0.2, "tracking": 0.0, "shadow": _sh(0.5, 0.6, 0.14), "line": 1.04,
                   "sub": {"font": "pretendard-extrabold", "size": 2.6, "fill": W_, "tracking": 0.2, "gap": 1.0, "skew": 0.2, "upper": True,
                           "box": {"color": "accent", "pad_x": 0.8, "pad_y": 0.47, "radius": 0.0}}},
         "caption": {"font": "pretendard-extrabold", "size": 3.7, "fill": W_, "skew": 0.14, "shadow": _sh(0.75, 0.4, 0.1), "em_fill": "accent"},
         "point": {"font": "gasoek", "latin": "anton", "latin_scale": 1.06, "size": 5.6, "fill": W_, "skew": 0.2, "box": {"color": "accent", "pad_x": 1.1, "pad_y": 0.64, "radius": 0.0}},
         "name": {"font": "pretendard-black", "size": 3.9, "fill": "#0B0B0C", "skew": 0.16, "box": {"color": "#FFFFFF", "pad_x": 1.0, "pad_y": 0.61, "radius": 0.0},
                  "sub": {"font": "pretendard-bold", "size": 2.4, "fill": W_, "gap": 0.5, "skew": 0.16, "box": {"color": "accent", "pad_x": 0.8, "pad_y": 0.45, "radius": 0.0}}, "align": "left"},
         "label": {"font": "anton", "hangul": "pretendard-black", "hangul_scale": 0.8, "size": 2.8, "fill": W_, "tracking": 0.12, "skew": 0.16, "upper": True,
                   "bar": {"side": "left", "color": "accent", "thickness": 0.36, "gap": 0.6}, "shadow": _sh(0.6, 0.4, 0.08), "align": "left"},
     }},
    {"id": "film", "name": "필름", "en": "Film", "for": "감성 브이로그 · 여행 · 일상 기록", "accent": "#FF9A3D",
     "desc": "필름 카메라의 날짜 도장과 따뜻한 크림색 글자입니다.",
     "roles": {
         "title": {"font": "dohyeon", "latin": "bebas", "latin_scale": 1.12, "size": 7.4, "fill": "#FFF3DC", "tracking": 0.06, "shadow": _sh(0.5, 0.8, 0.12),
                   "sub": {"font": "orbit", "size": 2.3, "fill": "accent", "tracking": 0.2, "gap": 1.0, "glow": {"color": "accent", "blur": 0.5, "opacity": 0.75}}},
         "caption": {"font": "pretendard-medium", "size": 3.4, "fill": "#FFF3DC", "shadow": _sh(0.75, 0.45, 0.08)},
         "point": {"font": "dohyeon", "latin": "bebas", "latin_scale": 1.12, "size": 5.0, "fill": "accent", "tracking": 0.04, "shadow": _sh(0.7, 0.5, 0.1)},
         "name": {"font": "dohyeon", "size": 3.8, "fill": "#FFF3DC", "tracking": 0.04, "shadow": _sh(0.7, 0.5, 0.08),
                  "sub": {"font": "orbit", "size": 2.1, "fill": "accent", "tracking": 0.14, "gap": 0.5, "glow": {"color": "accent", "blur": 0.45, "opacity": 0.6}}, "align": "left"},
         "label": {"font": "orbit", "size": 2.9, "fill": "accent", "tracking": 0.16, "glow": {"color": "accent", "blur": 0.6, "opacity": 0.85}, "shadow": _sh(0.5, 0.3, 0.04), "align": "left"},
     }},
    {"id": "night", "name": "나이트", "en": "Night", "for": "공연 · 파티 · 야경", "accent": "#FF4FD8",
     "desc": "어두운 화면 위에서 빛나는 네온 글자입니다.",
     "roles": {
         "title": {"font": "pretendard-black", "latin": "bebas", "latin_scale": 1.2, "size": 8.0, "fill": W_, "tracking": 0.06,
                   "glow": {"color": "accent", "blur": 1.3, "opacity": 0.95, "spread": 0.12}, "shadow": None},
         "caption": {"font": "pretendard-bold", "size": 3.6, "fill": W_, "glow": {"color": "#000000", "blur": 0.6, "opacity": 0.8}, "em_fill": "accent"},
         "point": {"font": "pretendard-black", "latin": "bebas", "latin_scale": 1.2, "size": 5.2, "fill": "accent",
                   "glow": {"color": "accent", "blur": 1.0, "opacity": 0.8, "spread": 0.06}, "inner": "#FFFFFF"},
         "name": {"font": "pretendard-extrabold", "size": 3.8, "fill": W_, "glow": {"color": "accent", "blur": 0.8, "opacity": 0.7},
                  "sub": {"font": "pretendard-medium", "size": 2.4, "fill": "accent", "tracking": 0.1, "gap": 0.45}, "align": "left"},
         "label": {"font": "bebas", "hangul": "pretendard-bold", "hangul_scale": 0.78, "size": 3.2, "fill": W_, "tracking": 0.22,
                   "box": {"color": "#00000000", "pad_x": 0.8, "pad_y": 0.47, "radius": 0.2, "border": "accent", "border_w": 0.12},
                   "glow": {"color": "accent", "blur": 0.6, "opacity": 0.6}, "align": "left"},
     }},
    {"id": "magazine", "name": "매거진", "en": "Magazine", "for": "패션 · 브랜드 · 룩북", "accent": "#FFFFFF",
     "desc": "큰 세리프 제목과 작은 고딕. 잡지 표지 같은 대비를 냅니다.",
     "roles": {
         "title": {"font": "myeongjo-extrabold", "latin": "playfair-italic", "latin_wght": 500, "latin_scale": 1.12, "size": 9.6, "fill": W_, "tracking": -0.03, "line": 1.04, "shadow": _sh(0.4, 1.0, 0.1),
                   "sub": {"font": "pretendard-semibold", "latin": "montserrat", "latin_wght": 600, "size": 2.1, "fill": W_, "tracking": 0.46, "gap": 1.4, "upper": True}},
         "caption": {"font": "pretendard-medium", "size": 3.2, "fill": W_, "tracking": 0.02, "shadow": _sh(0.75, 0.45, 0.08)},
         "point": {"font": "playfair-italic", "hangul": "myeongjo-extrabold", "hangul_scale": 0.84, "wght": 600, "size": 5.6, "fill": W_, "shadow": _sh(0.6, 0.6, 0.1)},
         "name": {"font": "pretendard-bold", "latin": "montserrat", "latin_wght": 700, "size": 2.9, "fill": "#0B0B0C", "tracking": 0.18, "upper": True,
                  "box": {"color": "#FFFFFF", "pad_x": 0.9, "pad_y": 0.75, "radius": 0.0, "main_only": True},
                  "sub": {"font": "playfair-italic", "hangul": "myeongjo", "hangul_scale": 0.84, "wght": 500, "size": 2.8, "fill": W_, "gap": 0.6, "shadow": _sh(0.6, 0.4, 0.06)}, "align": "left"},
         "label": {"font": "montserrat", "hangul": "pretendard-semibold", "wght": 600, "size": 2.0, "fill": W_, "tracking": 0.5, "upper": True,
                   "box": {"color": "#00000000", "pad_x": 0.9, "pad_y": 0.64, "radius": 0.0, "border": "#FFFFFF", "border_w": 0.08}, "shadow": _sh(0.5, 0.4, 0.05), "align": "left"},
     }},
]
_BY_ID = {d["id"]: d for d in DESIGNS}
_BY_NAME = {d["name"]: d for d in DESIGNS}


def find_design(key):
    k = str(key or "").strip()
    return _BY_ID.get(k) or _BY_NAME.get(k) or next((d for d in DESIGNS if d["en"].lower() == k.lower()), None)


_FOR_EN = {"clean": "Anything · default", "cinema": "Event films · travel · brand films", "wedding": "Wedding ceremony films",
           "wedding-modern": "Weddings · snaps · proposals", "vlog": "Daily and travel vlogs", "bubble": "Vlogs · reviews · food",
           "bold": "Variety · challenges · highlights", "info": "Explainers · reviews · tutorials", "interview": "Interviews · talks · corporate",
           "docu": "Documentary · narration", "active": "Sports · outdoor · event recaps", "film": "Mood vlogs · travel · diaries",
           "night": "Concerts · parties · night scenes", "magazine": "Fashion · brands · lookbooks"}


def list_designs():
    return [{"id": d["id"], "name": d["name"], "en": d["en"], "for": d["for"], "for_en": _FOR_EN.get(d["id"], ""), "desc": d["desc"],
             "accent": d["accent"], "roles": ROLES} for d in DESIGNS]


# ---------- 글꼴 ----------
_font_note = []


def font_path(key):
    url, fname, size = FONTS[key]
    p = FONT_DIR / fname
    if p.exists() and p.stat().st_size == size:
        return p
    base = os.environ.get("CUTCAKE_FONT_BASE")          # 시험용: 미리 받아 둔 폴더
    if base and (Path(base) / fname).exists():
        return Path(base) / fname
    miss = FONT_DIR / (fname + ".miss")                  # 방금 받지 못한 글꼴은 15분 동안 다시 받지 않는다 (자막마다 기다리지 않게)
    try:
        if miss.exists() and time.time() - miss.stat().st_mtime < 900:
            _font_note.append(f"{fname}: 조금 전에 받지 못함")
            return None
    except Exception:
        pass
    try:                                                 # 끊기면 다시 해 보고, 받던 곳부터 이어서 받는다
        import netget
        netget.download(url, p, tries=2, timeout=30, size=size)
        try:
            miss.unlink()
        except Exception:
            pass
        return p
    except Exception as e:
        _font_note.append(f"{fname}: {e}")
        try:
            FONT_DIR.mkdir(parents=True, exist_ok=True)
            miss.write_text("", "utf-8")
            netget.log("subtitle_install", "글꼴 받기 안 됨:", fname, repr(e)[:300])
        except Exception:
            pass
        return None


def _load_font(key, px, wght=None):
    from PIL import ImageFont
    p = font_path(key)
    if p is None:
        for s in _SYS_FALLBACK:
            if os.path.exists(s):
                return ImageFont.truetype(s, px), True
        return ImageFont.load_default(), True
    f = ImageFont.truetype(str(p), px)
    if wght is not None:
        try:
            f.set_variation_by_axes([float(wght)])
        except Exception:
            pass
    return f, False


# 디자인 글꼴·Pretendard 어디에도 없는 글자(한자·가나·기호)를 그릴 때 차례로 찾아보는 컴퓨터 기본 글꼴
_SYS_TEXT = ["/System/Library/Fonts/AppleSDGothicNeo.ttc", "/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc",
             "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc", "/System/Library/Fonts/Apple Symbols.ttf", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
             "C:/Windows/Fonts/malgunbd.ttf", "C:/Windows/Fonts/malgun.ttf", "C:/Windows/Fonts/YuGothB.ttc", "C:/Windows/Fonts/msyhbd.ttc",
             "C:/Windows/Fonts/msgothic.ttc", "C:/Windows/Fonts/seguisym.ttf",
             "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
_sys_cache = {}


def _sys_fonts(px):
    if px not in _sys_cache:
        from PIL import ImageFont
        out = []
        for s in _SYS_TEXT:
            if os.path.exists(s):
                try:
                    out.append(ImageFont.truetype(s, px))
                except Exception:
                    pass
        _sys_cache[px] = out
    return _sys_cache[px]


def _is_syllable(ch):
    o = ord(ch)
    return 0xAC00 <= o <= 0xD7A3 or 0x3131 <= o <= 0x318E


_glyph_cache = {}


def _has_glyph(font, ch):
    """이 글꼴에 그 글자가 있는지: 없는 글자(빈 네모)와 그림이 같으면 없는 것."""
    k = (getattr(font, "path", None), font.size, ch)
    if k not in _glyph_cache:
        try:
            a = font.getmask(ch)
            if a.getbbox() is None:
                _glyph_cache[k] = False
            else:
                b = font.getmask("\uffff")
                _glyph_cache[k] = not (a.size == b.size and bytes(a) == bytes(b))
        except Exception:
            _glyph_cache[k] = True
    return _glyph_cache[k]


def _is_hangul(ch):
    o = ord(ch)
    return 0x1100 <= o <= 0x11FF or 0x3130 <= o <= 0x318F or 0xAC00 <= o <= 0xD7A3 or 0x3000 <= o <= 0x303F or 0x4E00 <= o <= 0x9FFF or 0xFF00 <= o <= 0xFFEF


def _rgba(c, accent, alpha=1.0):
    if c == "accent":
        c = accent
    c = c.lstrip("#")
    if len(c) == 6:
        c += "FF"
    r, g, b, a = (int(c[i:i + 2], 16) for i in (0, 2, 4, 6))
    return (r, g, b, int(round(a * alpha)))


class _Run:
    __slots__ = ("text", "font", "em", "dy")

    def __init__(self, text, font, em, dy=0):
        self.text, self.font, self.em, self.dy = text, font, em, dy


class _Block:
    """한 덩어리의 글(본문 또는 보조 글)을 줄·런으로 나눠 크기를 잰 것."""

    def __init__(self, text, st, u, S, state):
        from PIL import ImageFont  # noqa: F401
        self.st = st
        px = max(8, int(round(st["size"] * u * S)))
        self.px = px
        self.track = st.get("tracking", 0.0) * px
        main_is_latin = bool(st.get("hangul"))          # 주 글꼴이 영문 글꼴이면 한글은 hangul 글꼴로
        f_main, fb1 = _load_font(st["font"], px, st.get("wght"))
        f_fb, _ = _load_font("pretendard-bold" if st["font"] not in ("pretendard-light", "pretendard-regular", "myeongjo", "hahmlet", "cormorant", "cormorant-italic", "montserrat", "spacemono") else "pretendard-regular", px)
        digits_latin = bool(st.get("latin_digits", main_is_latin))
        f_alt = None
        if st.get("hangul"):
            f_alt, fb2 = _load_font(st["hangul"], max(8, int(round(px * st.get("hangul_scale", 0.86)))), st.get("hangul_wght"))
        elif st.get("latin"):
            f_alt, fb2 = _load_font(st["latin"], max(8, int(round(px * st.get("latin_scale", 1.0)))), st.get("latin_wght"))
        else:
            fb2 = False
        state["fallback"] = state.get("fallback") or fb1 or fb2
        if st.get("upper"):
            text = text.upper()
        # 디자인의 한글 글꼴에 없는 글자가 하나라도 있으면(손글씨·제목용 글꼴은 자주 쓰는 2,350자만 있다),
        # 그 글자만 다른 글꼴로 섞여 깨져 보이지 않게 이 자막의 한글을 통째로 Pretendard 로 그린다.
        f_han = f_alt if main_is_latin else f_main
        miss = sorted({c for c in text if _is_syllable(c) and f_han is not None and not _has_glyph(f_han, c) and _has_glyph(f_fb, c)})
        if miss:
            if main_is_latin:
                f_alt, _ = _load_font("pretendard-bold" if f_fb is not None and "Bold" in str(getattr(f_fb, "path", "")) else "pretendard-regular", f_alt.size)
            else:
                f_main = f_fb
            state.setdefault("swapped", [])
            state["swapped"] += [c for c in miss if c not in state["swapped"]]
        self.extra = []
        self.lines = []
        for raw in text.split("\n"):
            runs, em, buf, cur = [], False, "", None

            def flush():
                nonlocal buf
                if buf:
                    runs.append(_Run(buf, cur, em))
                    buf = ""
            for ch in raw:
                if ch == "*":
                    flush()
                    em = not em
                    continue
                if ch.isspace():
                    fnt = cur or f_main
                elif f_alt is None:
                    fnt = f_main
                elif ch.isdigit() or (not ch.isalnum() and not _is_hangul(ch)):
                    # 숫자·문장부호: 한글이 주 글꼴이면 한글 글꼴로 (영문 글꼴의 옛 숫자가 섞이지 않게)
                    fnt = (f_main if digits_latin else f_alt) if main_is_latin else (f_alt if digits_latin else f_main)
                    if not ch.isdigit() and cur is not None and cur is not f_fb:
                        fnt = cur
                else:
                    h = _is_hangul(ch)
                    fnt = (f_alt if h else f_main) if main_is_latin else (f_main if h else f_alt)
                if not ch.isspace() and not _has_glyph(fnt, ch):
                    other = f_alt if (f_alt is not None and fnt is f_main) else f_main
                    fnt = other if _has_glyph(other, ch) else f_fb
                    if not _has_glyph(fnt, ch):
                        # 어느 글꼴에도 없다 → 컴퓨터 기본 글꼴에서 찾고, 거기에도 없으면(이모지 등) 빈 네모로 그리지 않고 뺀다
                        fnt = next((x for x in _sys_fonts(px) if _has_glyph(x, ch)), None)
                        if fnt is None:
                            import unicodedata
                            if unicodedata.category(ch) not in ("Mn", "Me", "Cf", "Sk") and ch not in state.setdefault("dropped", []):
                                state["dropped"].append(ch)
                            continue
                        if all(fnt is not x for x in self.extra):
                            self.extra.append(fnt)
                if cur is not None and fnt is not cur:
                    flush()
                cur = fnt
                buf += ch
            flush()
            self.lines.append(runs)
        # 글꼴마다 기준선을 맞추고, 글자가 실제로 차지하는 위아래(대문자·한글 높이)를 기준으로 크기를 잰다
        fonts = [f for f in (f_main, f_alt, f_fb) if f is not None]
        self.base_asc = max(f.getmetrics()[0] for f in fonts)
        self.asc_of = {id(f): f.getmetrics()[0] for f in fonts + self.extra}
        has_h = any(_is_hangul(c) for c in text)
        ref_f = (f_alt if (main_is_latin and has_h and not any(c.isalpha() and not _is_hangul(c) for c in text)) else f_main) if f_alt is not None else f_main
        if f_alt is not None and not main_is_latin and not has_h:
            ref_f = f_alt
        dy = self.base_asc - self.asc_of[id(ref_f)]
        probe = "가힣" if (has_h and _has_glyph(ref_f, "가")) else "HX"
        bb = ref_f.getbbox(probe)
        self.ref_top, self.ref_bot = dy + bb[1], dy + bb[3]
        # 손글씨처럼 글자마다 높이가 다른 글꼴은 실제 글자 높이까지 넓힌다 (영문 내림 획 g·y 는 빼고)
        for runs in self.lines:
            for r in runs:
                t2 = "".join(c for c in r.text if _is_hangul(c) or c.isdigit() or c.isupper())
                if t2.strip():
                    b2 = r.font.getbbox(t2)
                    d2 = self.base_asc - self.asc_of[id(r.font)]
                    self.ref_top = min(self.ref_top, d2 + b2[1])
                    self.ref_bot = max(self.ref_bot, d2 + b2[3])
        self.line_h = int(round(px * 1.3 * st.get("line", 1.0)))
        self.glyph_h = self.ref_bot - self.ref_top
        self.widths = [self._line_w(r) for r in self.lines]
        self.w = int(math.ceil(max(self.widths) if self.widths else 0))
        self.h = self.line_h * (len(self.lines) - 1) + self.glyph_h if self.lines else 0

    def _run_w(self, run):
        if not self.track:
            return run.font.getlength(run.text)
        return sum(run.font.getlength(c) + self.track for c in run.text)

    def _line_w(self, runs):
        w = sum(self._run_w(r) for r in runs)
        return w - (self.track if self.track and runs else 0)

    def draw(self, draw, x0, y0, align, fill, em_fill, stroke_w=0, stroke_fill=None):
        """(x0,y0) 를 왼쪽 위로 해서 그린다. 각 줄의 사각형 목록을 돌려준다."""
        rects = []
        for i, runs in enumerate(self.lines):
            lw = self.widths[i]
            x = x0 + (0 if align == "left" else (self.w - lw) / 2 if align == "center" else self.w - lw)
            y = y0 + i * self.line_h - self.ref_top
            rects.append((x, y + self.ref_top, x + lw, y + self.ref_bot))
            for run in runs:
                col = em_fill if (run.em and em_fill) else fill
                yy = y + (self.base_asc - self.asc_of[id(run.font)])
                if self.track:
                    for c in run.text:
                        draw.text((x, yy), c, font=run.font, fill=col, stroke_width=stroke_w, stroke_fill=stroke_fill)
                        x += run.font.getlength(c) + self.track
                else:
                    draw.text((x, yy), run.text, font=run.font, fill=col, stroke_width=stroke_w, stroke_fill=stroke_fill)
                    x += run.font.getlength(run.text)
        return rects


def _shadow_layer(alpha, sh, u, S, accent):
    from PIL import Image, ImageFilter, ImageChops
    if not sh:
        return None
    a = alpha
    blur = sh.get("blur", 0.4) * u * S
    if blur > 0:
        a = a.filter(ImageFilter.GaussianBlur(blur))
    off = Image.new("L", a.size, 0)
    off.paste(a, (int(round(sh.get("dx", 0) * u * S)), int(round(sh.get("dy", 0.1) * u * S))))
    r, g, b, _ = _rgba(sh.get("color", "#000000"), accent)
    lay = Image.new("RGBA", a.size, (r, g, b, 0))
    lay.putalpha(off.point(lambda v: int(min(255, v * sh.get("opacity", 0.5)))))
    del ImageChops
    return lay


def render(design, role, text, frame=(1920, 1080), sub=None, pos=None, accent=None, scale=1.0, out=None, max_width=0.86):
    """디자인된 자막 PNG 를 만든다. 돌려주는 값: {"file","width","height","x","y","overlay",...}"""
    from PIL import Image, ImageDraw, ImageFilter, ImageChops
    d = find_design(design)
    if d is None:
        raise ValueError(f"없는 디자인: {design}")
    role = {"제목": "title", "기본": "caption", "기본 자막": "caption", "자막": "caption", "강조": "point", "이름표": "name", "이름": "name",
            "장소": "label", "날짜": "label", "장소·날짜": "label"}.get(role, role)
    if role not in d["roles"]:
        raise ValueError(f"없는 쓰임새: {role} (title·caption·point·name·label)")
    st = d["roles"][role]
    accent = accent or d["accent"]
    W, H = int(frame[0]), int(frame[1])
    u = math.sqrt(W * H) / 100.0 * float(scale)
    S = 2                                             # 2배로 그려서 줄인다 (가장자리가 매끈해짐)
    state = {}
    text = str(text).replace("\\n", "\n").strip()
    if st.get("prefix"):
        st = dict(st)
        st.pop("prefix")
    align = st.get("align", "center")

    def build(txt, sty):
        return _Block(txt, sty, u, S, state)
    main = build(text, st)
    # 너무 길면 줄을 나눈다 (가장 긴 줄이 화면 너비의 max_width 를 넘지 않게)
    limit = W * S * max_width
    guard = 0
    while main.w > limit and guard < 6:
        guard += 1
        lines = text.split("\n")
        i = max(range(len(lines)), key=lambda k: main.widths[k])
        ln = lines[i]
        cut = [k for k, c in enumerate(ln) if c == " "]
        if not cut:
            break
        mid = min(cut, key=lambda k: abs(k - len(ln) / 2))
        lines[i:i + 1] = [ln[:mid], ln[mid + 1:]]
        text = "\n".join(lines)
        main = build(text, st)
    sub_st = st.get("sub") if sub else None
    subb = build(str(sub).replace("\\n", "\n").strip(), sub_st) if sub_st else None
    inline = bool(sub_st and sub_st.get("inline"))

    pad = int(round((3.2 + (st.get("glow") or {}).get("blur", 0) * 2.2) * u * S))
    box = st.get("box")
    plate = st.get("plate")
    bx = (box or plate or {}).get("pad_x", 0) * u * S
    by = (box or plate or {}).get("pad_y", 0) * u * S
    gap = (sub_st.get("gap", 0.5) * u * S + (0 if sub_st.get("inline") else subb.px * 0.42)) if subb else 0
    sub_box = (sub_st or {}).get("box")
    sbx = (sub_box or {}).get("pad_x", 0) * u * S
    sby = (sub_box or {}).get("pad_y", 0) * u * S
    bar = st.get("bar")
    bar_th = (bar.get("thickness", 0.2) * u * S) if bar else 0
    bar_gap = (bar.get("gap", 0.6) * u * S) if bar else 0
    bar_in = bool(bar and bar.get("inside"))
    left_extra = (bar_th + bar_gap) if (bar and bar["side"] == "left") else 0
    top_extra = (bar_th + bar_gap) if (bar and bar["side"] == "top") else 0
    rule = st.get("rule")
    orn = st.get("ornament")
    quote = st.get("quote")

    main_only = bool(box and box.get("main_only") and subb)
    dot_w = (main.px * 0.72) if (box and box.get("dot")) else 0
    if inline:
        content_w = main.w + gap + u * S * 0.6 + subb.w
        content_h = max(main.h, subb.h)
    else:
        content_w = max(main.w, (subb.w + 2 * sbx) if subb else 0) + dot_w
        content_h = main.h + ((gap + subb.h + 2 * sby) if subb else 0)
    below_h = 0
    if main_only:                                         # 바탕은 본문만 감싸고 보조 글은 그 아래에
        below_h = gap + subb.h + 2 * sby + by
        content_w = max(main.w, subb.w - 2 * bx)
        content_h = main.h
    rule_h = 0
    if rule:
        rule_h = rule.get("gap", 1.0) * u * S + rule.get("thickness", 0.06) * u * S
        if subb and rule.get("where") != "above":
            rule_h = 0                                    # 선은 본문과 보조 글 사이 간격 안에 들어간다
    orn_h = (orn.get("gap", 1.4) * u * S + orn.get("thickness", 0.06) * u * S) if orn else 0
    q_w = 0
    if quote:
        qf, _ = _load_font(quote["font"], int(main.px * quote.get("scale", 2.2)))
        q_w = qf.getlength("“") + u * S * 0.5
    inner_w = content_w + left_extra * (0 if bar_in else 1) + q_w
    cw = int(math.ceil(inner_w + 2 * bx + (bar_th if bar_in else 0) + (plate.get("extend", 0) * u * S if plate else 0) + 2 * pad))
    ch = int(math.ceil(content_h + 2 * by + top_extra + rule_h + 2 * orn_h + 2 * pad + below_h))
    img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))

    # 글 왼쪽 위
    tx = pad + bx + (bar_th if bar_in else left_extra) + q_w
    ty = pad + by + top_extra + (orn_h if orn else 0) + (rule_h if rule and rule.get("where") == "above" else 0)
    box_rect = (pad, pad + (orn_h if orn else 0), pad + (main.w if main_only else inner_w) + 2 * bx + (bar_th if bar_in else 0), pad + (orn_h if orn else 0) + content_h + 2 * by + top_extra)
    if not bar_in and bar and bar["side"] == "left":
        box_rect = (pad + left_extra, box_rect[1], box_rect[2], box_rect[3])

    under = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))     # 글 아래에 깔리는 것(바탕·형광펜·막대)
    ud = ImageDraw.Draw(under)
    fill = _rgba(st["fill"], accent)
    em_fill = _rgba(st.get("em_fill", "accent"), accent)
    if st["fill"] == "accent" and "em_fill" not in st:
        em_fill = (255, 255, 255, 255)

    if plate:
        x0, y0, x1, y1 = box_rect
        x1 += plate.get("extend", 0) * u * S
        g = Image.linear_gradient("L").rotate(90, expand=True).resize((int(x1 - x0), int(y1 - y0)))
        c0, c1 = _rgba(plate["from"], accent), _rgba(plate["to"], accent)
        a = g.point(lambda v: int(c0[3] + (c1[3] - c0[3]) * (v / 255.0) ** 1.4))
        lay = Image.new("RGBA", a.size, c0[:3] + (0,))
        lay.putalpha(a)
        under.alpha_composite(lay, (int(x0), int(y0)))
    if box:
        x0, y0, x1, y1 = box_rect
        col = _rgba(box["color"], accent)
        rad = min(box.get("radius", 0) * u * S, (y1 - y0) / 2)
        if col[3] > 0:
            ud.rounded_rectangle((x0, y0, x1, y1), radius=rad, fill=col)
        if box.get("border"):
            ud.rounded_rectangle((x0, y0, x1, y1), radius=rad, outline=_rgba(box["border"], accent), width=max(1, int(round(box.get("border_w", 0.08) * u * S))))
        if box.get("dot"):
            r = main.px * 0.2
            cx, cy = x0 + bx * 0.95 + r, (y0 + y1) / 2
            ud.ellipse((cx - r, cy - r, cx + r, cy + r), fill=_rgba(box["dot"], accent))
            tx += dot_w
            content_w -= dot_w
    if bar:
        col = _rgba(bar["color"], accent)
        if bar["side"] == "left":
            x0 = pad
            y0, y1 = (box_rect[1], box_rect[3]) if (box or plate) else (ty + main.px * 0.08, ty + content_h - main.px * 0.02)
            ud.rectangle((x0, y0, x0 + bar_th, y1), fill=col)
        elif bar["side"] == "top":
            ln = bar.get("length", 3.0) * u * S
            ud.rectangle((tx, pad, tx + ln, pad + bar_th), fill=col)

    text_l = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    td = ImageDraw.Draw(text_l)
    stroke = st.get("stroke")
    sw = int(round(stroke["width"] * u * S)) if stroke else 0
    if inline:
        my = ty + (content_h - main.h) / 2
        rects = main.draw(td, tx, my, "left", fill, em_fill)
        sxx = tx + main.w + gap + u * S * 0.6
        subb.draw(td, sxx, ty + (content_h - subb.h) / 2 + main.px * 0.04, "left", _rgba(sub_st["fill"], accent), None)
    else:
        mx = tx + (0 if align == "left" else (content_w - main.w) / 2 if align == "center" else content_w - main.w)
        marker = st.get("marker")
        if marker:                                         # 형광펜: 글자 뒤 아래쪽에 깔리는 띠
            for (x0, y0, x1, y1) in main.draw(ImageDraw.Draw(Image.new("RGBA", (4, 4))), mx, ty, align, fill, em_fill):
                gh = y1 - y0
                p = marker.get("pad", 0.3) * u * S
                ud.rounded_rectangle((x0 - p, y0 + gh * marker.get("top", 0.45), x1 + p, y0 + gh * marker.get("bottom", 1.1)),
                                     radius=marker.get("radius", 0.2) * u * S, fill=_rgba(marker["color"], accent))
        if stroke:
            sl = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            main.draw(ImageDraw.Draw(sl), mx, ty, align, _rgba(stroke["color"], accent), _rgba(stroke["color"], accent), sw, _rgba(stroke["color"], accent))
            if stroke.get("opacity", 1) < 1:
                sl.putalpha(sl.getchannel("A").point(lambda v: int(v * stroke["opacity"])))
            text_l.alpha_composite(sl)
        rects = main.draw(td, mx, ty, align, fill, em_fill)
        if quote:
            qd = ImageDraw.Draw(text_l)
            qd.text((pad + bx, ty - main.px * 0.3), "“", font=qf, fill=_rgba(quote["color"], accent))
        if subb:
            sx = tx + (0 if align == "left" else (content_w - subb.w) / 2 if align == "center" else content_w - subb.w)
            sy = ty + main.h + gap + sby + (by if main_only else 0)
            if main_only:
                sx = pad if align == "left" else sx
            if sub_box:
                col = _rgba(sub_box["color"], accent)
                r = (sx - sbx, sy - sby, sx + subb.w + sbx, sy + subb.h + sby)
                if align == "left":
                    r = (tx, r[1], tx + subb.w + 2 * sbx, r[3])
                    sx = tx + sbx
                ud.rounded_rectangle(r, radius=sub_box.get("radius", 0) * u * S, fill=col)
            sst = sub_st.get("stroke")
            if sst:
                ssw = int(round(sst["width"] * u * S))
                subb.draw(td, sx, sy, align, _rgba(sst["color"], accent), None, ssw, _rgba(sst["color"], accent))
            if sub_st.get("glow"):
                gl = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
                subb.draw(ImageDraw.Draw(gl), sx, sy, align, _rgba(sub_st["glow"]["color"], accent), None)
                ga = gl.getchannel("A").filter(ImageFilter.GaussianBlur(sub_st["glow"]["blur"] * u * S)).point(lambda v: int(min(255, v * 1.6 * sub_st["glow"]["opacity"])))
                gl2 = Image.new("RGBA", (cw, ch), _rgba(sub_st["glow"]["color"], accent)[:3] + (0,))
                gl2.putalpha(ga)
                under.alpha_composite(gl2)
            subb.draw(td, sx, sy, align, _rgba(sub_st["fill"], accent), None)

    # 가는 선 장식
    if rule:
        col = _rgba(rule["color"], accent)
        th = max(1, int(round(rule.get("thickness", 0.06) * u * S)))
        rw = main.w * rule.get("width", 0.4) if rule.get("width", 1) <= 1.0 else rule["width"] * u * S
        base_x = tx + (0 if align == "left" else (content_w - rw) / 2 if align == "center" else content_w - rw)
        if rule.get("where") == "above":
            yy = ty - rule.get("gap", 1.0) * u * S
        else:
            yy = ty + main.h + rule.get("gap", 1.0) * u * S
        td.rectangle((base_x, yy, base_x + rw, yy + th), fill=col)
    if orn:                                               # 제목 위아래의 가는 선 + 가운데 마름모
        col = _rgba(orn["color"], accent)
        th = max(1, int(round(orn.get("thickness", 0.06) * u * S)))
        ow = content_w * orn.get("width", 0.5)
        cx = tx + content_w / 2
        for yy in (pad + th, ch - pad - th * 2):
            g2 = u * S * 0.9
            td.rectangle((cx - ow / 2, yy, cx - g2, yy + th), fill=col)
            td.rectangle((cx + g2, yy, cx + ow / 2, yy + th), fill=col)
            r = u * S * 0.26
            td.polygon([(cx, yy + th / 2 - r), (cx + r, yy + th / 2), (cx, yy + th / 2 + r), (cx - r, yy + th / 2)], fill=col)

    # 기울이기(글과 바탕 함께)
    skew = st.get("skew", 0)
    if skew:
        def sk(im):
            return im.transform(im.size, Image.AFFINE, (1, skew, -skew * ch / 2, 0, 1, 0), resample=Image.BICUBIC)
        text_l = sk(text_l)
        under = sk(under)

    # 빛 번짐
    glow = st.get("glow")
    comp = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    bsh = st.get("box_shadow")
    if bsh and (box or plate):
        lay = _shadow_layer(under.getchannel("A"), bsh, u, S, accent)
        comp.alpha_composite(lay)
    if glow:
        a = text_l.getchannel("A")
        if glow.get("spread"):
            a = a.filter(ImageFilter.MaxFilter(1 + 2 * max(1, int(glow["spread"] * u * S))))
        ga = a.filter(ImageFilter.GaussianBlur(glow["blur"] * u * S))
        ga2 = a.filter(ImageFilter.GaussianBlur(glow["blur"] * u * S * 0.35))
        ga = ImageChops.lighter(ga.point(lambda v: int(min(255, v * 1.5))), ga2).point(lambda v: int(v * glow.get("opacity", 0.8)))
        lay = Image.new("RGBA", (cw, ch), _rgba(glow["color"], accent)[:3] + (0,))
        lay.putalpha(ga)
        comp.alpha_composite(lay)
    comp.alpha_composite(under)
    sh = st.get("shadow", None)
    if sh:
        lay = _shadow_layer(text_l.getchannel("A"), sh, u, S, accent)
        tmp = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        tmp.alpha_composite(lay)
        # 바탕(박스) 위에는 그림자를 그리지 않는다
        if box and _rgba(box["color"], accent)[3] > 200:
            pass
        else:
            comp.alpha_composite(tmp)
    comp.alpha_composite(text_l)
    if st.get("inner"):                                   # 네온: 글자 안쪽을 밝게
        a = text_l.getchannel("A").filter(ImageFilter.MinFilter(1 + 2 * max(1, int(0.07 * u * S)))).filter(ImageFilter.GaussianBlur(0.08 * u * S))
        lay = Image.new("RGBA", (cw, ch), _rgba(st["inner"], accent)[:3] + (0,))
        lay.putalpha(a.point(lambda v: int(v * 0.85)))
        comp.alpha_composite(lay)

    tilt = st.get("tilt", 0) or (box or {}).get("tilt", 0)
    if tilt:
        comp = comp.rotate(tilt, resample=Image.BICUBIC, expand=True)
    bbox = comp.getchannel("A").point(lambda v: 255 if v > 2 else 0).getbbox()
    if bbox:
        m = 2 * S
        bbox = (max(0, bbox[0] - m), max(0, bbox[1] - m), min(comp.width, bbox[2] + m), min(comp.height, bbox[3] + m))
        comp = comp.crop(bbox)
    fw, fh = max(2, comp.width // S), max(2, comp.height // S)
    fw += fw % 2
    fh += fh % 2
    shrunk = False
    lim_w, lim_h = int(W * 0.94), int(H * 0.9)
    if fw > lim_w or fh > lim_h:                          # 화면보다 큰 자막(띄어쓰기 없는 긴 말, 넓은 바탕)은 화면 안에 들어오게 줄인다
        k = min(lim_w / fw, lim_h / fh)
        fw, fh = max(2, int(fw * k)), max(2, int(fh * k))
        fw -= fw % 2
        fh -= fh % 2
        shrunk = True
    final = comp.resize((fw, fh), Image.LANCZOS)

    # 위치: 이름으로 주면 안전 영역 안에 놓는다
    if pos is None:
        pos = {"title": "center", "caption": "bottom", "point": "lower", "name": "lower-left", "label": "upper-left"}[role]
    vertical = H > W
    mx_ = int(W * (0.07 if vertical else 0.06))
    bottom = int(H * (0.2 if vertical else 0.1))          # 세로 영상은 아래에 앱 버튼이 덮인다
    top = int(H * (0.12 if vertical else 0.08))
    if isinstance(pos, str) and "," in pos:
        x, y = (int(float(v)) for v in pos.split(","))
    else:
        x = {"left": mx_, "right": W - fw - mx_}.get(pos.split("-")[-1] if "-" in pos else "", (W - fw) // 2)
        v = pos.split("-")[0]
        # 세로 영상: 기본 자막·말자막은 자막 가운데가 위에서 70% 지점 (쇼츠·릴스·틱톡의 제목·버튼보다 위). 강조는 그보다 위(58%)라 같이 떠도 겹치지 않는다
        base = int(H * 0.70) - fh // 2 if vertical else H - bottom - fh
        y = {"top": top, "upper": int(H * 0.2), "center": (H - fh) // 2, "lower": int(H * (0.58 if vertical else 0.68)) - fh // 2,
             "bottom": base}.get(v, base)
    x = max(0, min(W - fw, x))
    y = max(0, min(H - fh, y))
    res = {"design": d["id"], "role": role, "width": fw, "height": fh, "x": x, "y": y, "frame": [W, H], "fallback_font": bool(state.get("fallback")),
           "lines": text.count("\n") + 1}
    if shrunk:                      # 화면보다 커서 줄였다 — 글이 작아졌으니 줄이거나 나눠 다시 만드는 것이 좋다
        res["shrunk"] = True
    if state.get("swapped"):        # 디자인 글꼴에 없는 한글이 있어 이 자막은 Pretendard 로 그렸다 (오타일 때가 많다: 됬 → 됐)
        res["font_swapped"] = state["swapped"]
    if state.get("dropped"):        # 어느 글꼴에도 없어 뺀 글자 (이모지 등)
        res["dropped"] = state["dropped"]
    if out:
        out = Path(out)
        if not out.is_absolute():
            out = ROOT / out
        out.parent.mkdir(parents=True, exist_ok=True)
        final.save(out, "PNG")
        try:
            rel = str(out.relative_to(ROOT)).replace("\\", "/")
        except ValueError:
            rel = str(out)
        res["file"] = rel
        res["overlay"] = {"file": rel, "width": fw, "x": x, "y": y, "start": 0, "end": 0, "fade_in": 0.2, "fade_out": 0.2,
                          "role": role, "text": text}          # 쓰임새와 글을 같이 남긴다 (싱크·표기 점검 subsync.py 가 읽는다)
    else:
        res["image"] = final
    if _font_note:
        res["font_note"] = "글꼴을 내려받지 못해 기본 글꼴로 그렸습니다: " + "; ".join(_font_note[:3])
    return res


def _venv_python():
    try:
        import platform_util as plat
        p = plat.venv_python(ROOT)
        return str(p) if p and os.path.exists(str(p)) else None
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="CutCake 자막 디자인")
    sp = ap.add_subparsers(dest="cmd")
    sp.add_parser("list")
    r = sp.add_parser("render")
    r.add_argument("--design", required=True)
    r.add_argument("--role", default="caption")
    r.add_argument("--text", required=True)
    r.add_argument("--sub")
    r.add_argument("--frame", default="1920x1080")
    r.add_argument("--pos")
    r.add_argument("--accent")
    r.add_argument("--scale", type=float, default=1.0)
    r.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    if a.cmd == "list":
        print(json.dumps({"designs": list_designs(), "roles": ROLE_KO}, ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "render":
        try:
            import PIL  # noqa: F401
        except ImportError:
            import subprocess
            vp = _venv_python()
            if vp and os.path.abspath(vp) != os.path.abspath(sys.executable) and not os.environ.get("CUTCAKE_REEXEC"):
                # 그림 도구는 CutCake 전용 파이썬(_build/reels_venv)에 들어 있다 → 그쪽으로 다시 실행
                return subprocess.run([vp, os.path.abspath(__file__)] + list(argv if argv is not None else sys.argv[1:]),
                                      env={**os.environ, "CUTCAKE_REEXEC": "1"}).returncode
            try:
                import importlib
                import netget
                netget.pip_install(sys.executable, ["pillow"], ["PIL"], name="subtitle_install")
                importlib.invalidate_caches()
            except Exception:
                subprocess.run([sys.executable, "-m", "pip", "install", "-q", "pillow"], capture_output=True)
            try:
                import PIL  # noqa: F401
            except ImportError:
                print(json.dumps({"error": "Pillow 가 없습니다. `python3 -m pip install pillow` 후 다시 실행하십시오."}, ensure_ascii=False))
                return 2
        w, h = (int(v) for v in a.frame.lower().split("x"))
        res = render(a.design, a.role, a.text, (w, h), a.sub, a.pos, a.accent, a.scale, a.out)
        print(json.dumps(res, ensure_ascii=False))
        return 0
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
