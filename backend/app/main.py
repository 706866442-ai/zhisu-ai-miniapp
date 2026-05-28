from pathlib import Path
from uuid import uuid4
import json
import os
import re
import shutil
import tempfile
import traceback
import time
import sqlite3
from datetime import datetime

import cv2
import httpx
import numpy as np
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ENV_PATH = BASE_DIR / ".env"
LOCAL_CASCADE_PATH = Path(__file__).resolve().parent / "assets" / "haarcascade_frontalface_default.xml"
CV2_CASCADE_PATH = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
CASCADE_CANDIDATES = [LOCAL_CASCADE_PATH, CV2_CASCADE_PATH]

SCENE_LABELS = {
    "daily": "日常通勤",
    "campus": "校园拍照",
    "date": "轻约会",
    "interview": "面试/证件照",
    "party": "朋友聚会",
    "photo": "证件/镜头",
}

STYLE_LABELS = {
    "natural": "清透自然",
    "sweet": "元气甜美",
    "gentle": "温柔氛围",
    "advanced": "高级淡妆",
    "clean": "干净通勤",
    "photo": "上镜显气色",
}


USER_PROFILE_LABELS = {
    "general": "日常生活",
    "campus": "校园成长",
    "workplace": "职场通勤",
    "social": "社交约会",
    "formal": "正式展示",
}

USER_PROFILE_PROMPTS = {
    "general": "用户更关注日常生活中的自然表达、舒适度和可执行性。建议要简洁、稳妥、容易落地。",
    "campus": "用户处于校园成长场景，更关注上课、社团、拍照、答辩等场景。建议要清爽、自然、有亲和力，避免过度成熟化。",
    "workplace": "用户更关注职场通勤、实习、面试和正式沟通场景。建议要得体、利落、整洁，突出精神感和可信赖感。",
    "social": "用户更关注社交约会、朋友聚会和轻社交场景。建议要温和、有氛围、不过度用力，强调舒适和真实表达。",
    "formal": "用户更关注汇报、答辩、证件照、正式展示等场景。建议要清晰、稳重、上镜、符合正式度。",
}


def get_profile_name(profile: str) -> str:
    return USER_PROFILE_LABELS.get(str(profile or "general"), USER_PROFILE_LABELS["general"])


def get_profile_prompt(profile: str) -> str:
    return USER_PROFILE_PROMPTS.get(str(profile or "general"), USER_PROFILE_PROMPTS["general"])


OUTFIT_SCENE_LABELS = {
    "campus": "校园日常",
    "commute": "通勤上课",
    "date": "轻约会",
    "interview": "面试/证件照",
    "party": "朋友聚会",
    "travel": "周末出行",
}

OUTFIT_SEASON_LABELS = {
    "spring": "春秋微凉",
    "summer": "夏季清爽",
    "autumn": "秋季层次",
    "winter": "冬季保暖",
}

OUTFIT_STYLE_LABELS = {
    "clean": "干净简约",
    "sweet": "元气甜美",
    "soft": "温柔氛围",
    "casual": "休闲松弛",
    "pro": "利落通勤",
    "minimal": "高级极简",
}

OUTFIT_COLOR_LABELS = {
    "neutral": "黑白灰/中性色",
    "warm": "奶茶/米杏暖色",
    "cool": "蓝灰/冷调清爽",
    "bright": "明亮低饱和",
    "free": "无特别偏好",
}

OUTFIT_PRIORITY_LABELS = {
    "comfort": "舒适好走",
    "photogenic": "上镜出片",
    "formal": "得体稳重",
    "budget": "基础款易购买",
    "quick": "快速出门",
}


def load_env_file():
    """Load backend/.env without introducing an extra dependency."""
    if not ENV_PATH.exists():
        return
    for raw_line in ENV_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_env_file()


def get_llm_config():
    provider = os.getenv("LLM_PROVIDER", "none").strip().lower()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    base_url = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
    model = os.getenv("LLM_MODEL", "").strip()
    timeout_raw = os.getenv("LLM_TIMEOUT", "60").strip()
    try:
        timeout = max(5, min(120, int(timeout_raw)))
    except Exception:
        timeout = 8

    # OpenAI-compatible endpoints: /chat/completions.
    if provider in {"qwen", "dashscope"} and not base_url:
        base_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    if provider in {"openai"} and not base_url:
        base_url = "https://api.openai.com/v1"

    enabled = bool(provider and provider != "none" and api_key and base_url and model)
    return {
        "provider": provider,
        "apiKey": api_key,
        "baseUrl": base_url,
        "model": model,
        "timeout": timeout,
        "enabled": enabled,
        "envExists": ENV_PATH.exists(),
        "hasApiKey": bool(api_key),
    }


def load_face_detector():
    """Load Haar cascade safely on Windows.

    Notes:
    - OpenCV may fail to open XML files under Chinese paths and print a scary
      "Can't open file" message even when the file exists.
    - Prefer cv2.data's built-in path first; it is usually ASCII-only.
    - If we use the bundled local XML, copy it to the system temp directory first.
    """
    attempts = []

    # 1) Prefer OpenCV's built-in cascade path. This avoids Chinese-path issues.
    cv2_candidate = Path(CV2_CASCADE_PATH)
    attempts.append({"path": str(cv2_candidate), "exists": cv2_candidate.exists(), "method": "cv2.data-direct"})
    if cv2_candidate.exists():
        detector = cv2.CascadeClassifier(str(cv2_candidate))
        if not detector.empty():
            return detector, str(cv2_candidate), attempts

    # 2) Use bundled local cascade by copying it to a temp ASCII-ish path first.
    local_candidate = Path(LOCAL_CASCADE_PATH)
    attempts.append({"path": str(local_candidate), "exists": local_candidate.exists(), "method": "local-temp-copy-source"})
    if local_candidate.exists():
        temp_path = Path(tempfile.gettempdir()) / "zhisu_haarcascade_frontalface_default.xml"
        try:
            shutil.copyfile(local_candidate, temp_path)
            attempts.append({"path": str(temp_path), "exists": temp_path.exists(), "method": "local-temp-copy"})
            detector = cv2.CascadeClassifier(str(temp_path))
            if not detector.empty():
                return detector, str(temp_path), attempts
        except Exception as exc:
            attempts.append({"path": str(temp_path), "exists": False, "method": "local-temp-copy", "error": str(exc)})

    return None, "", attempts

app = FastAPI(title="Zhisu Four Modules Backend", version="2026.05-four-modules-v11")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "mode": "server-error",
            "message": "后端内部错误，但已被安全捕获。请查看 error 字段定位原因。",
            "errorType": exc.__class__.__name__,
            "error": str(exc),
            "tracebackTail": traceback.format_exc().splitlines()[-8:],
        },
    )


def estimate_face_shape(width: int, height: int) -> str:
    if height <= 0 or width <= 0:
        return "未识别"
    ratio = height / width
    if ratio >= 1.35:
        return "偏长脸"
    if ratio <= 1.05:
        return "偏圆脸"
    return "椭圆脸"


def estimate_quality(image_width: int, image_height: int, face_width: int, face_height: int) -> str:
    if image_width <= 0 or image_height <= 0:
        return "图片尺寸异常"
    face_area_ratio = (face_width * face_height) / (image_width * image_height)
    if face_area_ratio < 0.04:
        return "人脸区域偏小，建议靠近一些重新拍摄"
    if face_area_ratio > 0.65:
        return "人脸区域过大，建议稍微拉远一些"
    return "人脸清晰度与占比适合基础分析"


def filter_valid_faces(raw_faces, image_width: int, image_height: int):
    min_side = min(image_width, image_height)
    min_face_side = max(80, int(min_side * 0.08))
    min_area_ratio = 0.018
    max_area_ratio = 0.72
    valid = []
    rejected = []

    for (x, y, w, h) in raw_faces:
        area_ratio = (int(w) * int(h)) / max(1, image_width * image_height)
        aspect_ratio = int(w) / max(1, int(h))
        reasons = []

        if int(w) < min_face_side or int(h) < min_face_side:
            reasons.append("候选框过小")
        if area_ratio < min_area_ratio:
            reasons.append("人脸面积占比过低")
        if area_ratio > max_area_ratio:
            reasons.append("候选框占比异常过大")
        if not (0.72 <= aspect_ratio <= 1.35):
            reasons.append("宽高比例不像正脸")

        item = {
            "x": int(x),
            "y": int(y),
            "width": int(w),
            "height": int(h),
            "areaRatio": round(float(area_ratio), 4),
            "aspectRatio": round(float(aspect_ratio), 3),
        }

        if reasons:
            item["reasons"] = reasons
            rejected.append(item)
        else:
            valid.append(item)

    valid.sort(key=lambda item: item["width"] * item["height"], reverse=True)
    return valid, rejected, {
        "minFaceSide": int(min_face_side),
        "minAreaRatio": min_area_ratio,
        "maxAreaRatio": max_area_ratio,
        "aspectRatioRange": "0.72-1.35",
    }


def build_local_makeup_result(face_shape: str, quality: str, face_count: int, scene: str, style: str = "natural") -> dict:
    scene_name = SCENE_LABELS.get(scene, "日常通勤")
    style_name = STYLE_LABELS.get(style, "清透自然")

    if face_count == 0:
        return {
            "source": "local-rule",
            "llmUsed": False,
            "summary": "暂未检测到可用于妆造分析的清晰正脸。",
            "keywords": ["重新上传", "清晰正脸", "自然光"],
            "makeupStyle": "重新上传后生成",
            "faceShape": "未检测到人脸",
            "skinTone": "暂未分析",
            "quality": "未检测到清晰正脸，请换一张光线更好、面部无遮挡的照片。",
            "baseMakeup": "请先上传清晰正脸照片，再生成底妆建议。",
            "eyeMakeup": "请先上传清晰正脸照片，再生成眼妆建议。",
            "blush": "请先上传清晰正脸照片，再生成腮红建议。",
            "lip": "请先上传清晰正脸照片，再生成唇妆建议。",
            "hairAdvice": "请先上传清晰正脸照片，再生成发型建议。",
            "sceneAdvice": f"当前场景为{scene_name}，建议重新上传清晰人像后再获取场景化建议。",
            "features": {
                "eye": "暂未识别，请重新上传更清晰的照片。",
                "nose": "暂未识别，请重新上传更清晰的照片。",
                "lip": "暂未识别，请重新上传更清晰的照片。",
            },
            "advice": [
                "建议使用正脸、自然光、无遮挡照片。",
                "避免侧脸、强逆光、过度美颜或多人合照。",
                "后续可接入多模态大模型，提升图片语义判断能力。",
            ],
            "steps": [
                "重新选择一张单人正脸照片。",
                "尽量使用自然光，避免强逆光。",
                "保持面部无遮挡，减少过度滤镜。",
            ],
            "makeupGoal": "先获得清晰人像后再生成妆容目标",
            "suitabilityReason": "当前图片无法确认有效人脸，因此暂不生成具体妆造执行方案。",
            "toolKit": ["清晰正脸照片", "自然光", "无遮挡面部"],
            "routineSteps": [
                {"title": "重新拍摄", "action": "选择单人正脸照片，保持面部无遮挡。", "reason": "清晰人像能让后续建议更稳定。"},
                {"title": "控制光线", "action": "尽量使用自然光，避免强逆光和强滤镜。", "reason": "光线稳定有助于判断面部区域。"}
            ],
            "avoidList": ["多人合照", "强滤镜照片", "侧脸或遮挡照片"],
            "touchUpAdvice": "重新上传合适照片后，系统会生成完整妆造步骤。",
            "tips": ["重新选择照片", "保持面部无遮挡", "优先使用自然光"],
        }

    if face_shape == "偏圆脸":
        summary = "面部轮廓偏柔和，适合通过线条感和清透色彩增强整体精神感。"
        first = "可通过眉形、眼尾层次和轻量侧影增强面部纵向感。"
    elif face_shape == "偏长脸":
        summary = "面部纵向比例较明显，适合用横向氛围感与柔和色彩平衡整体观感。"
        first = "腮红位置和发型层次可以适当增强横向氛围，整体保持自然柔和。"
    else:
        summary = "整体脸型比例较均衡，适合自然清透、轻轮廓感的日常妆造方向。"
        first = "可以保持轻薄底妆和自然修饰，突出干净、亲和的整体状态。"

    advice = [
        first,
        "底妆建议选择清透自然的妆效，避免过厚导致面部质感变重。",
        "眼妆可以加强眼尾层次，让整体更有精神。",
        "腮红建议选择低饱和粉橘色或豆沙色，提升气色但不夸张。",
        f"{scene_name}场景下，建议整体妆面围绕‘{style_name}’展开，保持协调、自然、易执行。",
    ]
    keywords = [style_name, scene_name, "清透", "自然"]
    steps = [
        "妆前做好基础保湿，让底妆更服帖。",
        "使用轻薄底妆均匀肤色，保留自然质感。",
        "眉眼部分保持干净，适当加强眼尾层次。",
        "选择低饱和腮红和自然唇色，提升气色。",
        f"最后根据{scene_name}场景调整妆面重点，保持{style_name}的整体氛围。",
    ]

    return {
        "source": "local-rule",
        "llmUsed": False,
        "summary": summary,
        "keywords": keywords,
        "makeupStyle": style_name + "妆",
        "faceShape": face_shape,
        "skinTone": "自然中性调（本地规则暂估）",
        "quality": quality,
        "baseMakeup": "选择轻薄底妆，重点保持肤色均匀和自然光泽感。",
        "eyeMakeup": "眼妆以干净为主，可适当加强眼尾层次，避免过重。",
        "blush": "选择低饱和粉橘色、豆沙色或裸粉色，轻扫面中提升气色。",
        "lip": "唇妆适合自然豆沙色、奶茶色或低饱和粉橘色。",
        "hairAdvice": "发型建议保持清爽、有层次，可根据场景选择披发或低扎发。",
        "sceneAdvice": f"{scene_name}场景下，建议突出{style_name}的整体氛围，同时保持妆面干净协调。",
        "features": {
            "eye": "本地检测已确认人脸位置，眼部细节建议由大模型进一步补充。",
            "nose": "鼻部立体感可通过少量高光和阴影增强。",
            "lip": "唇妆适合低饱和豆沙色、粉橘色或自然裸色。",
        },
        "advice": advice,
        "steps": steps,
        "makeupGoal": f"打造适合{scene_name}的{style_name}妆效，重点是干净、协调、易完成。",
        "suitabilityReason": f"当前脸型参考为{face_shape}，整体适合用轻薄底妆、自然眉眼和低饱和色彩来完成{style_name}氛围。",
        "toolKit": ["轻薄粉底/气垫", "眉笔或眉粉", "大地色眼影", "低饱和腮红", "豆沙/奶茶色唇膏", "定妆粉或定妆喷雾"],
        "routineSteps": [
            {"title": "妆前准备", "action": "先做保湿，容易出油的位置少量控油，等护肤吸收后再上底妆。", "reason": "妆前状态稳定，后续底妆更服帖。"},
            {"title": "底妆铺开", "action": "用少量多次方式从面中向外拍开，只在需要处叠加遮瑕。", "reason": "保留皮肤质感，避免底妆显厚。"},
            {"title": "眉眼提神", "action": "顺着原生眉形填补空缺，眼尾用浅棕色轻轻加深。", "reason": "提升精神感，但不会破坏自然氛围。"},
            {"title": "气色调整", "action": "腮红轻扫面中或苹果肌，颜色选择低饱和粉橘/豆沙。", "reason": "让气色更柔和，适合多数日常场景。"},
            {"title": "唇妆收尾", "action": "选择自然豆沙、奶茶或粉橘色，薄涂后模糊唇线。", "reason": "和整体清透妆效更协调。"},
            {"title": "定妆检查", "action": "T区少量定妆，最后在自然光下检查边界和颜色是否均匀。", "reason": "减少浮粉和色块，让妆面更完整。"}
        ],
        "avoidList": ["底妆一次上太厚", "眼线过粗或颜色过黑", "腮红面积过大", "高饱和唇色抢走整体重点"],
        "touchUpAdvice": f"{scene_name}场景中优先补控油和唇色，保持{style_name}的干净氛围。",
        "tips": ["妆面保持轻薄", "色彩低饱和", "根据场景调整重点"],
    }


def extract_json_object(text: str) -> dict:
    if not text:
        raise ValueError("模型返回为空")
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("模型返回中未找到 JSON 对象")
    return json.loads(cleaned[start:end + 1])


def normalize_llm_result(raw: dict, local_result: dict) -> dict:
    def str_value(key, fallback=""):
        value = raw.get(key, fallback)
        if value is None:
            return fallback
        return str(value).strip() or fallback

    def list_value(key, fallback):
        value = raw.get(key, fallback)
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()][:8]
        if isinstance(value, str) and value.strip():
            return [value.strip()]
        return fallback

    def routine_value(key, fallback):
        value = raw.get(key, fallback)
        if not isinstance(value, list):
            return fallback
        result = []
        for item in value[:8]:
            if isinstance(item, dict):
                result.append({
                    "title": str(item.get("title", "步骤")).strip()[:30] or "步骤",
                    "action": str(item.get("action", "")).strip()[:90],
                    "reason": str(item.get("reason", "")).strip()[:80],
                })
            elif isinstance(item, str) and item.strip():
                result.append({"title": "步骤", "action": item.strip()[:90], "reason": ""})
        return result or fallback

    return {
        **local_result,
        "source": "llm-text",
        "llmUsed": True,
        "summary": str_value("summary", local_result.get("summary", "已生成妆造建议。")),
        "keywords": list_value("keywords", local_result.get("keywords", [])),
        "makeupStyle": str_value("makeupStyle", local_result.get("makeupStyle", "自然清透妆")),
        "faceShape": str_value("faceShape", local_result.get("faceShape", "未知")),
        "skinTone": str_value("skinTone", local_result.get("skinTone", "自然中性调")),
        "quality": str_value("quality", local_result.get("quality", "图片适合基础分析")),
        "baseMakeup": str_value("baseMakeup", local_result.get("baseMakeup", "建议保持轻薄自然。")),
        "eyeMakeup": str_value("eyeMakeup", local_result.get("eyeMakeup", "眼妆保持干净自然。")),
        "blush": str_value("blush", local_result.get("blush", "腮红选择低饱和色。")),
        "lip": str_value("lip", local_result.get("lip", "唇妆选择自然日常色。")),
        "hairAdvice": str_value("hairAdvice", local_result.get("hairAdvice", "发型保持清爽自然。")),
        "sceneAdvice": str_value("sceneAdvice", local_result.get("sceneAdvice", "结合场景保持自然协调。")),
        "makeupGoal": str_value("makeupGoal", local_result.get("makeupGoal", "完成一个自然、协调、适合当前场景的妆容。")),
        "suitabilityReason": str_value("suitabilityReason", local_result.get("suitabilityReason", "该方案结合场景和风格偏好生成，建议按个人喜好微调。")),
        "toolKit": list_value("toolKit", local_result.get("toolKit", [])),
        "routineSteps": routine_value("routineSteps", local_result.get("routineSteps", [])),
        "avoidList": list_value("avoidList", local_result.get("avoidList", [])),
        "touchUpAdvice": str_value("touchUpAdvice", local_result.get("touchUpAdvice", "外出时优先补控油和唇色。")),
        "advice": list_value("advice", local_result.get("advice", [])),
        "steps": list_value("steps", local_result.get("steps", local_result.get("advice", []))),
        "tips": list_value("tips", local_result.get("tips", [])),
    }


def build_llm_messages(local_result: dict, detection: dict, scene: str, style: str = "natural") -> list[dict]:
    scene_name = SCENE_LABELS.get(scene, "日常通勤")
    style_name = STYLE_LABELS.get(style, "清透自然")
    data = {
        "scene": scene_name,
        "stylePreference": style_name,
        "faceShape": local_result.get("faceShape"),
        "skinTone": local_result.get("skinTone"),
        "quality": local_result.get("quality"),
        "validFaceCount": detection.get("faceCount"),
        "rawFaceCount": detection.get("rawFaceCount"),
        "mainFace": detection.get("mainFace"),
        "note": "当前输入来自 OpenCV 本地检测结果，模型不能直接看到图片，请基于这些结构化信息给出温和、实用、非评判性的妆造建议。",
    }
    schema = {
        "summary": "一句话总结，24-42字，温和自然，不评价颜值高低，适合展示在结果页顶部",
        "keywords": ["3-4个妆造关键词，每个不超过6个字，如清透、自然、元气、通勤"],
        "makeupStyle": "结合风格偏好给出的推荐妆造风格，8-14字",
        "faceShape": "沿用或温和改写脸型描述，不使用缺陷化表达",
        "skinTone": "温和描述肤色/色调，不做绝对判断",
        "quality": "图片/分析质量说明，提醒建议要友好",
        "baseMakeup": "底妆建议，具体可执行，20-45字",
        "eyeMakeup": "眼妆建议，具体可执行，20-45字",
        "blush": "腮红建议，具体可执行，20-45字",
        "lip": "唇妆建议，具体可执行，20-45字",
        "hairAdvice": "发型/整体氛围建议，20-45字",
        "sceneAdvice": "结合场景与风格偏好的建议，35-70字，说明该场景下妆容重点",
        "makeupGoal": "本次妆容目标，28-50字，说明最终希望呈现的效果",
        "suitabilityReason": "为什么这样推荐，40-75字，要结合场景、风格、脸型参考，不评价颜值",
        "toolKit": ["完成该妆容建议准备的工具/产品，5-7项，每项不超过12字"],
        "routineSteps": [
            {"title": "步骤名称，如妆前准备", "action": "具体怎么做，35-70字", "reason": "为什么这样做，20-50字"}
        ],
        "avoidList": ["容易影响预期效果的避坑点，3-5条，每条不超过26字"],
        "touchUpAdvice": "补妆和维持妆效建议，30-55字",
        "advice": ["3-5条可执行建议，每条20-40字"],
        "steps": ["4-6步简洁执行流程，每步不超过28字"],
        "tips": ["2-4条注意事项，每条不超过32字"],
    }
    system = (
        "你是一个微信小程序中的 AI 妆造建议助手。"
        "你的任务是根据后端给出的面部基础检测结果、使用场景和风格偏好，生成温和、实用、可执行的妆造建议。"
        "安全与表达要求：不要评价用户颜值高低，不要打分，不要使用‘缺陷’‘问题’‘不好看’等焦虑化词汇；"
        "不要给医疗、整形、皮肤诊断建议；不要声称自己直接看到了图片；"
        "不要强化单一审美标准，要强调建议仅供参考、可按个人喜好调整。"
        "内容要求：建议必须能引导用户一步步完成预期妆容，要包含妆前、底妆、眉眼、腮红、唇妆、定妆/补妆等关键环节；"
        "不要只说‘清透自然’‘低饱和’这类泛泛描述，必须说明怎么做、用什么色系、注意什么边界；"
        "要根据使用场景和风格偏好做差异化，不同场景不要输出同一套模板；同一字段不要重复同一句话；"
        "每个建议尽量短句表达，适合移动端卡片展示。"
        "格式要求：必须只返回一个合法 JSON 对象，不要输出 markdown，不要输出解释。"
    )
    user = (
        "请根据以下数据生成妆造建议。\n"
        f"输入数据：{json.dumps(data, ensure_ascii=False)}\n"
        f"请严格按这个 JSON schema 返回：{json.dumps(schema, ensure_ascii=False)}"
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


async def call_llm(local_result: dict, detection: dict, scene: str, style: str = "natural") -> tuple[dict | None, dict]:
    config = get_llm_config()
    safe_config = {
        "provider": config["provider"],
        "model": config["model"],
        "baseUrl": config["baseUrl"],
        "enabled": config["enabled"],
        "hasApiKey": config["hasApiKey"],
        "envExists": config["envExists"],
    }
    if not config["enabled"]:
        return None, {
            "used": False,
            "status": "not-configured",
            "message": "未配置大模型 API，已使用本地规则结果。",
            "config": safe_config,
        }

    url = config["baseUrl"] + "/chat/completions"
    payload = {
        "model": config["model"],
        "messages": build_llm_messages(local_result, detection, scene, style),
        "temperature": 0.4,
        "max_tokens": 1200,
    }
    headers = {
        "Authorization": "Bearer " + config["apiKey"],
        "Content-Type": "application/json",
    }

    try:
        timeout = httpx.Timeout(config["timeout"], connect=5.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, headers=headers, json=payload)
        if response.status_code >= 400:
            return None, {
                "used": True,
                "status": "http-error",
                "message": f"大模型 API HTTP 错误：{response.status_code}",
                "error": response.text[:1000],
                "config": safe_config,
            }
        data = response.json()
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        parsed = extract_json_object(content)
        normalized = normalize_llm_result(parsed, local_result)
        return normalized, {
            "used": True,
            "status": "success",
            "message": "大模型已成功生成妆造建议。",
            "config": safe_config,
        }
    except Exception as exc:
        return None, {
            "used": True,
            "status": "exception",
            "message": "大模型调用失败，已自动回退本地规则结果。",
            "errorType": exc.__class__.__name__,
            "error": str(exc),
            "config": safe_config,
        }



def build_local_outfit_result(scene: str, season: str, style: str, color: str, priority: str) -> dict:
    scene_name = OUTFIT_SCENE_LABELS.get(scene, "校园日常")
    season_name = OUTFIT_SEASON_LABELS.get(season, "春秋微凉")
    style_name = OUTFIT_STYLE_LABELS.get(style, "干净简约")
    color_name = OUTFIT_COLOR_LABELS.get(color, "无特别偏好")
    priority_name = OUTFIT_PRIORITY_LABELS.get(priority, "舒适好走")

    palette_map = {
        "neutral": ["米白", "浅灰", "黑色", "藏蓝"],
        "warm": ["奶油白", "燕麦色", "浅咖", "豆沙粉"],
        "cool": ["雾霾蓝", "浅灰", "冷白", "牛仔蓝"],
        "bright": ["浅蓝", "鹅黄", "奶白", "低饱和粉"],
        "free": ["米白", "浅灰", "奶茶", "浅蓝"],
    }
    palette = palette_map.get(color, palette_map["free"])

    top = "基础款衬衫、针织开衫或干净的纯色上衣，优先选择版型自然、领口清爽的单品。"
    bottom = "直筒裤、基础牛仔裤或简洁半身裙，保持线条利落，方便行动。"
    outerwear = "春秋可加轻薄开衫、短外套或简洁西装外套，避免层次过多显得杂乱。"
    shoes = "小白鞋、乐福鞋或低跟鞋都适合，优先保证舒适度和整体协调。"
    bag = "帆布包、腋下包或通勤托特包均可，颜色尽量与鞋或上衣呼应。"
    accessories = "选择小体量耳饰、手表或发夹点缀即可，不需要堆叠过多配饰。"
    formula = "基础上装 + 利落下装 + 一处轻量亮点"
    reason = f"{scene_name}更需要兼顾场合感与行动舒适度，{style_name}能让整体看起来干净、自然且不费力。"

    if scene == "interview":
        top = "浅色衬衫、细针织或简洁西装内搭，领口和肩线保持平整。"
        bottom = "直筒西裤、及膝/过膝半身裙或深色基础裤，避免过短或过夸张。"
        outerwear = "可搭配简洁西装外套、风衣或针织外套，颜色控制在稳重范围内。"
        shoes = "乐福鞋、低跟鞋或简洁皮鞋，鞋面保持干净。"
        bag = "选择通勤托特包或结构感小包，避免过多装饰。"
        accessories = "配饰保持小巧，优先选择手表、细项链或小耳钉。"
        formula = "浅色内搭 + 利落外套 + 稳重下装"
        reason = "面试/证件照场景更看重整洁度、精神感和可信赖感，颜色和版型应尽量稳定。"
    elif scene == "date":
        top = "柔软针织、浅色衬衫或带少量细节的上衣，避免过强攻击感。"
        bottom = "半身裙、直筒裤或浅色牛仔裤，重点是舒适自然、有呼吸感。"
        outerwear = "可选择轻薄开衫、短外套或柔和色风衣，增强氛围但不压迫。"
        formula = "柔和上装 + 简洁下装 + 小面积氛围色"
        reason = "轻约会更适合亲和、轻松、有氛围的搭配，重点不是夸张，而是舒服自然。"
    elif scene == "party":
        top = "可选择有一点材质或剪裁亮点的上衣，例如微光泽、短开衫或设计感领口。"
        bottom = "用基础裤装或半身裙压住整体，避免上下都很复杂。"
        accessories = "可以增加耳饰、发饰或小包作为亮点，但全身亮点控制在一到两处。"
        formula = "基础色打底 + 一处亮点单品 + 简洁配饰"
        reason = "朋友聚会可以有一点记忆点，但仍要保持整体统一，避免用力过猛。"
    elif scene == "travel":
        top = "T恤、衬衫、卫衣或针织上衣都可以，优先选择透气、耐走、好打理的单品。"
        bottom = "直筒裤、工装裤、牛仔裤或舒适半身裙，确保坐立和行走都方便。"
        shoes = "运动鞋、小白鞋或软底乐福鞋更适合长时间走路。"
        formula = "舒适内搭 + 耐走鞋 + 轻便外套"
        reason = "周末出行要兼顾拍照和舒适，建议把亮点放在颜色或小配饰上。"

    if season == "summer":
        outerwear = "夏季可不加外套，必要时用防晒衬衫或薄开衫补充层次。"
        formula = formula.replace("外套", "轻薄外搭")
    elif season == "winter":
        outerwear = "选择大衣、羽绒服或厚针织外套，内搭保持简洁，避免臃肿感来自层次混乱。"
        shoes = "短靴、运动鞋或保暖乐福鞋均可，注意鞋型与外套重量协调。"
    elif season == "autumn":
        outerwear = "秋季适合叠穿衬衫、马甲、薄西装或风衣，用材质层次提升完整度。"

    if style == "sweet":
        accessories = "可以用发夹、小耳饰、浅色包袋做轻甜点缀，但颜色不要过多。"
    elif style == "pro":
        top = top.replace("针织", "细针织")
        accessories = "配饰以手表、小耳钉、细项链为主，突出利落感。"
    elif style == "minimal":
        accessories = "配饰越少越好，重点放在面料质感、版型和颜色统一。"

    looks = [
        {
            "name": "方案 A · 稳妥日常",
            "items": [top, bottom, shoes],
            "why": "适合大多数当天安排，出错率低，整体干净协调。",
        },
        {
            "name": "方案 B · 更有氛围",
            "items": [outerwear, "在配色中加入一处低饱和亮点", accessories],
            "why": "适合需要拍照或社交的场合，比基础搭配更有记忆点。",
        },
    ]

    return {
        "source": "local-rule",
        "llmUsed": False,
        "title": f"{scene_name} · {style_name}穿搭方案",
        "summary": f"这套方案围绕{season_name}、{scene_name}和{style_name}展开，优先满足{priority_name}，整体保持得体、舒适和易执行。",
        "keywords": [scene_name, style_name, priority_name, "协调"],
        "sceneName": scene_name,
        "seasonName": season_name,
        "styleName": style_name,
        "colorPreference": color_name,
        "priorityName": priority_name,
        "outfitGoal": f"打造适合{scene_name}的{style_name}形象，让整体看起来干净、协调、符合场合。",
        "suitabilityReason": reason,
        "outfitFormula": formula,
        "colorPalette": palette,
        "pieces": {
            "top": top,
            "bottom": bottom,
            "outerwear": outerwear,
            "shoes": shoes,
            "bag": bag,
            "accessories": accessories,
        },
        "fullLooks": looks,
        "shoppingChecklist": ["基础上衣", "利落下装", "舒适鞋", "简洁包袋", "小体量配饰"],
        "avoidList": ["全身颜色超过三四种", "上下装同时过于复杂", "只追求风格而忽略场合", "鞋包颜色与整体完全割裂"],
        "styleTips": ["先确定主色，再加一处小亮点", "版型干净比单品昂贵更重要", "场景越正式，颜色越要克制"],
        "adaptationTips": f"如果当天安排较多，优先保证{priority_name}；如果需要拍照，可以把亮点放在上半身颜色、发型或小配饰上。",
        "careNote": "穿搭建议只提供场景参考，不评价身材或外貌；你可以按舒适度、个人喜好和实际衣橱灵活调整。",
    }


def normalize_outfit_result(raw: dict, local_result: dict) -> dict:
    def sv(key, fallback=""):
        value = raw.get(key, fallback)
        if value is None:
            return fallback
        return str(value).strip() or fallback

    def lv(key, fallback, limit=8):
        value = raw.get(key, fallback)
        if isinstance(value, list):
            out = []
            for item in value:
                if isinstance(item, dict):
                    out.append(str(item.get("name") or item.get("title") or item)[:60])
                elif str(item).strip():
                    out.append(str(item).strip())
            return out[:limit] or fallback
        if isinstance(value, str) and value.strip():
            return [value.strip()]
        return fallback

    def pieces_value():
        value = raw.get("pieces", local_result.get("pieces", {}))
        if not isinstance(value, dict):
            return local_result.get("pieces", {})
        base = local_result.get("pieces", {})
        return {
            "top": sv_from(value, "top", base.get("top", "")),
            "bottom": sv_from(value, "bottom", base.get("bottom", "")),
            "outerwear": sv_from(value, "outerwear", base.get("outerwear", "")),
            "shoes": sv_from(value, "shoes", base.get("shoes", "")),
            "bag": sv_from(value, "bag", base.get("bag", "")),
            "accessories": sv_from(value, "accessories", base.get("accessories", "")),
        }

    def sv_from(obj, key, fallback=""):
        value = obj.get(key, fallback)
        if value is None:
            return fallback
        return str(value).strip()[:120] or fallback

    def looks_value():
        value = raw.get("fullLooks", local_result.get("fullLooks", []))
        if not isinstance(value, list):
            return local_result.get("fullLooks", [])
        result = []
        for item in value[:3]:
            if isinstance(item, dict):
                items = item.get("items", [])
                if isinstance(items, str):
                    items = [items]
                if not isinstance(items, list):
                    items = []
                result.append({
                    "name": str(item.get("name", "搭配方案")).strip()[:30] or "搭配方案",
                    "items": [str(x).strip()[:90] for x in items if str(x).strip()][:5],
                    "why": str(item.get("why", "")).strip()[:120],
                })
            elif isinstance(item, str) and item.strip():
                result.append({"name": "搭配方案", "items": [item.strip()[:90]], "why": ""})
        return result or local_result.get("fullLooks", [])

    return {
        **local_result,
        "source": "llm-text",
        "llmUsed": True,
        "title": sv("title", local_result.get("title", "穿搭方案")),
        "summary": sv("summary", local_result.get("summary", "已生成穿搭建议。")),
        "keywords": lv("keywords", local_result.get("keywords", []), 5),
        "sceneName": sv("sceneName", local_result.get("sceneName", "校园日常")),
        "seasonName": sv("seasonName", local_result.get("seasonName", "春秋微凉")),
        "styleName": sv("styleName", local_result.get("styleName", "干净简约")),
        "colorPreference": sv("colorPreference", local_result.get("colorPreference", "无特别偏好")),
        "priorityName": sv("priorityName", local_result.get("priorityName", "舒适好走")),
        "outfitGoal": sv("outfitGoal", local_result.get("outfitGoal", "完成一套适合当前场景的搭配。")),
        "suitabilityReason": sv("suitabilityReason", local_result.get("suitabilityReason", "该方案结合场景与风格偏好生成。")),
        "outfitFormula": sv("outfitFormula", local_result.get("outfitFormula", "基础单品 + 协调配色 + 一处亮点")),
        "colorPalette": lv("colorPalette", local_result.get("colorPalette", []), 6),
        "pieces": pieces_value(),
        "fullLooks": looks_value(),
        "shoppingChecklist": lv("shoppingChecklist", local_result.get("shoppingChecklist", []), 8),
        "avoidList": lv("avoidList", local_result.get("avoidList", []), 6),
        "styleTips": lv("styleTips", local_result.get("styleTips", []), 6),
        "adaptationTips": sv("adaptationTips", local_result.get("adaptationTips", "根据当天安排微调舒适度和正式度。")),
        "careNote": sv("careNote", local_result.get("careNote", "穿搭建议只做参考，可按个人喜好调整。")),
    }


def build_outfit_messages(local_result: dict, scene: str, season: str, style: str, color: str, priority: str) -> list[dict]:
    scene_name = OUTFIT_SCENE_LABELS.get(scene, "校园日常")
    season_name = OUTFIT_SEASON_LABELS.get(season, "春秋微凉")
    style_name = OUTFIT_STYLE_LABELS.get(style, "干净简约")
    color_name = OUTFIT_COLOR_LABELS.get(color, "无特别偏好")
    priority_name = OUTFIT_PRIORITY_LABELS.get(priority, "舒适好走")
    data = {
        "scene": scene_name,
        "season": season_name,
        "stylePreference": style_name,
        "colorPreference": color_name,
        "priority": priority_name,
        "note": "用户没有上传全身照，不能判断身材体型。请只基于场景、季节、风格和舒适度给出温和、实用的穿搭建议。",
    }
    schema = {
        "title": "8-18字，穿搭方案标题",
        "summary": "一句话总结，35-60字，说明整体方向",
        "keywords": ["3-5个关键词，每个不超过6字"],
        "sceneName": scene_name,
        "seasonName": season_name,
        "styleName": style_name,
        "colorPreference": color_name,
        "priorityName": priority_name,
        "outfitGoal": "本套搭配希望呈现的效果，30-55字",
        "suitabilityReason": "为什么这样搭配，45-80字，必须结合场景和风格，不评价身材",
        "outfitFormula": "搭配公式，如浅色上装 + 利落下装 + 低饱和点缀",
        "colorPalette": ["4-6个推荐色名"],
        "pieces": {
            "top": "上装建议，具体到品类/颜色/材质，30-70字",
            "bottom": "下装建议，具体到品类/版型/颜色，30-70字",
            "outerwear": "外套/叠穿建议，30-70字",
            "shoes": "鞋子建议，20-60字",
            "bag": "包袋建议，20-60字",
            "accessories": "配饰建议，20-60字"
        },
        "fullLooks": [
            {"name": "方案名称", "items": ["3-5个具体单品组合"], "why": "该方案适合什么情况，30-70字"}
        ],
        "shoppingChecklist": ["5-8个可准备的基础单品"],
        "avoidList": ["3-5条容易踩坑的地方，不评价身材"],
        "styleTips": ["3-5条执行技巧"],
        "adaptationTips": "如果天气/场合变化，如何微调，35-70字",
        "careNote": "健康审美提示，强调穿搭是表达自我，不做身材评价，25-55字"
    }
    system = (
        "你是一个微信小程序中的 AI 穿搭建议助手。"
        "你只能基于用户选择的场景、季节、风格、颜色偏好和实用重点生成穿搭建议；用户没有上传全身照，不能推断身高、体重、身材比例。"
        "表达要求：不要评价身材好坏，不要使用显瘦、遮肉、缺陷、问题等容易制造外貌焦虑的词；"
        "可以用‘利落线条’‘比例更清爽’‘行动更舒适’等中性表达；不要强化性别刻板印象。"
        "内容要求：建议必须能指导用户真的搭出一套衣服，要包含上装、下装、外套/叠穿、鞋包、配饰、配色和避坑点；"
        "不同场景必须有明显差异，不要输出同一套模板；语言适合移动端卡片展示。"
        "格式要求：必须只返回合法 JSON 对象，不要 markdown，不要解释。"
    )
    user = f"输入数据：{json.dumps(data, ensure_ascii=False)}\n请严格按这个 JSON schema 返回：{json.dumps(schema, ensure_ascii=False)}"
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


async def call_outfit_llm(local_result: dict, scene: str, season: str, style: str, color: str, priority: str) -> tuple[dict | None, dict]:
    config = get_llm_config()
    safe_config = {
        "provider": config["provider"],
        "model": config["model"],
        "baseUrl": config["baseUrl"],
        "enabled": config["enabled"],
        "hasApiKey": config["hasApiKey"],
        "envExists": config["envExists"],
    }
    if not config["enabled"]:
        return None, {"used": False, "status": "not-configured", "message": "未配置大模型 API，已使用本地穿搭规则。", "config": safe_config}
    url = config["baseUrl"] + "/chat/completions"
    payload = {
        "model": config["model"],
        "messages": build_outfit_messages(local_result, scene, season, style, color, priority),
        "temperature": 0.55,
        "max_tokens": 1350,
    }
    headers = {"Authorization": "Bearer " + config["apiKey"], "Content-Type": "application/json"}
    try:
        timeout = httpx.Timeout(config["timeout"], connect=5.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, headers=headers, json=payload)
        if response.status_code >= 400:
            return None, {"used": True, "status": "http-error", "message": f"大模型 API HTTP 错误：{response.status_code}", "error": response.text[:1000], "config": safe_config}
        data = response.json()
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        parsed = extract_json_object(content)
        return normalize_outfit_result(parsed, local_result), {"used": True, "status": "success", "message": "大模型已成功生成穿搭建议。", "config": safe_config}
    except Exception as exc:
        return None, {"used": True, "status": "exception", "message": "大模型穿搭调用失败，已自动回退本地规则。", "errorType": exc.__class__.__name__, "error": str(exc), "config": safe_config}


@app.get("/api/health")
def health_check():
    config = get_llm_config()
    return {
        "success": True,
        "status": "ok",
        "version": "2026.05-four-modules-v11-wardrobe-memory",
        "message": "Zhisu backend is running. v11 adds wardrobe memory for repeated outfit recommendations.",
        "opencvVersion": cv2.__version__,
        "numpyVersion": np.__version__,
        "localCascadeExists": LOCAL_CASCADE_PATH.exists(),
        "cv2CascadeExists": CV2_CASCADE_PATH.exists(),
        "cascadeReady": load_face_detector()[0] is not None,
        "uploadDir": str(UPLOAD_DIR),
        "llm": {
            "enabled": config["enabled"],
            "provider": config["provider"],
            "model": config["model"],
            "hasApiKey": config["hasApiKey"],
            "envExists": config["envExists"],
        },
    }


@app.get("/api/model-status")
def model_status():
    config = get_llm_config()
    mode = "llm-text-ready" if config["enabled"] else "opencv-local-fallback"
    return {
        "success": True,
        "mode": mode,
        "provider": config["provider"],
        "model": config["model"] or "未配置",
        "hasApiKey": config["hasApiKey"],
        "envExists": config["envExists"],
        "baseUrl": config["baseUrl"] or "未配置",
        "message": "已配置大模型 API，将在检测到有效人脸后生成妆造建议。" if config["enabled"] else "未配置大模型 API，目前使用 OpenCV + 本地规则回退。",
    }


@app.post("/api/debug-post")
async def debug_post(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    return {
        "success": True,
        "status": "ok",
        "message": "普通 POST 请求已成功到达后端。",
        "received": body,
    }


@app.get("/api/test-llm")
async def test_llm():
    """Quickly test whether the configured LLM can respond. Does not require image upload."""
    local_result = build_local_makeup_result("椭圆脸", "人脸清晰度与占比适合基础分析", 1, "daily", "natural")
    detection = {"faceCount": 1, "rawFaceCount": 1, "mainFace": {"width": 180, "height": 220}}
    llm_result, llm_meta = await call_llm(local_result, detection, "daily", "natural")
    return {
        "success": bool(llm_result),
        "message": "大模型测试成功。" if llm_result else "大模型测试失败或未配置，请查看 llm 字段。",
        "llm": llm_meta,
        "sample": llm_result or local_result,
    }





def parse_list_field(value: str) -> list[str]:
    if not value:
        return []
    value = str(value).strip()
    if not value:
        return []
    try:
        parsed = json.loads(value)
        if isinstance(parsed, list):
            return [str(x).strip() for x in parsed if str(x).strip()][:20]
    except Exception:
        pass
    parts = re.split(r"[,，、\n/]+", value)
    return [x.strip() for x in parts if x.strip()][:20]


def dominant_colors_from_image(content: bytes, limit: int = 5) -> list[str]:
    """A tiny local color hint for outfit photos. It is not clothing recognition."""
    try:
        arr = np.frombuffer(content, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            return []
        img = cv2.resize(img, (80, 120))
        pixels = img.reshape(-1, 3)
        # sample every few pixels for speed
        pixels = pixels[::8]
        # Map rough BGR colors to human labels.
        labels = {}
        for b, g, r in pixels:
            mx = max(int(r), int(g), int(b))
            mn = min(int(r), int(g), int(b))
            if mx < 55:
                name = "黑色/深色"
            elif mn > 205:
                name = "白色/浅色"
            elif mx - mn < 28:
                name = "灰色/中性色"
            elif r > g and r > b:
                name = "红/粉/棕暖色"
            elif g > r and g > b:
                name = "绿色系"
            elif b > r and b > g:
                name = "蓝/冷色系"
            else:
                name = "混合色"
            labels[name] = labels.get(name, 0) + 1
        return [name for name, _ in sorted(labels.items(), key=lambda kv: kv[1], reverse=True)[:limit]]
    except Exception:
        return []


def get_vision_config():
    base = get_llm_config()
    vision_model = os.getenv("VISION_MODEL", os.getenv("LLM_VISION_MODEL", "")).strip()
    enabled = bool(base["provider"] and base["provider"] != "none" and base["apiKey"] and base["baseUrl"] and vision_model)
    return {
        **base,
        "visionModel": vision_model,
        "enabled": enabled,
    }


async def call_outfit_vision(content: bytes, filename: str = "outfit.jpg") -> tuple[dict | None, dict]:
    """Optional vision-model clothing scan.

    Works only if backend/.env provides VISION_MODEL such as qwen-vl-plus.
    If not configured, the product still works with manual confirmation.
    """
    config = get_vision_config()
    safe_config = {
        "provider": config["provider"],
        "model": config.get("visionModel", ""),
        "baseUrl": config["baseUrl"],
        "enabled": config["enabled"],
        "hasApiKey": config["hasApiKey"],
        "envExists": config["envExists"],
    }
    if not config["enabled"]:
        return None, {"used": False, "status": "not-configured", "message": "未配置视觉模型，已进入手动确认流程。", "config": safe_config}
    try:
        import base64
        ext = Path(filename).suffix.lower().replace('.', '') or 'jpeg'
        if ext == 'jpg':
            ext = 'jpeg'
        data_url = f"data:image/{ext};base64," + base64.b64encode(content).decode('utf-8')
        schema = {
            "currentTop": "当前上装类型、颜色和风格，无法判断则写需要用户确认",
            "currentBottom": "当前下装类型、颜色和风格，无法判断则写需要用户确认",
            "currentOuterwear": "外套/叠穿情况，无法判断则写无明显外套或需要用户确认",
            "currentShoes": "鞋子类型和颜色，无法判断则写需要用户确认",
            "currentBag": "包袋，无法判断则写未识别",
            "colorSummary": ["3-5个主要颜色/色系"],
            "styleSummary": "当前整体风格的中性描述，不评价身材和外貌",
            "bodyNotes": "只描述姿态/入镜情况，如全身是否完整、光线是否清晰；不要推断身高体重，不评价身材",
            "confidence": "high/medium/low",
            "needUserConfirm": True,
            "suggestionsForRetake": ["如果照片不清晰，给出1-3条重拍建议"]
        }
        system = (
            "你是穿搭系统的图像理解助手。请识别用户全身照中的当前穿着、颜色和入镜质量。"
            "不要评价身材好坏，不要推断身高体重，不要使用显瘦、遮肉、缺陷等表达。"
            "如果无法确认某个单品，请明确写需要用户确认。只返回合法 JSON。"
        )
        user_text = "请根据图片识别当前穿着，并按 schema 返回 JSON：" + json.dumps(schema, ensure_ascii=False)
        payload = {
            "model": config["visionModel"],
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": [
                    {"type": "text", "text": user_text},
                    {"type": "image_url", "image_url": {"url": data_url}}
                ]}
            ],
            "temperature": 0.2,
            "max_tokens": 700,
        }
        headers = {"Authorization": "Bearer " + config["apiKey"], "Content-Type": "application/json"}
        timeout = httpx.Timeout(config["timeout"], connect=5.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(config["baseUrl"] + "/chat/completions", headers=headers, json=payload)
        if response.status_code >= 400:
            return None, {"used": True, "status": "http-error", "message": f"视觉模型 HTTP 错误：{response.status_code}", "error": response.text[:1000], "config": safe_config}
        data = response.json()
        content_text = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        parsed = extract_json_object(content_text)
        return parsed, {"used": True, "status": "success", "message": "视觉模型已返回当前穿着识别结果。", "config": safe_config}
    except Exception as exc:
        return None, {"used": True, "status": "exception", "message": "视觉识别暂时失败，请手动确认当前穿着。", "errorType": exc.__class__.__name__, "error": str(exc), "config": safe_config}


def build_local_wardrobe_outfit_result(payload: dict) -> dict:
    scene_name = OUTFIT_SCENE_LABELS.get(payload.get("scene", "campus"), "校园日常")
    season_name = OUTFIT_SEASON_LABELS.get(payload.get("season", "spring"), "春秋微凉")
    style_name = OUTFIT_STYLE_LABELS.get(payload.get("style", "clean"), "干净简约")
    color_name = OUTFIT_COLOR_LABELS.get(payload.get("color", "free"), "无特别偏好")
    priority_name = OUTFIT_PRIORITY_LABELS.get(payload.get("priority", "comfort"), "舒适好走")
    closet = payload.get("closet", {}) or {}
    current = payload.get("current", {}) or {}

    tops = closet.get("tops") or []
    bottoms = closet.get("bottoms") or []
    outerwears = closet.get("outerwears") or []
    shoes = closet.get("shoes") or []
    bags = closet.get("bags") or []
    accessories = closet.get("accessories") or []

    top = tops[0] if tops else (current.get("top") or "干净基础上装")
    bottom = bottoms[0] if bottoms else (current.get("bottom") or "利落下装")
    outer = outerwears[0] if outerwears else (current.get("outerwear") or ("轻薄外套" if season_name != "夏季清爽" else "防晒衬衫/薄开衫"))
    shoe = shoes[0] if shoes else (current.get("shoes") or "舒适小白鞋/乐福鞋")
    bag = bags[0] if bags else (current.get("bag") or "简洁包袋")
    acc = accessories[0] if accessories else "小体量配饰"

    formula = f"{top} + {bottom} + {shoe}"
    if season_name != "夏季清爽":
        formula += f" + {outer}"

    return {
        "source": "local-wardrobe-rule",
        "llmUsed": False,
        "title": f"{scene_name} · 衣橱优先搭配",
        "summary": f"优先从你已有的衣服里组合一套适合{scene_name}的{style_name}方案，重点满足{priority_name}。",
        "keywords": ["衣橱优先", scene_name, style_name, priority_name],
        "sceneName": scene_name,
        "seasonName": season_name,
        "styleName": style_name,
        "colorPreference": color_name,
        "priorityName": priority_name,
        "currentOutfitSummary": f"当前穿着参考：上装 {current.get('top','待确认')}；下装 {current.get('bottom','待确认')}；鞋子 {current.get('shoes','待确认')}。",
        "outfitGoal": f"在尽量使用已有单品的前提下，完成一套适合{scene_name}的{style_name}穿搭。",
        "suitabilityReason": f"{scene_name}更需要整体协调和场景得体，优先使用衣橱已有单品能提高可执行性。",
        "outfitFormula": formula,
        "colorPalette": parse_list_field(payload.get("localColors", "")) or ["米白", "浅灰", "低饱和色", "深色点缀"],
        "useOwnedLook": {
            "name": "方案 A · 优先使用已有衣服",
            "items": [top, bottom, outer, shoe, bag],
            "why": "这套方案优先复用你已经拥有的单品，适合快速出门和降低搭配成本。"
        },
        "tweakCurrentLook": {
            "name": "方案 B · 当前穿着微调",
            "keep": [x for x in [current.get('top'), current.get('bottom'), current.get('shoes')] if x],
            "change": ["调整颜色呼应", "增加一处更适合场景的小配饰", "根据正式度更换鞋包"],
            "why": "保留当前穿着中可用的部分，只替换影响场景适配的单品。"
        },
        "pieces": {"top": top, "bottom": bottom, "outerwear": outer, "shoes": shoe, "bag": bag, "accessories": acc},
        "shoppingSuggestions": [
            {"type": "低饱和基础外套", "reason": "能提高衣橱复用率，适合多场景叠穿。"},
            {"type": "简洁舒适鞋", "reason": "能同时兼顾通勤、校园和轻社交场景。"},
            {"type": "中性色包袋", "reason": "容易和已有单品呼应，降低搭配难度。"}
        ],
        "avoidList": ["不要为了风格牺牲舒适度", "全身亮点控制在一到两处", "颜色过多时优先删减配饰"],
        "arPreviewPlan": "AR 预览页可先展示全身照、搭配公式、颜色板和推荐单品卡片，后续再升级为真实试穿。",
        "careNote": "穿搭建议只服务于场景表达和个人舒适度，不评价身材或外貌。"
    }


def normalize_wardrobe_outfit_result(raw: dict, local_result: dict) -> dict:
    def sv(key, fallback=""):
        value = raw.get(key, fallback)
        if value is None:
            return fallback
        return str(value).strip() or fallback
    def lv(key, fallback, limit=10):
        value = raw.get(key, fallback)
        if isinstance(value, list):
            return [str(x).strip() for x in value if str(x).strip()][:limit] or fallback
        if isinstance(value, str) and value.strip():
            return [value.strip()]
        return fallback
    def dictv(key, fallback):
        value = raw.get(key, fallback)
        return value if isinstance(value, dict) else fallback
    return {
        **local_result,
        "source": "llm-wardrobe-text",
        "llmUsed": True,
        "title": sv("title", local_result.get("title", "衣橱穿搭方案")),
        "summary": sv("summary", local_result.get("summary", "已生成衣橱穿搭建议。")),
        "keywords": lv("keywords", local_result.get("keywords", []), 5),
        "currentOutfitSummary": sv("currentOutfitSummary", local_result.get("currentOutfitSummary", "")),
        "outfitGoal": sv("outfitGoal", local_result.get("outfitGoal", "")),
        "suitabilityReason": sv("suitabilityReason", local_result.get("suitabilityReason", "")),
        "outfitFormula": sv("outfitFormula", local_result.get("outfitFormula", "")),
        "colorPalette": lv("colorPalette", local_result.get("colorPalette", []), 6),
        "useOwnedLook": dictv("useOwnedLook", local_result.get("useOwnedLook", {})),
        "tweakCurrentLook": dictv("tweakCurrentLook", local_result.get("tweakCurrentLook", {})),
        "pieces": dictv("pieces", local_result.get("pieces", {})),
        "shoppingSuggestions": raw.get("shoppingSuggestions", local_result.get("shoppingSuggestions", [])) if isinstance(raw.get("shoppingSuggestions", []), list) else local_result.get("shoppingSuggestions", []),
        "avoidList": lv("avoidList", local_result.get("avoidList", []), 6),
        "arPreviewPlan": sv("arPreviewPlan", local_result.get("arPreviewPlan", "")),
        "careNote": sv("careNote", local_result.get("careNote", "穿搭建议只做参考，可按个人喜好调整。")),
        "sceneName": sv("sceneName", local_result.get("sceneName", "校园日常")),
        "seasonName": sv("seasonName", local_result.get("seasonName", "春秋微凉")),
        "styleName": sv("styleName", local_result.get("styleName", "干净简约")),
        "colorPreference": sv("colorPreference", local_result.get("colorPreference", "无特别偏好")),
        "priorityName": sv("priorityName", local_result.get("priorityName", "舒适好走")),
    }


def build_wardrobe_outfit_messages(local_result: dict, payload: dict) -> list[dict]:
    schema = {
        "title": "8-18字，穿搭方案标题",
        "summary": "35-70字，总结方案方向",
        "keywords": ["3-5个关键词"],
        "sceneName": "场景名称",
        "seasonName": "季节名称",
        "styleName": "风格名称",
        "colorPreference": "颜色偏好",
        "priorityName": "本次重点",
        "currentOutfitSummary": "对当前穿着的中性总结，不评价身材",
        "outfitGoal": "本次穿搭目标，30-60字",
        "suitabilityReason": "为什么这样搭配，必须结合场景、当前穿着和已有衣橱，50-90字",
        "outfitFormula": "搭配公式，包含已有单品优先逻辑",
        "colorPalette": ["4-6个推荐色"],
        "useOwnedLook": {"name": "方案A名称", "items": ["优先使用用户已有衣服的3-6个单品"], "why": "为什么适合"},
        "tweakCurrentLook": {"name": "方案B名称", "keep": ["建议保留的当前单品"], "change": ["建议替换/增加的单品"], "why": "为什么这样微调"},
        "pieces": {"top": "上装", "bottom": "下装", "outerwear": "外套", "shoes": "鞋子", "bag": "包袋", "accessories": "配饰"},
        "shoppingSuggestions": [{"type": "建议补充的衣服类型", "reason": "为什么值得补充，不推荐具体品牌"}],
        "avoidList": ["3-5条避坑，不使用身材焦虑词"],
        "arPreviewPlan": "如何在预览页展示这套方案，30-70字",
        "careNote": "健康审美提示，强调穿搭表达自我，不评价身材"
    }
    system = (
        "你是 AI 衣橱穿搭顾问。请根据用户当前穿着、已有衣橱、场景、季节、风格、颜色偏好和实用重点生成穿搭方案。"
        "必须优先使用用户已有衣服；只有当衣橱缺少关键单品时，才推荐购买衣服类型，不要推荐具体品牌和价格。"
        "不要评价身材好坏，不要推断身高体重，不要使用显瘦、遮肉、缺陷、腿短、胯宽等容易制造焦虑的词。"
        "可以使用‘线条更清爽’‘场景更得体’‘颜色更协调’‘行动更舒适’等中性表达。"
        "输出必须具体到单品组合、保留哪些当前穿着、替换什么、补充什么、为什么适合。"
        "必须只返回合法 JSON，不要 markdown，不要解释。"
    )
    user = "输入数据：" + json.dumps(payload, ensure_ascii=False) + "\n本地兜底方案：" + json.dumps(local_result, ensure_ascii=False) + "\n请严格按 schema 返回：" + json.dumps(schema, ensure_ascii=False)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


async def call_wardrobe_outfit_llm(local_result: dict, payload: dict) -> tuple[dict | None, dict]:
    config = get_llm_config()
    safe_config = {"provider": config["provider"], "model": config["model"], "baseUrl": config["baseUrl"], "enabled": config["enabled"], "hasApiKey": config["hasApiKey"], "envExists": config["envExists"]}
    if not config["enabled"]:
        return None, {"used": False, "status": "not-configured", "message": "未配置大模型 API，已使用衣橱本地规则。", "config": safe_config}
    try:
        request_payload = {"model": config["model"], "messages": build_wardrobe_outfit_messages(local_result, payload), "temperature": 0.55, "max_tokens": 1500}
        headers = {"Authorization": "Bearer " + config["apiKey"], "Content-Type": "application/json"}
        timeout = httpx.Timeout(config["timeout"], connect=5.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(config["baseUrl"] + "/chat/completions", headers=headers, json=request_payload)
        if response.status_code >= 400:
            return None, {"used": True, "status": "http-error", "message": f"大模型 API HTTP 错误：{response.status_code}", "error": response.text[:1000], "config": safe_config}
        data = response.json()
        text = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        parsed = extract_json_object(text)
        return normalize_wardrobe_outfit_result(parsed, local_result), {"used": True, "status": "success", "message": "大模型已生成衣橱穿搭方案。", "config": safe_config}
    except Exception as exc:
        return None, {"used": True, "status": "exception", "message": "大模型衣橱穿搭调用失败，已自动回退本地规则。", "errorType": exc.__class__.__name__, "error": str(exc), "config": safe_config}


@app.post("/api/generate-outfit")
async def generate_outfit(
    profile: str = Form("general"),
    scene: str = Form("campus"),
    season: str = Form("spring"),
    style: str = Form("clean"),
    color: str = Form("free"),
    priority: str = Form("comfort"),
):
    local_result = build_local_outfit_result(scene, season, style, color, priority)
    llm_result, llm_meta = await call_outfit_llm(local_result, scene, season, style, color, priority)
    final_result = llm_result or local_result
    mode = "llm-text" if llm_result else ("local-fallback" if llm_meta.get("used") else "local-rule")
    return {
        "success": True,
        "mode": mode,
        "message": "已生成穿搭搭配建议。",
        "profile": profile,
        "profileName": get_profile_name(profile),
        "profilePrompt": get_profile_prompt(profile),
        "scene": scene,
        "season": season,
        "style": style,
        "color": color,
        "priority": priority,
        "sceneName": OUTFIT_SCENE_LABELS.get(scene, "校园日常"),
        "seasonName": OUTFIT_SEASON_LABELS.get(season, "春秋微凉"),
        "styleName": OUTFIT_STYLE_LABELS.get(style, "干净简约"),
        "colorName": OUTFIT_COLOR_LABELS.get(color, "无特别偏好"),
        "priorityName": OUTFIT_PRIORITY_LABELS.get(priority, "舒适好走"),
        "llm": llm_meta,
        "result": final_result,
    }




@app.post("/api/scan-outfit-photo")
async def scan_outfit_photo(file: UploadFile = File(...)):
    if not file.filename:
        return {"success": False, "message": "未收到图片，请重新选择。"}
    content = await file.read()
    if not content:
        return {"success": False, "message": "上传图片为空，请重新选择。"}
    suffix = Path(file.filename).suffix.lower() or ".jpg"
    safe_name = f"outfit_{uuid4().hex}{suffix}"
    save_path = UPLOAD_DIR / safe_name
    save_path.write_bytes(content)
    arr = np.frombuffer(content, dtype=np.uint8)
    image = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    image_info = {"width": 0, "height": 0, "size": len(content)}
    if image is not None:
        h, w = image.shape[:2]
        image_info.update({"width": int(w), "height": int(h)})
    local_colors = dominant_colors_from_image(content)
    pose_result = analyze_body_pose(content)
    vision_result, vision_meta = await call_outfit_vision(content, file.filename)
    if vision_result:
        scan = {
            "source": "vision-model",
            "currentTop": str(vision_result.get("currentTop", "需要用户确认")),
            "currentBottom": str(vision_result.get("currentBottom", "需要用户确认")),
            "currentOuterwear": str(vision_result.get("currentOuterwear", "需要用户确认")),
            "currentShoes": str(vision_result.get("currentShoes", "需要用户确认")),
            "currentBag": str(vision_result.get("currentBag", "未识别")),
            "colorSummary": vision_result.get("colorSummary", local_colors),
            "styleSummary": str(vision_result.get("styleSummary", "请结合实际穿着手动确认")),
            "bodyNotes": str(vision_result.get("bodyNotes", "仅用于判断入镜与光线，不做身材评价。")) + " " + pose_result.get("summary", ""),
            "confidence": str(vision_result.get("confidence", "medium")),
            "needUserConfirm": True,
            "suggestionsForRetake": vision_result.get("suggestionsForRetake", []),
        }
    else:
        scan = {
            "source": "local-image-hint",
            "currentTop": "请手动填写或选择上装",
            "currentBottom": "请手动填写或选择下装",
            "currentOuterwear": "无明显外套/请确认",
            "currentShoes": "请手动填写鞋子",
            "currentBag": "未识别/可手动填写",
            "colorSummary": local_colors,
            "styleSummary": "已完成图片上传；当前版本默认进入手动确认流程。",
            "bodyNotes": "请确认照片是否全身入镜、光线清晰、衣服无遮挡。系统不做身材评价。" + " " + pose_result.get("summary", ""),
            "confidence": "low",
            "needUserConfirm": True,
            "suggestionsForRetake": ["尽量全身入镜", "光线清晰，避免强逆光", "背景尽量简洁，衣服无遮挡"],
        }
    return {
        "success": True,
        "message": "已读取全身照，请确认当前穿着。",
        "file": {"originalName": file.filename, "savedName": safe_name, "size": len(content), "contentType": file.content_type or "unknown"},
        "image": image_info,
        "localColors": local_colors,
        "vision": vision_meta,
        "pose": pose_result,
        "scan": scan,
    }


@app.post("/api/generate-wardrobe-outfit")
async def generate_wardrobe_outfit(
    profile: str = Form("general"),
    scene: str = Form("campus"),
    season: str = Form("spring"),
    style: str = Form("clean"),
    color: str = Form("free"),
    priority: str = Form("comfort"),
    currentTop: str = Form(""),
    currentBottom: str = Form(""),
    currentOuterwear: str = Form(""),
    currentShoes: str = Form(""),
    currentBag: str = Form(""),
    bodyNotes: str = Form(""),
    localColors: str = Form(""),
    closetTops: str = Form(""),
    closetBottoms: str = Form(""),
    closetOuterwears: str = Form(""),
    closetShoes: str = Form(""),
    closetBags: str = Form(""),
    closetAccessories: str = Form(""),
    customCloset: str = Form(""),
):
    payload = {
        "profile": profile,
        "profileName": get_profile_name(profile),
        "profilePrompt": get_profile_prompt(profile),
        "scene": scene,
        "season": season,
        "style": style,
        "color": color,
        "priority": priority,
        "sceneName": OUTFIT_SCENE_LABELS.get(scene, "校园日常"),
        "seasonName": OUTFIT_SEASON_LABELS.get(season, "春秋微凉"),
        "styleName": OUTFIT_STYLE_LABELS.get(style, "干净简约"),
        "colorName": OUTFIT_COLOR_LABELS.get(color, "无特别偏好"),
        "priorityName": OUTFIT_PRIORITY_LABELS.get(priority, "舒适好走"),
        "current": {
            "top": currentTop.strip(),
            "bottom": currentBottom.strip(),
            "outerwear": currentOuterwear.strip(),
            "shoes": currentShoes.strip(),
            "bag": currentBag.strip(),
            "bodyNotes": bodyNotes.strip(),
        },
        "localColors": localColors,
        "closet": {
            "tops": parse_list_field(closetTops),
            "bottoms": parse_list_field(closetBottoms),
            "outerwears": parse_list_field(closetOuterwears),
            "shoes": parse_list_field(closetShoes),
            "bags": parse_list_field(closetBags),
            "accessories": parse_list_field(closetAccessories),
            "custom": parse_list_field(customCloset),
        },
        "note": "请优先使用用户已有衣服，并给出当前穿着微调方案；如缺少关键单品，只推荐衣服类型，不推荐具体品牌。"
    }
    local_result = build_local_wardrobe_outfit_result(payload)
    llm_result, llm_meta = await call_wardrobe_outfit_llm(local_result, payload)
    final_result = llm_result or local_result
    mode = "llm-wardrobe-text" if llm_result else ("local-fallback" if llm_meta.get("used") else "local-rule")
    return {"success": True, "mode": mode, "message": "已生成衣橱穿搭方案。", "input": payload, "llm": llm_meta, "result": final_result}

@app.post("/api/analyze-face")
async def analyze_face(file: UploadFile = File(...), scenario: str = Form("daily"), style: str = Form("natural"), profile: str = Form("general")):
    if not file.filename:
        return {"success": False, "message": "未收到文件名，请重新选择图片。"}

    suffix = Path(file.filename).suffix.lower() or ".jpg"
    safe_name = f"{uuid4().hex}{suffix}"
    save_path = UPLOAD_DIR / safe_name

    content = await file.read()
    if not content:
        return {"success": False, "message": "上传文件为空，请重新选择图片。"}

    save_path.write_bytes(content)

    image_array = np.frombuffer(content, dtype=np.uint8)
    image = cv2.imdecode(image_array, cv2.IMREAD_COLOR)
    if image is None:
        return {
            "success": False,
            "mode": "opencv-local",
            "message": "图片解码失败。请优先选择 jpg/png 原图，不要选择微信聊天里的特殊缓存文件。",
            "file": {
                "originalName": file.filename,
                "savedName": safe_name,
                "size": len(content),
                "contentType": file.content_type or "unknown",
            },
        }

    detector, loaded_cascade_path, cascade_attempts = load_face_detector()
    if detector is None:
        return {
            "success": False,
            "mode": "opencv-local",
            "message": "OpenCV 人脸检测模型加载失败。已尝试本地 assets 与 cv2.data 路径，请查看 debug。",
            "debug": {
                "localCascadePath": str(LOCAL_CASCADE_PATH),
                "localCascadeExists": LOCAL_CASCADE_PATH.exists(),
                "cv2CascadePath": str(CV2_CASCADE_PATH),
                "cv2CascadeExists": CV2_CASCADE_PATH.exists(),
                "attempts": cascade_attempts,
                "opencvVersion": cv2.__version__,
            },
        }

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    raw_faces = detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=6, minSize=(60, 60))

    image_height, image_width = image.shape[:2]
    raw_face_boxes = [
        {"x": int(x), "y": int(y), "width": int(w), "height": int(h)}
        for (x, y, w, h) in raw_faces
    ]

    face_boxes, rejected_faces, filter_rules = filter_valid_faces(raw_faces, image_width, image_height)
    face_count = len(face_boxes)

    if face_count > 0:
        main_face = max(face_boxes, key=lambda item: item["width"] * item["height"])
        face_shape = estimate_face_shape(main_face["width"], main_face["height"])
        quality = estimate_quality(image_width, image_height, main_face["width"], main_face["height"])
    else:
        main_face = None
        face_shape = "未检测到有效人脸"
        if len(raw_face_boxes) > 0:
            quality = "检测到疑似人脸区域，但已被误检过滤规则排除。请上传清晰正脸照片。"
        else:
            quality = "未检测到清晰正脸"

    detection = {
        "cascadePath": loaded_cascade_path,
        "rawFaceCount": len(raw_face_boxes),
        "faceCount": face_count,
        "validFaceCount": face_count,
        "mainFace": main_face,
        "faceBoxes": face_boxes,
        "rawFaceBoxes": raw_face_boxes,
        "rejectedFaces": rejected_faces[:10],
        "filterRules": filter_rules,
    }

    local_result = build_local_makeup_result(face_shape, quality, face_count, scenario, style)

    makeup_vision_result = None
    makeup_vision_meta = {"used": False, "status": "skipped", "message": "未启用妆造视觉模型。"}
    if face_count > 0:
        makeup_vision_result, makeup_vision_meta = await call_makeup_vision(content, file.filename)
        if makeup_vision_result:
            local_result["visualAnalysis"] = makeup_vision_result
            if makeup_vision_result.get("faceShape"):
                local_result["faceShape"] = str(makeup_vision_result.get("faceShape"))
            if makeup_vision_result.get("skinTone"):
                local_result["skinTone"] = str(makeup_vision_result.get("skinTone"))
            if makeup_vision_result.get("photoQuality"):
                local_result["quality"] = str(makeup_vision_result.get("photoQuality"))
    if face_count == 0 and len(raw_face_boxes) > 0:
        local_result["quality"] = quality
        local_result["advice"] = [
            "当前图片可能是花朵、风景、物品或背景纹理，未通过有效人脸过滤。",
            "请上传清晰、正脸、无遮挡、光线均匀的人像照片。",
            "本步骤使用传统 OpenCV 检测，后续可接入更强的人脸检测或多模态大模型进行语义校验。",
        ]

    llm_meta = {"used": False, "status": "skipped", "message": "未检测到有效人脸，跳过大模型调用。"}
    final_result = local_result
    response_mode = "opencv-local-filter"
    if face_count > 0:
        llm_result, llm_meta = await call_llm(local_result, detection, scenario, style, profile)
        if llm_result:
            final_result = llm_result
            response_mode = "llm-text"
        elif llm_meta.get("used"):
            response_mode = "local-fallback"
            final_result["llmUsed"] = False
            final_result["llmError"] = llm_meta.get("message", "大模型调用失败")

    return {
        "success": True,
        "mode": response_mode,
        "message": "图片已上传到后端，并完成 OpenCV 检测；如已配置 API，则由大模型生成妆造建议。",
        "scene": scenario,
        "sceneName": SCENE_LABELS.get(scenario, "日常通勤"),
        "profile": profile,
        "profileName": get_profile_name(profile),
        "style": style,
        "styleName": STYLE_LABELS.get(style, "清透自然"),
        "file": {
            "originalName": file.filename,
            "savedName": safe_name,
            "size": len(content),
            "contentType": file.content_type or "unknown",
        },
        "image": {"width": int(image_width), "height": int(image_height)},
        "detection": detection,
        "llm": llm_meta,
        "result": final_result,
    }


# ===== v8 overrides: source visibility, profile-aware prompt, safer cascade loading =====
def load_face_detector():
    """Prefer bundled cascade copied to temp path to avoid Windows/Chinese-path cv2.data errors."""
    attempts = []
    local_candidate = Path(LOCAL_CASCADE_PATH)
    attempts.append({"path": str(local_candidate), "exists": local_candidate.exists(), "method": "local-temp-copy-source-v8"})
    if local_candidate.exists():
        temp_path = Path(tempfile.gettempdir()) / "zhisu_haarcascade_frontalface_default.xml"
        try:
            shutil.copyfile(local_candidate, temp_path)
            attempts.append({"path": str(temp_path), "exists": temp_path.exists(), "method": "local-temp-copy-v8"})
            detector = cv2.CascadeClassifier(str(temp_path))
            if not detector.empty():
                return detector, str(temp_path), attempts
        except Exception as exc:
            attempts.append({"path": str(temp_path), "exists": False, "method": "local-temp-copy-v8", "error": str(exc)})
    cv2_candidate = Path(CV2_CASCADE_PATH)
    attempts.append({"path": str(cv2_candidate), "exists": cv2_candidate.exists(), "method": "cv2.data-direct-v8"})
    if cv2_candidate.exists():
        detector = cv2.CascadeClassifier(str(cv2_candidate))
        if not detector.empty():
            return detector, str(cv2_candidate), attempts
    return None, "", attempts


def build_llm_messages(local_result: dict, detection: dict, scene: str, style: str = "natural", profile: str = "general") -> list[dict]:
    scene_name = SCENE_LABELS.get(scene, "日常通勤")
    style_name = STYLE_LABELS.get(style, "清透自然")
    profile_name = get_profile_name(profile)
    data = {
        "profile": profile_name,
        "profileContext": get_profile_prompt(profile),
        "scene": scene_name,
        "stylePreference": style_name,
        "faceShape": local_result.get("faceShape"),
        "skinTone": local_result.get("skinTone"),
        "quality": local_result.get("quality"),
        "validFaceCount": detection.get("faceCount"),
        "rawFaceCount": detection.get("rawFaceCount"),
        "mainFace": detection.get("mainFace"),
        "note": "当前输入来自 OpenCV 本地检测结果，模型不能直接看到图片，请基于结构化信息给出温和、实用、非评判性的妆造建议。",
    }
    schema = {
        "summary": "一句话总结，24-42字，要体现用户身份、场景和风格差异",
        "keywords": ["3-4个妆造关键词，每个不超过6个字"],
        "makeupStyle": "结合用户身份、场景和风格偏好给出的推荐妆造风格，8-14字",
        "faceShape": "沿用或温和改写脸型描述，不使用缺陷化表达",
        "skinTone": "温和描述肤色/色调，不做绝对判断",
        "quality": "图片/分析质量说明，提醒建议要友好",
        "baseMakeup": "底妆建议，具体可执行，20-45字",
        "eyeMakeup": "眼妆建议，具体可执行，20-45字",
        "blush": "腮红建议，具体可执行，20-45字",
        "lip": "唇妆建议，具体可执行，20-45字",
        "hairAdvice": "发型/整体氛围建议，20-45字",
        "sceneAdvice": "结合用户身份、场景与风格偏好的建议，35-70字",
        "makeupGoal": "本次妆容目标，28-50字",
        "suitabilityReason": "为什么这样推荐，40-75字，要结合用户身份、场景、风格、脸型参考，不评价颜值",
        "toolKit": ["完成该妆容建议准备的工具/产品，5-7项，每项不超过12字"],
        "routineSteps": [{"title": "步骤名称", "action": "具体怎么做，35-70字", "reason": "为什么这样做，20-50字"}],
        "avoidList": ["容易影响预期效果的避坑点，3-5条，每条不超过26字"],
        "touchUpAdvice": "补妆和维持妆效建议，30-55字",
        "advice": ["3-5条可执行建议，每条20-40字"],
        "steps": ["4-6步简洁执行流程，每步不超过28字"],
        "tips": ["2-4条注意事项，每条不超过32字"],
    }
    system = (
        "你是微信小程序‘智塑’中的 AI 妆造建议助手。"
        "你必须根据用户身份、使用场景、风格偏好和面部基础检测结果做差异化建议，不要输出通用模板。"
        "安全要求：不评价颜值，不打分，不使用缺陷/问题/不好看等词，不提供医疗、整形、皮肤诊断建议。"
        "内容要求：每个建议都要能指导用户行动，说明怎么做、用什么色系、注意什么边界。"
        "场景差异要求：校园、职场、社交、正式展示的妆面重点必须不同。"
        "格式要求：只返回合法 JSON 对象，不要 markdown，不要解释。"
    )
    user = f"输入数据：{json.dumps(data, ensure_ascii=False)}\n请严格按这个 JSON schema 返回：{json.dumps(schema, ensure_ascii=False)}"
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


async def call_llm(local_result: dict, detection: dict, scene: str, style: str = "natural", profile: str = "general") -> tuple[dict | None, dict]:
    config = get_llm_config()
    safe_config = {"provider": config["provider"], "model": config["model"], "baseUrl": config["baseUrl"], "enabled": config["enabled"], "hasApiKey": config["hasApiKey"], "envExists": config["envExists"], "timeout": config["timeout"]}
    if not config["enabled"]:
        return None, {"used": False, "status": "not-configured", "message": "未配置大模型 API，已使用本地规则结果。", "config": safe_config}
    url = config["baseUrl"] + "/chat/completions"
    payload = {"model": config["model"], "messages": build_llm_messages(local_result, detection, scene, style, profile), "temperature": 0.45, "max_tokens": 1050}
    headers = {"Authorization": "Bearer " + config["apiKey"], "Content-Type": "application/json"}
    started = time.time()
    try:
        timeout = httpx.Timeout(config["timeout"], connect=8.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, headers=headers, json=payload)
        elapsed = int((time.time() - started) * 1000)
        if response.status_code >= 400:
            return None, {"used": True, "status": "http-error", "message": f"大模型 API HTTP 错误：{response.status_code}", "error": response.text[:1000], "durationMs": elapsed, "config": safe_config}
        data = response.json()
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        parsed = extract_json_object(content)
        normalized = normalize_llm_result(parsed, local_result)
        normalized["aiSourceLabel"] = "千问 AI 生成"
        return normalized, {"used": True, "status": "success", "message": "大模型已成功生成妆造建议。", "durationMs": elapsed, "config": safe_config}
    except Exception as exc:
        elapsed = int((time.time() - started) * 1000)
        return None, {"used": True, "status": "exception", "message": "大模型调用失败，已自动回退本地规则结果。", "errorType": exc.__class__.__name__, "error": str(exc), "durationMs": elapsed, "config": safe_config}


async def call_wardrobe_outfit_llm(local_result: dict, payload: dict) -> tuple[dict | None, dict]:
    config = get_llm_config()
    safe_config = {"provider": config["provider"], "model": config["model"], "baseUrl": config["baseUrl"], "enabled": config["enabled"], "hasApiKey": config["hasApiKey"], "envExists": config["envExists"], "timeout": config["timeout"]}
    if not config["enabled"]:
        return None, {"used": False, "status": "not-configured", "message": "未配置大模型 API，已使用衣橱本地规则。", "config": safe_config}
    started = time.time()
    url = config["baseUrl"] + "/chat/completions"
    headers = {"Authorization": "Bearer " + config["apiKey"], "Content-Type": "application/json"}
    req_payload = {"model": config["model"], "messages": build_wardrobe_outfit_messages(local_result, payload), "temperature": 0.55, "max_tokens": 1300}
    try:
        timeout = httpx.Timeout(config["timeout"], connect=8.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, headers=headers, json=req_payload)
        elapsed = int((time.time() - started) * 1000)
        if response.status_code >= 400:
            return None, {"used": True, "status": "http-error", "message": f"大模型 API HTTP 错误：{response.status_code}", "error": response.text[:1000], "durationMs": elapsed, "config": safe_config}
        data = response.json()
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        parsed = extract_json_object(content)
        normalized = normalize_wardrobe_outfit_result(parsed, local_result)
        normalized["aiSourceLabel"] = "千问 AI 衣橱方案"
        return normalized, {"used": True, "status": "success", "message": "大模型已成功生成衣橱穿搭建议。", "durationMs": elapsed, "config": safe_config}
    except Exception as exc:
        elapsed = int((time.time() - started) * 1000)
        return None, {"used": True, "status": "exception", "message": "大模型衣橱穿搭调用失败，已自动回退本地规则。", "errorType": exc.__class__.__name__, "error": str(exc), "durationMs": elapsed, "config": safe_config}


@app.get("/api/profile-options")
def profile_options():
    return {"success": True, "profiles": [{"value": k, "name": v, "prompt": USER_PROFILE_PROMPTS.get(k, "")} for k, v in USER_PROFILE_LABELS.items()]}


# ===== v9: scene knowledge base + lightweight server-side growth archive =====
DB_PATH = BASE_DIR / "zhisu_growth.db"

SCENE_KNOWLEDGE = {
    "daily": {"name": "日常通勤", "makeupFocus": "清透、干净、低负担", "outfitFocus": "舒适、易行动、颜色统一", "avoid": ["底妆过厚", "大面积高饱和色"], "promptHint": "建议强调好执行和耐看，不需要强烈镜头感。"},
    "campus": {"name": "校园拍照", "makeupFocus": "自然光下有气色、眉眼干净、低饱和上镜", "outfitFocus": "清爽配色、轻层次、行动方便", "avoid": ["过重眼线", "过复杂配饰"], "promptHint": "建议突出自然光下的清爽感和镜头友好度。"},
    "date": {"name": "轻约会", "makeupFocus": "柔和、亲和、有氛围", "outfitFocus": "舒适自然、小面积氛围色", "avoid": ["攻击感过强", "为了风格牺牲舒适"], "promptHint": "建议强调温和表达和轻松互动，不做吸引力评价。"},
    "interview": {"name": "面试/证件照", "makeupFocus": "整洁、精神、边界清晰", "outfitFocus": "稳重、可信赖、版型干净", "avoid": ["亮片过多", "过短或过夸张单品"], "promptHint": "建议突出可信赖感、精神感和正式度。"},
    "party": {"name": "朋友聚会", "makeupFocus": "一处亮点、气色、不过度", "outfitFocus": "基础色打底、一处记忆点", "avoid": ["全身亮点过多", "色彩过杂"], "promptHint": "建议保留轻松社交感和一处记忆点。"},
    "photo": {"name": "证件/镜头", "makeupFocus": "轮廓清晰、肤色均匀、镜头友好", "outfitFocus": "领口整洁、颜色克制", "avoid": ["高光过强", "衣领杂乱"], "promptHint": "建议强调镜头下清晰但不厚重。"},
    "commute": {"name": "通勤上课", "makeupFocus": "清爽耐看、轻修饰", "outfitFocus": "行动方便、干净利落", "avoid": ["层次过多", "鞋包不舒适"], "promptHint": "建议兼顾精神感和长时间穿着舒适。"},
    "travel": {"name": "周末出行", "makeupFocus": "持久、抗汗、拍照自然", "outfitFocus": "耐走、轻便、可拍照", "avoid": ["不耐走鞋", "不便活动的层次"], "promptHint": "建议兼顾舒适、天气变化和照片完整度。"},
}


def get_scene_knowledge(scene: str) -> dict:
    return SCENE_KNOWLEDGE.get(str(scene or "daily"), SCENE_KNOWLEDGE["daily"])


def init_growth_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS profiles (user_id TEXT PRIMARY KEY, profile TEXT, profile_name TEXT, updated_at TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, module TEXT, result_id TEXT, action TEXT, scene TEXT, style TEXT, source TEXT, created_at TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS wardrobe_memory (user_id TEXT PRIMARY KEY, memory_json TEXT, updated_at TEXT)""")
        conn.commit()


init_growth_db()


def build_llm_messages(local_result: dict, detection: dict, scene: str, style: str = "natural", profile: str = "general") -> list[dict]:
    scene_name = SCENE_LABELS.get(scene, "日常通勤")
    style_name = STYLE_LABELS.get(style, "清透自然")
    profile_name = get_profile_name(profile)
    knowledge = get_scene_knowledge(scene)
    data = {"profile": profile_name, "profileContext": get_profile_prompt(profile), "scene": scene_name, "stylePreference": style_name, "sceneKnowledge": knowledge, "faceShape": local_result.get("faceShape"), "skinTone": local_result.get("skinTone"), "quality": local_result.get("quality"), "validFaceCount": detection.get("faceCount"), "rawFaceCount": detection.get("rawFaceCount"), "mainFace": detection.get("mainFace")}
    schema = {"summary":"一句话总结，必须体现知识库中的场景重点","keywords":["3-4个关键词"],"makeupStyle":"推荐妆造风格","faceShape":"脸型参考","skinTone":"色调参考","quality":"照片参考","baseMakeup":"底妆建议","eyeMakeup":"眼妆建议","blush":"腮红建议","lip":"唇妆建议","hairAdvice":"发型建议","sceneAdvice":"必须结合 sceneKnowledge.promptHint 和 avoid 给出场景化建议","makeupGoal":"妆容目标","suitabilityReason":"推荐理由，结合用户身份、场景知识和风格偏好","toolKit":["工具/产品"],"routineSteps":[{"title":"步骤","action":"怎么做","reason":"为什么"}],"avoidList":["结合知识库的避坑点"],"touchUpAdvice":"补妆建议","advice":["可执行建议"],"steps":["执行流程"],"tips":["温馨提示"]}
    system = "你是智塑 AI 妆造顾问。必须把场景知识库作为专业依据，输出可执行、差异化、非评判性的妆造方案。不评价颜值，不打分，不使用缺陷化词汇。只返回合法 JSON。"
    user = f"输入数据：{json.dumps(data, ensure_ascii=False)}\n请严格按 schema 返回：{json.dumps(schema, ensure_ascii=False)}"
    return [{"role":"system","content":system},{"role":"user","content":user}]


def build_wardrobe_outfit_messages(local_result: dict, payload: dict) -> list[dict]:
    scene_key = payload.get("scene", "campus")
    knowledge = get_scene_knowledge(scene_key)
    payload2 = {**payload, "sceneKnowledge": knowledge}
    schema = {"title":"8-18字标题","summary":"35-70字总结","keywords":["3-5个关键词"],"sceneName":"场景名称","seasonName":"季节名称","styleName":"风格名称","colorPreference":"颜色偏好","priorityName":"本次重点","currentOutfitSummary":"当前穿着总结","outfitGoal":"穿搭目标","suitabilityReason":"结合场景知识、当前穿着、已有衣橱的理由","outfitFormula":"衣橱优先搭配公式","colorPalette":["4-6个推荐色"],"useOwnedLook":{"name":"方案A","items":["已有衣服组合"],"why":"理由"},"tweakCurrentLook":{"name":"方案B","keep":["保留单品"],"change":["调整单品"],"why":"理由"},"pieces":{"top":"上装","bottom":"下装","outerwear":"外套","shoes":"鞋子","bag":"包袋","accessories":"配饰"},"shoppingSuggestions":[{"type":"建议补充类型","reason":"为什么"}],"avoidList":["结合知识库的避坑"],"arPreviewPlan":"预览展示方案","careNote":"健康审美提示"}
    system = "你是智塑 AI 衣橱穿搭顾问。必须优先使用用户已有衣服，并结合场景知识库生成具体搭配。不要评价身材，不使用显瘦/遮肉/缺陷等词，只推荐衣服类型，不推荐品牌价格。只返回合法 JSON。"
    user = "输入数据：" + json.dumps(payload2, ensure_ascii=False) + "\n本地兜底方案：" + json.dumps(local_result, ensure_ascii=False) + "\n请严格按 schema 返回：" + json.dumps(schema, ensure_ascii=False)
    return [{"role":"system","content":system},{"role":"user","content":user}]


@app.get("/api/scene-knowledge")
def scene_knowledge():
    return {"success": True, "items": SCENE_KNOWLEDGE}


@app.post("/api/profile")
async def save_profile(request: Request):
    body = await request.json()
    user_id = str(body.get("userId") or "anonymous")
    profile = str(body.get("profile") or "general")
    profile_name = get_profile_name(profile)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("REPLACE INTO profiles(user_id, profile, profile_name, updated_at) VALUES (?, ?, ?, ?)", (user_id, profile, profile_name, now))
        conn.commit()
    return {"success": True, "userId": user_id, "profile": profile, "profileName": profile_name, "updatedAt": now}


@app.get("/api/wardrobe-memory")
def get_wardrobe_memory(userId: str = "anonymous"):
    """Return the saved wardrobe memory for the current lightweight user."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT memory_json, updated_at FROM wardrobe_memory WHERE user_id=?", (userId,)).fetchone()
    if not row:
        return {"success": True, "exists": False, "memory": None}
    try:
        memory = json.loads(row["memory_json"] or "{}")
    except Exception:
        memory = {}
    return {"success": True, "exists": True, "memory": memory, "updatedAt": row["updated_at"]}


@app.post("/api/wardrobe-memory")
async def save_wardrobe_memory(request: Request):
    """Save wardrobe memory to SQLite.

    The mini program still keeps a local copy for offline use; this endpoint
    makes the feature ready for later account/cloud sync.
    """
    body = await request.json()
    user_id = str(body.get("userId") or "anonymous")
    memory = body.get("memory") or {}
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    # Keep only a compact, JSON-serializable object.
    safe_memory = {
        "version": memory.get("version", 1),
        "updatedAt": now,
        "profile": memory.get("profile", "general"),
        "selectedCount": memory.get("selectedCount", 0),
        "groups": memory.get("groups", []),
        "customCloset": memory.get("customCloset", ""),
    }
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "REPLACE INTO wardrobe_memory(user_id, memory_json, updated_at) VALUES (?, ?, ?)",
            (user_id, json.dumps(safe_memory, ensure_ascii=False), now),
        )
        conn.commit()
    return {"success": True, "message": "衣橱记忆已保存", "updatedAt": now, "selectedCount": safe_memory.get("selectedCount", 0)}


@app.post("/api/feedback")
async def save_feedback(request: Request):
    body = await request.json()
    user_id = str(body.get("userId") or "anonymous")
    module = str(body.get("module") or "makeup")
    result_id = str(body.get("resultId") or "")
    action = str(body.get("action") or "save")
    scene = str(body.get("scene") or "")
    style = str(body.get("style") or "")
    source = str(body.get("source") or "")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("INSERT INTO feedback(user_id,module,result_id,action,scene,style,source,created_at) VALUES (?,?,?,?,?,?,?,?)", (user_id,module,result_id,action,scene,style,source,now))
        conn.commit()
    return {"success": True, "message": "反馈已保存", "createdAt": now}


@app.get("/api/growth-report")
def growth_report(userId: str = "anonymous"):
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        profile = conn.execute("SELECT * FROM profiles WHERE user_id=?", (userId,)).fetchone()
        rows = conn.execute("SELECT module, action, scene, style, source, created_at FROM feedback WHERE user_id=? ORDER BY id DESC LIMIT 50", (userId,)).fetchall()
    scene_counts = {}
    style_counts = {}
    ai_count = 0
    for row in rows:
        if row["scene"]: scene_counts[row["scene"]] = scene_counts.get(row["scene"], 0) + 1
        if row["style"]: style_counts[row["style"]] = style_counts.get(row["style"], 0) + 1
        if "llm" in (row["source"] or "") or row["source"] in {"llm-text", "llm-wardrobe-text"}: ai_count += 1
    return {"success": True, "profile": dict(profile) if profile else None, "feedbackCount": len(rows), "aiCount": ai_count, "topScenes": sorted(scene_counts.items(), key=lambda x:x[1], reverse=True)[:5], "topStyles": sorted(style_counts.items(), key=lambda x:x[1], reverse=True)[:5], "recent": [dict(r) for r in rows[:10]]}


# ===== v10: optional vision model for makeup + optional MediaPipe pose hints =====

def get_image_data_url(content: bytes, filename: str = "image.jpg") -> str:
    import base64
    ext = Path(filename).suffix.lower().replace('.', '') or 'jpeg'
    if ext == 'jpg': ext = 'jpeg'
    return f"data:image/{ext};base64," + base64.b64encode(content).decode('utf-8')


async def call_makeup_vision(content: bytes, filename: str = "face.jpg") -> tuple[dict | None, dict]:
    config = get_vision_config()
    safe_config = {"provider": config["provider"], "model": config.get("visionModel", ""), "baseUrl": config["baseUrl"], "enabled": config["enabled"], "hasApiKey": config["hasApiKey"], "envExists": config["envExists"]}
    if not config["enabled"]:
        return None, {"used": False, "status": "not-configured", "message": "未配置视觉模型，妆造仍使用 OpenCV + 文本大模型。", "config": safe_config}
    schema = {"faceShape":"温和的面部轮廓参考，不使用缺陷化表达", "skinTone":"肤色/色调参考，不做绝对判断", "photoQuality":"照片清晰度、光线和是否适合分析", "featureFocus":["可作为妆容重点的区域，如眉眼、气色、唇色，不能评价颜值"], "makeupFocus":"本次妆造重点，结合场景和健康审美", "needRetake": False, "retakeTips":["如需重拍，给出友好建议"]}
    system = "你是智塑的妆造视觉分析助手。请只做照片质量、面部轮廓参考、色调参考和妆容重点建议，不评价颜值高低，不打分，不使用缺陷/问题等词。只返回合法 JSON。"
    user_text = "请根据图片返回妆造视觉参考。schema：" + json.dumps(schema, ensure_ascii=False)
    payload = {"model": config["visionModel"], "messages": [{"role":"system","content":system}, {"role":"user","content":[{"type":"text","text":user_text},{"type":"image_url","image_url":{"url":get_image_data_url(content, filename)}}]}], "temperature":0.2, "max_tokens":650}
    headers = {"Authorization": "Bearer " + config["apiKey"], "Content-Type": "application/json"}
    started = time.time()
    try:
        timeout = httpx.Timeout(config["timeout"], connect=8.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(config["baseUrl"] + "/chat/completions", headers=headers, json=payload)
        elapsed = int((time.time() - started) * 1000)
        if response.status_code >= 400:
            return None, {"used": True, "status": "http-error", "message": f"妆造视觉模型 HTTP 错误：{response.status_code}", "error": response.text[:1000], "durationMs": elapsed, "config": safe_config}
        data = response.json()
        content_text = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        parsed = extract_json_object(content_text)
        return parsed, {"used": True, "status": "success", "message": "视觉模型已返回妆造参考。", "durationMs": elapsed, "config": safe_config}
    except Exception as exc:
        elapsed = int((time.time() - started) * 1000)
        return None, {"used": True, "status": "exception", "message": "妆造视觉识别暂时失败，已继续使用基础检测。", "errorType": exc.__class__.__name__, "error": str(exc), "durationMs": elapsed, "config": safe_config}


def analyze_body_pose(content: bytes) -> dict:
    """Optional MediaPipe pose hint. It only describes capture quality/posture reference, not body judging."""
    try:
        import mediapipe as mp
        arr = np.frombuffer(content, dtype=np.uint8)
        image = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if image is None:
            return {"source": "decode-failed", "summary": "姿态参考暂未生成。", "landmarkCount": 0}
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        with mp.solutions.pose.Pose(static_image_mode=True, model_complexity=1, enable_segmentation=False, min_detection_confidence=0.45) as pose:
            result = pose.process(rgb)
        if not result.pose_landmarks:
            return {"source": "mediapipe", "summary": "未识别到完整人体关键点，请确认全身入镜。", "landmarkCount": 0, "needUserConfirm": True}
        landmarks = result.pose_landmarks.landmark
        visible = [lm for lm in landmarks if getattr(lm, 'visibility', 0) > 0.45]
        summary = "已识别到人体姿态关键点，可作为全身照入镜与站姿参考；系统不做身材评价。"
        return {"source": "mediapipe", "summary": summary, "landmarkCount": len(visible), "needUserConfirm": True}
    except ImportError:
        return {"source": "not-installed", "summary": "未安装 MediaPipe，当前仅使用全身照与手动确认流程。", "landmarkCount": 0, "needUserConfirm": True}
    except Exception as exc:
        return {"source": "exception", "summary": "姿态参考暂时不可用，请继续手动确认穿着。", "errorType": exc.__class__.__name__, "error": str(exc)[:200], "landmarkCount": 0, "needUserConfirm": True}


@app.get("/api/test-vision")
def test_vision_config():
    config = get_vision_config()
    return {"success": True, "enabled": config["enabled"], "visionModel": config.get("visionModel", ""), "hasApiKey": config["hasApiKey"], "envExists": config["envExists"], "message": "已配置视觉模型，将在妆造和穿搭上传图片时尝试调用。" if config["enabled"] else "未配置 VISION_MODEL，当前使用手动确认和本地检测。"}
