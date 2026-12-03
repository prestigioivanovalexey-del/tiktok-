from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
import requests, subprocess, uuid, os, base64, re

app = FastAPI()

def make_ass(text, total_dur, ass_path):
# Убираем точки, запятые и прочие знаки препинания для чистых TikTok-титров
clean_text = re.sub(r'[.,!?;:«»"()—-]', ' ', text)
words = clean_text.split()
chunks = [words[i:i+3] for i in range(0, len(words), 3)]
if not chunks:
chunks = [["..."]]

# Небольшой запас 0.96, чтобы титры не отставали от голоса к концу ролика
effective_dur = total_dur * 0.96
step = effective_dur / len(chunks)

def fmt(t):
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = int(t % 60)
    cs = int((t - int(t)) * 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

# Alignment=2 (внизу по центру), MarginV=165 (над интерфейсом TikTok)
header = """[Script Info]
ScriptType: v4.00+
PlayResX: 540
PlayResY: 960

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,42,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,1,2,30,30,165,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
with open(ass_path, "w", encoding="utf-8") as f:
f.write(header)
for idx, ch in enumerate(chunks):
chunk_start = idx * step
word_step = step / len(ch)
for w_i in range(len(ch)):
t1 = fmt(chunk_start + w_i * word_step)
t2 = fmt(chunk_start + (w_i + 1) * word_step)
styled_words = []
for j, w in enumerate(ch):
if j == w_i:
styled_words.append(r"{\c&H00D7FF&}" + w + r"{\c&HFFFFFF&}")
else:
styled_words.append(w)
line = " ".join(styled_words)
f.write(f"Dialogue: 0,{t1},{t2},Default,,0,0,0,,{line}\n")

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

ass_path = f"{work}/subs.ass"
make_ass(data.get("voiceover", ""), dur, ass_path)

imgs = data.get("images") or data.get("videos")
part_dur = dur / len(imgs)
frames_per_clip = max(1, int(round(part_dur * 24)))
list_p = f"{work}/list.txt"

with open(list_p, "w") as lf:
    for i, url in enumerate(imgs):
        img_p = f"{work}/img_{i}.png"
        clip_p = f"{work}/clip_{i}.mp4"
        with open(img_p, "wb") as img_f:
            img_f.write(requests.get(url).content)

        if i % 2 == 0:
            zp = f"zoompan=z='min(zoom+0.0014,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames_per_clip}:s=540x960:fps=24"
        else:
            zp = f"zoompan=z='if(lte(zoom,1.0),1.12,max(1.001,zoom-0.0014))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames_per_clip}:s=540x960:fps=24"

        vf_clip = f"scale=540:960:force_original_aspect_ratio=increase,crop=540:960,{zp},format=yuv420p"
        subprocess.run([
            "ffmpeg", "-y", "-threads", "1", "-i", img_p,
            "-vf", vf_clip, "-c:v", "libx264", "-preset", "ultrafast",
            "-crf", "26", "-t", str(part_dur), clip_p
        ], check=True)
        lf.write(f"file '{clip_p}'\n")

merged_p = f"{work}/merged.mp4"
subprocess.run([
    "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_p,
    "-c", "copy", merged_p
], check=True)

out_p = f"{work}/final.mp4"
subprocess.run([
    "ffmpeg", "-y", "-threads", "1", "-i", merged_p, "-i", audio_path,
    "-vf", f"ass={ass_path}", "-c:v", "libx264", "-preset", "ultrafast",
    "-crf", "25", "-c:a", "aac", "-b:a", "128k", "-pix_fmt", "yuv420p",
    "-shortest", out_p
], check=True)

return FileResponse(out_p, media_type="video/mp4", filename="tiktok_story.mp4")
