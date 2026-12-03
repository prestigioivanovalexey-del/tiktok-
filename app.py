from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
import requests, subprocess, uuid, os, base64

app = FastAPI()

def make_srt(text, total_dur, srt_path):
    words = text.split()
    chunks = [" ".join(words[i:i+3]) for i in range(0, len(words), 3)]
    if not chunks:
        chunks = ["..."]
    step = total_dur / len(chunks)
    def fmt(t):
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = int(t % 60)
        ms = int((t - int(t)) * 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
    with open(srt_path, "w", encoding="utf-8") as f:
        for idx, ch in enumerate(chunks):
            f.write(f"{idx+1}\n{fmt(idx*step)} --> {fmt((idx+1)*step)}\n{ch}\n\n")

@app.post("/render")
async def render(req: Request):
    data = await req.json()
    uid = str(uuid.uuid4())[:8]
    work = f"/tmp/{uid}"
    os.makedirs(work, exist_ok=True)
    audio_path = f"{work}/audio.mp3"
    with open(audio_path, "wb") as f:
        f.write(base64.b64decode(data["audio_base64"]))
    dur = float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", audio_path
    ]).decode().strip())
    srt_path = f"{work}/subs.srt"
    make_srt(data.get("voiceover", ""), dur, srt_path)
    imgs = data.get("images") or data.get("videos")
    part_dur = dur / len(imgs)
    list_p = f"{work}/list.txt"
    with open(list_p, "w") as f:
        for i, url in enumerate(imgs):
            img_p = f"{work}/img_{i}.png"
            with open(img_p, "wb") as img_f:
                img_f.write(requests.get(url).content)
            f.write(f"file '{img_p}'\nduration {part_dur}\n")
        f.write(f"file '{work}/img_{len(imgs)-1}.png'\n")
    out_p = f"{work}/final.mp4"
    style = "FontName=DejaVu Sans,FontSize=15,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Alignment=10,Bold=1"
    vf = f"scale=540:960:force_original_aspect_ratio=increase,crop=540:960,subtitles={srt_path}:force_style='{style}'"
    subprocess.run([
        "ffmpeg", "-y", "-threads", "1", "-f", "concat", "-safe", "0", "-i", list_p,
        "-i", audio_path, "-vf", vf, "-r", "24", "-c:v", "mpeg4", "-q:v", "4",
        "-c:a", "aac", "-pix_fmt", "yuv420p", "-shortest", out_p
    ], check=True)
    return FileResponse(out_p, media_type="video/mp4", filename="tiktok_story.mp4")
