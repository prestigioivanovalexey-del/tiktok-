from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
import requests, subprocess, uuid, os, base64, shutil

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
    clips = []
    effects = [
        "zoompan=z='min(zoom+0.0015,1.2)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
        "zoompan=z='if(lte(zoom,1.0),1.2,max(1.001,zoom-0.0015))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
        "zoompan=z='1.12':x='if(lte(on,1),0,min(iw-iw/zoom,x+1.2))':y='ih/2-(ih/zoom/2)'",
        "zoompan=z='1.12':x='if(lte(on,1),iw-iw/zoom,max(0,x-1.2))':y='ih/2-(ih/zoom/2)'"
    ]
    for i, url in enumerate(imgs):
        img_p = f"{work}/img_{i}.png"
        clip_p = f"{work}/clip_{i}.mp4"
        with open(img_p, "wb") as f:
            f.write(requests.get(url).content)
        frames = int(part_dur * 24)
        eff = effects[i % len(effects)]
        vf = f"scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,{eff}:d={frames}:s=720x1280:fps=24"
        subprocess.run([
            "ffmpeg", "-y", "-threads", "1", "-loop", "1", "-i", img_p,
            "-vf", vf, "-t", str(part_dur), "-c:v", "libx264", "-preset", "ultrafast",
            "-pix_fmt", "yuv420p", clip_p
        ], check=True)
        os.remove(img_p)
        clips.append(clip_p)
    list_p = f"{work}/list.txt"
    with open(list_p, "w") as f:
        for c in clips:
            f.write(f"file '{c}'\n")
    merged_p = f"{work}/merged.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_p,
        "-c", "copy", merged_p
    ], check=True)
    out_p = f"{work}/final.mp4"
    style = "FontName=DejaVu Sans,FontSize=15,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Alignment=10,Bold=1"
    subprocess.run([
        "ffmpeg", "-y", "-threads", "1", "-i", merged_p, "-i", audio_path,
        "-vf", f"subtitles={srt_path}:force_style='{style}'",
        "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", out_p
    ], check=True)
    return FileResponse(out_p, media_type="video/mp4", filename="tiktok_story.mp4")
