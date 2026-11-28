#!/usr/bin/env python
"""PreToolUse(Read) 画像・PDF ガード (secure policy)。
3 段で検査し、どれか 1 つでも疑わしければ deny。ツール不在・エラーも deny (fail-closed)。
  1. OCR (tesseract jpn+eng) → secret-guard scan で氏名・生年月日・患者番号・秘密情報を検査
  2. 顔検出 (YuNet, OpenCV) → 顔が 1 つでもあれば deny
  3. Vision LLM (Ollama moondream) → 人物・身分証・医療文書・手書き個人情報の有無を Yes/No
"""
import base64, json, os, subprocess, sys, tempfile, urllib.request

IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".jp2", ".avif"}
PDF_EXT = {".pdf"}
HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.environ.get("SECURE_YUNET_MODEL", os.path.join(HERE, "..", "models", "face_detection_yunet_2023mar.onnx"))
SG = os.path.expanduser("~/.claude/hooks/secret-guard.mjs")
OLLAMA = os.environ.get("SECURE_VLM_URL", "http://127.0.0.1:11434/api/generate")
VLM_MODEL = os.environ.get("SECURE_VLM_MODEL", "qwen2.5vl:3b")
VLM_REQUIRED = os.environ.get("SECURE_VLM_REQUIRED", "0") == "1"
MAX_BYTES = 25 * 1024 * 1024
MAX_PAGES = 20
FACE_SCORE = float(os.environ.get("SECURE_FACE_SCORE", "0.6"))


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": f"[SECURE POLICY/image] {reason}"}}, ensure_ascii=False))
    sys.exit(0)


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120, **kw)


def to_png_pages(path, tmp):
    """PDF / HEIC 等を PNG に展開して一覧を返す"""
    ext = os.path.splitext(path)[1].lower()
    if ext in PDF_EXT:
        r = run(["pdftoppm", "-r", "110", "-png", "-l", str(MAX_PAGES), path, os.path.join(tmp, "p")])
        if r.returncode != 0:
            raise RuntimeError(f"pdftoppm 失敗: {r.stderr.strip()[:120]}")
        pages = sorted(os.path.join(tmp, f) for f in os.listdir(tmp) if f.startswith("p") and f.endswith(".png"))
        if not pages:
            raise RuntimeError("PDF からページ画像を取り出せない")
        return pages
    if ext in {".heic", ".heif", ".avif", ".jp2", ".webp", ".gif", ".tif", ".tiff", ".bmp"}:
        out = os.path.join(tmp, "conv.png")
        r = run(["sips", "-s", "format", "png", path, "--out", out])
        if r.returncode != 0 or not os.path.exists(out):
            raise RuntimeError(f"画像変換失敗 ({ext})")
        return [out]
    return [path]


def ocr_text(pages, path):
    texts = []
    ext = os.path.splitext(path)[1].lower()
    if ext in PDF_EXT:
        r = run(["pdftotext", "-layout", "-l", str(MAX_PAGES), path, "-"])
        if r.returncode == 0:
            texts.append(r.stdout)
    for p in pages:
        r = run(["tesseract", p, "-", "-l", "jpn+eng", "--psm", "3"])
        if r.returncode != 0:
            raise RuntimeError(f"tesseract 失敗: {r.stderr.strip()[:120]}")
        texts.append(r.stdout)
    return "\n".join(texts)


def scan_text(text):
    if not text.strip():
        return {}
    r = run(["node", SG, "scan", "-"], input=text)
    if r.returncode != 0:
        raise RuntimeError(f"secret-guard scan 失敗: {r.stderr.strip()[:160]}")
    try:
        counts = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        raise RuntimeError(f"secret-guard scan の出力を解釈できない: {r.stdout[:80]}")
    return {k: v for k, v in counts.items() if isinstance(v, int) and v > 0}


def count_faces(pages):
    import cv2
    if not os.path.exists(MODEL):
        raise RuntimeError(f"YuNet モデルが無い: {MODEL}")
    total = 0
    for p in pages:
        img = cv2.imread(p)
        if img is None:
            raise RuntimeError(f"画像を読めない: {os.path.basename(p)}")
        h, w = img.shape[:2]
        scale = min(1.0, 1600.0 / max(h, w))
        if scale < 1.0:
            img = cv2.resize(img, (int(w * scale), int(h * scale)))
            h, w = img.shape[:2]
        det = cv2.FaceDetectorYN_create(MODEL, "", (w, h), FACE_SCORE, 0.3, 5000)
        _, faces = det.detect(img)
        total += 0 if faces is None else len(faces)
    return total


def vlm_flag(pages):
    """Ollama vision model (qwen2.5vl) に Yes/No を聞く。到達不能なら None (required でなければスキップ)"""
    q = ("Does this image contain any of the following: a human face or person, an ID card, insurance card, "
         "medical record, patient chart, prescription, handwritten personal information, or text that includes a "
         "person's name, birth date, address, phone number or ID number? Answer only yes or no.")
    hits = []
    for p in pages[:5]:
        with open(p, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        body = json.dumps({"model": VLM_MODEL, "messages": [{"role": "user", "content": q, "images": [b64]}],
                           "stream": False, "options": {"temperature": 0, "num_predict": 5}}).encode()
        req = urllib.request.Request(OLLAMA.replace("/api/generate", "/api/chat"), data=body, headers={"content-type": "application/json"})
        try:
            ans = json.load(urllib.request.urlopen(req, timeout=120)).get("message", {}).get("content", "").strip().lower()
        except Exception as e:
            if VLM_REQUIRED:
                raise RuntimeError(f"vision LLM に到達できない ({e})")
            sys.stderr.write(f"[SECURE POLICY/image] vision LLM スキップ ({e})\n")
            return None
        hits.append(ans.startswith("yes"))
    return any(hits)


def main():
    inp = json.load(sys.stdin)
    if inp.get("tool_name") != "Read":
        return
    path = (inp.get("tool_input") or {}).get("file_path") or ""
    ext = os.path.splitext(path)[1].lower()
    if ext not in IMG_EXT | PDF_EXT:
        return
    name = os.path.basename(path)
    if not os.path.exists(path):
        return
    if os.path.getsize(path) > MAX_BYTES:
        deny(f"{name}: {MAX_BYTES // 1024 // 1024}MB 超の画像/PDF は検査できないため読めません")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            pages = to_png_pages(path, tmp)
            problems = []
            counts = scan_text(ocr_text(pages, path))
            if counts:
                problems.append("OCR で個人情報/秘密情報: " + ", ".join(f"{k}×{v}" for k, v in counts.items()))
            faces = count_faces(pages)
            if faces:
                problems.append(f"顔を {faces} 件検出")
            v = vlm_flag(pages)
            if v:
                problems.append("vision LLM が人物/身分証/医療文書/個人情報と判定")
            if problems:
                deny(f"{name} は個人情報を含む可能性があるため読めません（{'; '.join(problems)}）。"
                     "画像は API に送られると復元できないため、必要な情報はユーザーがテキストで（マスク済みで）渡してください。")
    except Exception as e:
        deny(f"{name} の検査に失敗したため読めません（{e}）。検査ツール (tesseract / opencv / pdftoppm) を確認してください。")


if __name__ == "__main__":
    main()
