# ddddocr

独立的 ddddocr 验证码识别 HTTP 服务，适合直接部署到 Vercel。服务只接收图片并返回识别文字，不保存图片、不保存账号密码。

## 一键部署

1. 把本仓库导入 Vercel。
2. Vercel 使用项目根目录的 `api/index.py` 和 `requirements.txt` 自动构建。
3. 部署完成后打开首页，首页会显示当前服务地址和调用示例。

不需要配置环境变量。若要限制调用方，请在 Vercel 前面增加自己的鉴权层；本服务本身不记录或校验业务账号。

## API

### 健康检查

```bash
curl https://你的域名.vercel.app/health
```

返回：

```json
{"ok": true, "service": "ddddocr"}
```

### 识别验证码

`POST /ocr` 支持表单和 JSON 两种请求。`image` 是图片的 Base64 字符串，也可以带 `data:image/png;base64,` 前缀。

表单调用：

```bash
IMAGE_BASE64="$(base64 -w 0 captcha.png)"
curl -X POST https://你的域名.vercel.app/ocr \
  -F "image=${IMAGE_BASE64}"
```

JSON 调用：

```bash
curl -X POST https://你的域名.vercel.app/ocr \
  -H 'content-type: application/json' \
  -d '{"image":"<Base64 图片>"}'
```

成功返回：

```json
{"code": 200, "data": "abcd", "message": "ok"}
```

参数错误返回 HTTP 400；识别失败返回 HTTP 500，响应仍包含 `code`、`data` 和 `message` 字段。

## 接入 easy-qfnu-skill

在主项目中把 Vercel 域名设置为 `QFNU_OCR_URL`，不要在主项目安装 ddddocr：

```bash
export QFNU_OCR_URL="https://你的域名.vercel.app"
python3 scripts/qfnu jwxt login --username <学号> --password <密码>
```

也可以只在一次命令中传入 `--ocr-url`。模型能够直接读验证码时，优先使用 `jwxt captcha` 和 `jwxt login --captcha`，这样可以跳过 OCR 服务。

## 本地运行

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python api/index.py --host 127.0.0.1 --port 5000
```

本地服务地址为 `http://127.0.0.1:5000`。

## 限制

- 单张图片解码后最大 2 MiB。
- 识别结果只在当前请求中返回，服务不会把图片写入磁盘。
- ddddocr 需要加载模型，Vercel 冷启动时第一次请求可能较慢。
