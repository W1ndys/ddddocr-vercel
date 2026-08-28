"""Vercel-compatible ddddocr HTTP service."""

from __future__ import annotations

import argparse
import base64
import binascii
import sys
from typing import Protocol, cast

from flask import Flask, Response, jsonify, request

MAX_IMAGE_BYTES = 2 * 1024 * 1024
_OCR_ENGINE: OcrEngine | None = None
app = Flask(__name__)


class OcrEngine(Protocol):
    """ddddocr 引擎需要提供的最小接口。"""

    def classification(self, image: bytes) -> str:
        """作用：识别图片文字。参数：图片字节。返回：识别出的文字。注意：具体实现由 ddddocr 提供。"""


def get_ocr() -> OcrEngine:
    """作用：按需创建 OCR 引擎。参数：无。返回：可复用的识别引擎。注意：首次调用会加载模型。"""
    global _OCR_ENGINE
    # 已经加载过模型时直接复用，避免每个请求都产生冷启动开销。
    if _OCR_ENGINE is not None:
        return _OCR_ENGINE
    import ddddocr

    _OCR_ENGINE = cast(OcrEngine, ddddocr.DdddOcr(show_ad=False))
    return _OCR_ENGINE


def decode_image(raw: str | None) -> bytes:
    """作用：解码请求中的 Base64 图片。参数：Base64 字符串。返回：图片字节。注意：限制大小并拒绝损坏数据。"""
    text = (raw or "").strip()
    # 没有图片时无法识别，继续解码只会得到误导性的空结果。
    if not text:
        raise ValueError("image is empty")
    # 兼容浏览器直接上传的 data URL，同时保留普通 Base64 请求。
    if text.lower().startswith("data:"):
        comma = text.find(",")
        # 没有逗号就不是完整 data URL，继续切片会把头部当作图片数据。
        if comma < 0:
            raise ValueError("invalid data URL")
        text = text[comma + 1 :]
    text = "".join(text.split())
    try:
        image = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("invalid base64 image") from exc
    # 空图片没有识别价值，应该明确告诉调用方修正输入。
    if not image:
        raise ValueError("decoded image is empty")
    # 限制单次内存占用，避免公开接口被大文件拖垮。
    if len(image) > MAX_IMAGE_BYTES:
        raise ValueError("image is too large")
    return image


def error_response(message: str, status: int) -> tuple[Response, int]:
    """作用：生成统一错误响应。参数：提示文字和 HTTP 状态码。返回：JSON 响应及状态码。注意：不返回底层异常详情。"""
    return jsonify({"code": status, "data": "", "message": message}), status


def home() -> Response:
    """作用：展示服务首页和调用方法。参数：无。返回：HTML 响应。注意：不展示任何密钥或请求内容。"""
    base_url = request.url_root.rstrip("/")
    body = f"""<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>ddddocr API</title></head>
<body>
<h1>ddddocr API</h1>
<p>验证码识别服务，当前地址：<code>{base_url}</code></p>
<h2>健康检查</h2>
<pre>curl {base_url}/health</pre>
<h2>识别图片</h2>
<pre>curl -X POST {base_url}/ocr \\
  -H 'content-type: application/json' \\
  -d '{{"image":"&lt;Base64 图片&gt;"}}'</pre>
<p>也支持表单字段 <code>image</code>。服务不会保存图片。</p>
</body>
</html>"""
    return Response(body, mimetype="text/html")


def health() -> Response:
    """作用：报告服务存活状态。参数：无。返回：JSON 健康结果。注意：不提前加载 OCR 模型。"""
    return jsonify({"ok": True, "service": "ddddocr"})


def read_image_value() -> str | None:
    """作用：读取表单或 JSON 中的图片字段。参数：无。返回：图片 Base64 或空值。注意：只接受字符串字段。"""
    form_value = request.form.get("image")
    # 表单有值时优先使用，避免同时提交两份图片造成歧义。
    if form_value:
        return form_value
    # 没有表单值时再读取 JSON，兼容服务间调用。
    if not request.is_json:
        return None
    payload = request.get_json(silent=True)
    # JSON 不是对象时没有可读取的 image 字段，继续处理只会触发异常。
    if not isinstance(payload, dict):
        return None
    image_value = payload.get("image")
    # 非字符串值不能安全地当作 Base64，交给调用方修正请求格式。
    if not isinstance(image_value, str):
        return None
    return image_value


def ocr_endpoint() -> tuple[Response, int] | Response:
    """作用：识别验证码图片。参数：POST 表单或 JSON 的 image。返回：识别结果 JSON。注意：图片不会写入磁盘。"""
    image_value = read_image_value()
    # 缺字段时直接返回 400，避免把空值交给模型造成无意义调用。
    if not image_value:
        return error_response("missing field: image", 400)
    try:
        image = decode_image(image_value)
    except ValueError as exc:
        return error_response(str(exc), 400)
    try:
        text = get_ocr().classification(image).strip()
    except (ImportError, OSError, RuntimeError, TypeError, ValueError):
        # 不把模型堆栈返回给公网，避免泄露依赖和运行环境细节。
        return error_response("ocr failed", 500)
    # 模型没有返回文字时按失败处理，调用方才能决定是否重试验证码。
    if not text:
        return error_response("ocr returned empty text", 500)
    return jsonify({"code": 200, "data": text, "message": "ok"})


def main(argv: list[str] | None = None) -> int:
    """作用：在本地启动服务。参数：可选命令行参数。返回：进程退出码。注意：Vercel 部署不会调用此函数。"""
    parser = argparse.ArgumentParser(description="ddddocr captcha service")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args(argv)
    try:
        get_ocr()
    except (ImportError, OSError, RuntimeError, TypeError, ValueError):
        # 启动时加载失败应立刻退出，避免服务启动后才返回大量 500。
        sys.stderr.write("failed to load ddddocr; check requirements.txt\n")
        return 1
    app.run(host=args.host, port=args.port, debug=False, use_reloader=False)
    return 0


app.add_url_rule("/", endpoint="home", view_func=home, methods=["GET"])
app.add_url_rule("/health", endpoint="health", view_func=health, methods=["GET"])
app.add_url_rule("/ocr", endpoint="ocr", view_func=ocr_endpoint, methods=["POST"])


if __name__ == "__main__":
    sys.exit(main())
