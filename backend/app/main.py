"""
智塑后端服务（稳定开发版）

运行方式：
1. cd backend
2. python -m venv .venv
3. .venv\\Scripts\\activate
4. python -m pip install -r requirements.txt
5. uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
"""

from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

import cv2
import numpy as np
import requests
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

BASE_DIR = Path(__file__).resolve().parent.parent
APP_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
CASCADE_PATH = APP_DIR / "assets" / "haarcascade_frontalface_default.xml"

# 读取 backend/.env；没有 .env 时不会报错，自动走本地规则分析
load_dotenv(BASE_DIR / ".env")

APP_VERSION = "2026.05-stable"

app = FastAPI(title="Zhisu Face Makeup API", version=APP_VERSION)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root() -> Dict[str, Any]:
    return {
        "success": True,
        "name": "智塑 Zhisu API",
        "version": APP_VERSION,
        "docs": "/docs",
    }


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {
        "success": True,
        "status": "ok",
        "version": APP_VERSION,
        "cascadeExists": CASCADE_PATH.exists(),
        "uploadDir": str(UPLOAD_DIR),
    }


@app.get("/api/model-status")
def model_status() -> Dict[str, Any]:
    cfg = get_llm_config()
    return {
        "success": True,
        "version": APP_VERSION,
        "mode": "llm+local-fallback" if cfg["enabled"] else "local-only",
        "llmEnabled": cfg["enabled"],
        "provider": cfg["provider"],
        "model": cfg["model"],
        "baseUrlConfigured": bool(cfg["base_url"]),
        "hasApiKey": bool(cfg["api_key"]),
        "localFallback": True,
        "message": "已配置大模型 API，将优先使用 API；失败时自动回退本地规则。" if cfg["enabled"] else "未配置大模型 API，当前使用本地规则演示版。",
    }


@app.post("/api/analyze-face")
async def analyze_face(
    file: UploadFile = File(...),
    scene: str = Form("daily"),
) -> JSONResponse:
    try:
        content = await file.read()
        if not content:
            return JSONResponse({"success": False, "message": "未收到图片文件。"}, status_code=400)
        if len(content) > 20 * 1024 * 1024:
            return JSONResponse({"success": False, "message": "图片过大，请上传 20MB 以内的照片。"}, status_code=400)

        ext = safe_image_ext(file.filename)
        save_path = UPLOAD_DIR / f"{uuid.uuid4().hex}{ext}"
        save_path.write_bytes(content)

        result = analyze_pipeline(content=content, image_path=save_path, scene=scene)
        return JSONResponse(result)
    except Exception as exc:
        return JSONResponse(
            {
                "success": False,
                "message": f"分析失败：{exc}",
                "mode": "error",
            },
            status_code=500,
        )


def safe_image_ext(filename: Optional[str]) -> str:
    suffix = Path(filename or "image.jpg").suffix.lower()
    if suffix in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
        return suffix
    return ".jpg"


def analyze_pipeline(content: bytes, image_path: Path, scene: str) -> Dict[str, Any]:
    local_result = analyze_with_local_cv(content, image_path, scene)
    if not local_result.get("success"):
        return local_result

    cfg = get_llm_config()
    if not cfg["enabled"]:
        local_result["mode"] = "local-only"
        local_result["message"] = "分析完成（本地规则版，未配置大模型 API）"
        return local_result

    try:
        llm_json = enhance_with_llm(local_result, cfg, scene)
        merged = deep_merge(local_result, llm_json)
        merged["success"] = True
        merged["mode"] = "llm"
        merged["message"] = "分析完成（大模型增强版）"
        merged["modelInfo"] = {
            "provider": cfg["provider"],
            "model": cfg["model"],
        }
        return merged
    except Exception as exc:
        local_result["mode"] = "local-fallback"
        local_result["message"] = "分析完成（大模型调用失败，已自动回退本地规则）"
        local_result["fallbackReason"] = str(exc)
        return local_result


def get_llm_config() -> Dict[str, Any]:
    provider = os.getenv("LLM_PROVIDER", "custom").strip() or "custom"
    api_key = os.getenv("LLM_API_KEY", "").strip()
    model = os.getenv("LLM_MODEL", "").strip()
    base_url = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
    timeout_raw = os.getenv("LLM_TIMEOUT", "30").strip()
    try:
        timeout = int(timeout_raw)
    except ValueError:
        timeout = 30

    return {
        "enabled": bool(api_key and model and base_url),
        "provider": provider,
        "api_key": api_key,
        "model": model,
        "base_url": base_url,
        "timeout": timeout,
    }


def analyze_with_local_cv(content: bytes, image_path: Path, scene: str) -> Dict[str, Any]:
    image = cv2.imdecode(np.frombuffer(content, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("图片读取失败，请确认上传的是 jpg/png/webp 等常见图片格式。")

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    face_cascade = cv2.CascadeClassifier(str(CASCADE_PATH))
    if face_cascade.empty():
        raise RuntimeError(f"人脸模型加载失败：{CASCADE_PATH}")

    faces = face_cascade.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=5,
        minSize=(80, 80),
    )

    if len(faces) == 0:
        return {
            "success": False,
            "message": "未检测到清晰正脸，请重新上传单人、无遮挡、光线充足的正脸照片。",
            "mode": "local-only",
            "faceCount": 0,
        }

    if len(faces) > 1:
        return {
            "success": False,
            "message": "检测到多张人脸，请上传仅包含一人的照片。",
            "mode": "local-only",
            "faceCount": int(len(faces)),
        }

    x, y, w, h = map(int, faces[0])
    face_crop_gray = gray[y : y + h, x : x + w]
    face_crop_bgr = image[y : y + h, x : x + w]

    face_ratio = w / max(h, 1)
    brightness = float(np.mean(face_crop_gray))
    sharpness = float(cv2.Laplacian(face_crop_gray, cv2.CV_64F).var())
    bgr_mean = np.mean(face_crop_bgr.reshape(-1, 3), axis=0)

    face_shape = infer_face_shape(face_ratio)
    skin_tone = infer_skin_tone(brightness, bgr_mean)
    quality = infer_quality(sharpness, brightness)

    return {
        "success": True,
        "message": "分析完成（本地规则版）",
        "mode": "local-only",
        "faceCount": 1,
        "quality": quality,
        "faceShape": face_shape,
        "skinTone": skin_tone,
        "features": infer_features(face_shape),
        "makeupAdvice": generate_makeup_advice(face_shape, skin_tone, scene),
        "sceneAdvice": generate_scene_advice(face_shape, skin_tone),
        "tips": [
            "结果用于妆造风格参考，不代表医学或审美评价。",
            "建议使用光线充足、无遮挡、单人正脸照片以获得更稳定的结果。",
        ],
        "debug": {
            "imageFile": image_path.name,
            "faceBox": {"x": x, "y": y, "w": w, "h": h},
            "faceRatio": round(face_ratio, 3),
            "brightness": round(brightness, 2),
            "sharpness": round(sharpness, 2),
        },
    }


def enhance_with_llm(local_result: Dict[str, Any], cfg: Dict[str, Any], scene: str) -> Dict[str, Any]:
    url = f"{cfg['base_url']}/chat/completions"
    prompt = build_prompt(local_result, scene)
    payload = {
        "model": cfg["model"],
        "messages": [
            {
                "role": "system",
                "content": "你是智塑小程序的妆造分析助手。你必须只返回合法 JSON，不要输出 Markdown。",
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.4,
    }
    headers = {
        "Authorization": f"Bearer {cfg['api_key']}",
        "Content-Type": "application/json",
    }
    response = requests.post(url, headers=headers, json=payload, timeout=cfg["timeout"])
    if response.status_code >= 400:
        raise RuntimeError(f"LLM HTTP {response.status_code}: {response.text[:200]}")

    data = response.json()
    content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
    parsed = extract_json(content)
    validate_llm_result(parsed)
    return parsed


def build_prompt(local_result: Dict[str, Any], scene: str) -> str:
    safe_result = {k: v for k, v in local_result.items() if k != "debug"}
    return f"""
请基于下面的本地面部分析结果，为用户生成适合微信小程序展示的妆造建议。

场景：{scene}
本地分析结果：
{json.dumps(safe_result, ensure_ascii=False, indent=2)}

请严格返回 JSON 对象，字段如下：
{{
  "features": {{
    "eye": "眼部特征与妆造处理建议",
    "nose": "鼻部特征与修容建议",
    "lip": "唇部特征与唇妆建议"
  }},
  "makeupAdvice": {{
    "base": "底妆建议",
    "eyebrow": "眉形建议",
    "eyeMakeup": "眼妆建议",
    "lip": "唇妆建议",
    "blush": "腮红建议",
    "hairstyle": "发型/刘海建议"
  }},
  "sceneAdvice": {{
    "daily": "日常/校园建议",
    "date": "约会/聚会建议",
    "interview": "面试/汇报建议",
    "photo": "拍照/活动建议"
  }},
  "tips": ["提醒1", "提醒2"]
}}

要求：
1. 不要评价颜值，不使用冒犯性或绝对化表述。
2. 不要给医疗、美容整形、减肥等建议。
3. 语言自然、具体、适合普通用户理解。
4. 只能返回 JSON，不能包含 ```json 或其他 Markdown。
""".strip()


def extract_json(text: str) -> Dict[str, Any]:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
    cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("大模型未返回 JSON 对象")
        return json.loads(cleaned[start : end + 1])


def validate_llm_result(data: Dict[str, Any]) -> None:
    if not isinstance(data, dict):
        raise ValueError("大模型返回内容不是 JSON 对象")
    for key in ["features", "makeupAdvice", "sceneAdvice"]:
        if key in data and not isinstance(data[key], dict):
            raise ValueError(f"字段 {key} 格式错误")
    if "tips" in data and not isinstance(data["tips"], list):
        raise ValueError("字段 tips 格式错误")


def deep_merge(base: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    result = dict(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def infer_face_shape(face_ratio: float) -> str:
    if face_ratio >= 0.94:
        return "偏圆脸"
    if face_ratio >= 0.82:
        return "椭圆脸"
    return "偏长脸"


def infer_skin_tone(brightness: float, bgr_mean: np.ndarray) -> str:
    # OpenCV 通道顺序为 BGR。这里仅做演示级估计，不作为真实肤色测量。
    blue, green, red = [float(x) for x in bgr_mean]
    if brightness >= 170 and blue >= red * 0.95:
        return "偏白冷调"
    if red > blue * 1.08:
        return "自然偏暖调"
    if brightness >= 120:
        return "自然中性调"
    return "健康小麦调"


def infer_quality(sharpness: float, brightness: float) -> str:
    if sharpness < 35:
        return "一般：照片略模糊"
    if brightness < 70:
        return "一般：光线偏暗"
    if brightness > 220:
        return "一般：曝光偏亮"
    return "良好"


def infer_features(face_shape: str) -> Dict[str, str]:
    if "圆" in face_shape:
        return {
            "eye": "五官整体偏柔和，眼妆适合通过眼尾上扬增强轮廓感。",
            "nose": "鼻部可采用少量鼻影与山根高光，避免修容过重。",
            "lip": "适合有边界感但不过分锐利的唇形处理。",
        }
    if "长" in face_shape:
        return {
            "eye": "眼妆适合横向晕染，减少过强纵向拉伸。",
            "nose": "鼻部修容保持自然，重点提升面中柔和度。",
            "lip": "适合低饱和、柔雾质感唇妆，增强亲和力。",
        }
    return {
        "eye": "面部比例较均衡，眼妆可根据场景选择自然或轻微拉长。",
        "nose": "鼻部线条可用轻修容增强立体感。",
        "lip": "适合豆沙、奶茶、裸粉等日常友好色系。",
    }


def generate_makeup_advice(face_shape: str, skin_tone: str, scene: str) -> Dict[str, str]:
    advice = {
        "base": "建议选择轻薄清透底妆，重点提升肤色均匀度和干净感。",
        "eyebrow": "眉形保持自然，眉峰不要过重，增强亲和力。",
        "eyeMakeup": "使用大地色或低饱和棕色做浅层晕染，眼尾适度拉长。",
        "lip": "豆沙色、奶茶色、裸粉色较稳妥，适合日常和校园场景。",
        "blush": "腮红建议低饱和粉橘或豆沙色，少量多次叠加。",
        "hairstyle": "发型建议保持面部两侧自然修饰，突出清爽感。",
    }

    if "圆" in face_shape:
        advice["eyebrow"] = "眉峰可略微提高，增强纵向延伸感。"
        advice["eyeMakeup"] = "眼尾可轻微上扬，配合外眼角加深提升轮廓。"
        advice["blush"] = "腮红可从颧骨外侧向太阳穴方向轻扫，避免集中在面中。"
    elif "长" in face_shape:
        advice["eyebrow"] = "眉形可以略平，减少纵向拉伸感。"
        advice["eyeMakeup"] = "眼影适合横向晕染，卧蚕与下眼影可以增加面部平衡。"
        advice["blush"] = "腮红可横向铺开，增强面中饱满感。"

    if "暖" in skin_tone or "小麦" in skin_tone:
        advice["base"] = "底妆建议选择自然偏暖色号，避免过白导致假面感。"
        advice["lip"] = "奶茶色、橘棕调、枫叶色会更协调。"
    elif "冷" in skin_tone:
        advice["lip"] = "玫瑰豆沙、冷调裸粉、浆果色会更显气色。"

    if scene in {"interview", "work"}:
        advice["eyeMakeup"] = "眼妆保持干净克制，重点提升精神感，不建议过多亮片。"
        advice["lip"] = "建议选择低饱和豆沙或玫瑰色，显气色但不过分抢眼。"
    elif scene in {"date", "party"}:
        advice["eyeMakeup"] = "可以增加卧蚕提亮和眼尾层次，营造柔和氛围感。"
        advice["lip"] = "可选择水光豆沙、蜜桃或奶茶色，提升亲和力。"
    elif scene in {"photo", "activity"}:
        advice["base"] = "底妆可适度提高遮瑕和定妆强度，保证镜头下的完整度。"
        advice["hairstyle"] = "建议保留面部两侧修饰发丝，配合高光提升立体度。"

    return advice


def generate_scene_advice(face_shape: str, skin_tone: str) -> Dict[str, str]:
    return {
        "daily": "日常建议以清透、低负担、快速完成为主，突出干净气色。",
        "date": "约会场景适合柔和眼妆和低饱和唇色，增强氛围感。",
        "interview": "面试或汇报场景建议弱化攻击性，突出精神、可信赖与清爽感。",
        "photo": "拍照或活动场景可适当加强修容、高光和眼尾层次，让镜头表现更稳定。",
    }
