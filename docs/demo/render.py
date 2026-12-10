"""Render the competition replay from recorded canvases, human-authored captions and local TTS."""
import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FPS = 24
SAMPLE_RATE = 22050
SIZE = (1280, 720)
PAPER, INK, MUTED = "#F6F4EB", "#172721", "#4A5D54"
RULE, GREEN, DARK = "#C5CFC3", "#1D6144", "#162922"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def check_images():
    proof = read_json(HERE / "frames/capture.json")
    records = [frame["image"] for frame in proof["caseB"]["frames"]] + [proof["caseC"]["image"]]
    mcu = ROOT / "tests/cases/mcu-2l"
    report = read_json(mcu / "run.json")
    replay = read_json(HERE / "eco-timing/events.json")
    for directory, record in [(HERE / "frames", r) for r in records] + [
        (HERE / "eco-timing", replay["before"]), (HERE / "eco-timing", replay["after"]),
        (mcu, report["beforeImage"]), (mcu, report["afterImage"])
    ]:
        path = directory / record["file"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
            raise ValueError(f"Archived canvas differs from its report: {path}")


def select_font(explicit, bold=False):
    if explicit:
        return str(explicit)
    candidates = [
        Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / ("msyhbd.ttc" if bold else "msyh.ttc"),
        Path("/usr/share/fonts/opentype/noto") / ("NotoSansCJK-Bold.ttc" if bold else "NotoSansCJK-Regular.ttc"),
        Path("/System/Library/Fonts/PingFang.ttc"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    raise ValueError("Set --font and optionally --bold-font to a Simplified Chinese TrueType/OpenType font")


class Canvas:
    def __init__(self, font, bold_font):
        self.image = Image.new("RGB", SIZE, PAPER)
        self.draw = ImageDraw.Draw(self.image)
        self.fonts = (font, bold_font)

    @lru_cache(maxsize=64)
    def font(self, size, bold):
        return ImageFont.truetype(self.fonts[bold], size)

    def text(self, xy, value, size, color=INK, bold=False, width=None):
        font = self.font(size, bold)
        if width:
            while font.getlength(value) > width and size > 14:
                size -= 1
                font = self.font(size, bold)
            if font.getlength(value) > width:
                raise ValueError(f"Text exceeds its column: {value}")
        self.draw.text(xy, value, font=font, fill=color, anchor="lt")

    def caption(self, sentence):
        self.draw.rectangle((0, 595, SIZE[0], SIZE[1]), fill=DARK)
        self.text((46, 615), "解说", 18, "#A4CBA8", True)
        for size in range(27, 19, -1):
            font = self.font(size, False)
            lines, line = [], ""
            for char in sentence:
                if line and font.getlength(line + char) > 1117:
                    lines.append(line)
                    line = ""
                line += char
            lines.append(line)
            if len(lines) <= 2:
                break
        else:
            raise ValueError(f"Caption is too long: {sentence}")
        for index, line in enumerate(lines):
            self.text((108, 617 + index * 39), line, size, "#FBFAF1")

    def render(self, scene, sentence, event_ms=None):
        self.draw.line((44, 58, 1236, 58), fill=RULE, width=1)
        self.text((44, 21), "ChatElectra", 26, GREEN, True)
        self.text((204, 26), "／   " + scene["section"], 20, MUTED)
        self.text((937, 26), "嘉立创 EDA 专业版    /    工程回放", 18, MUTED, width=301)
        self.text((43, 81), scene["title"], 43, INK, True, width=1190)

        if scene.get("replay"):
            self.replay(event_ms)
        elif "image" in scene:
            self.image_and_facts(scene)
        else:
            self.table(scene)

        self.text((45, 558), "证据", 16, GREEN, True)
        self.text((98, 558), scene["source"], 17, MUTED, width=1136)
        self.caption(sentence)
        return self.image

    def image_and_facts(self, scene):
        # Preserve the captured editor's complete region and aspect ratio.
        self.canvas_picture(ROOT / scene["image"])
        self.text((693, 160), scene["imageLabel"], 20, GREEN, True, width=540)
        for index, (label, value) in enumerate(scene["facts"]):
            top = 214 + index * 104
            self.draw.line((693, top - 13, 1236, top - 13), fill=RULE, width=1)
            self.text((693, top + 2), label, 18, MUTED)
            self.text((692, top + 34), value, 28, INK, True, width=544)

    def canvas_picture(self, path):
        self.draw.rectangle((44, 150, 655, 541), fill="#090B0A")
        with Image.open(path) as screenshot:
            picture = ImageOps.contain(screenshot.convert("RGB"), (611, 391), method=Image.Resampling.LANCZOS)
        self.image.paste(picture, (44 + (611 - picture.width) // 2, 150 + (391 - picture.height) // 2))

    def replay(self, event_ms):
        proof, entries = event_timeline()
        visible = [row for row in entries if row[0] <= event_ms]
        saved = any(method == "applyEcoRouteCopy" for _, method, _ in visible)
        picture = proof["after" if saved else "before"]["file"]
        self.canvas_picture(HERE/"eco-timing"/picture)
        self.text((693, 158), "MCP 实测用时  ·  1× 回放", 23, GREEN, True)
        self.text((693, 200), "已绑定中间板   " + proof["placementBoardId"], 19, MUTED)
        for index, (ms, method, detail) in enumerate(visible):
            y = 245 + index * 56
            self.draw.line((693, y-11, 1236, y-11), fill=RULE)
            self.text((693, y), f"{ms/1000:05.2f} s", 20, GREEN, True)
            self.text((794, y), method + "   " + detail, 22, INK, width=441)

    def table(self, scene):
        left, split, right = 44, 427, 1236
        self.draw.rectangle((left, 150, right, 201), fill=GREEN)
        for x, label, width in zip((left+20, split+18), scene["table"], (356, 780)):
            self.text((x, 164), label, 23, "#FFFFFF", True, width=width)
        for index, (key, value) in enumerate(scene["rows"]):
            y = 201 + index * 83
            if index % 2 == 0:
                self.draw.rectangle((left, y, right, y + 82), fill="#E9EEE4")
            self.draw.line((left, y+82, right, y+82), fill=RULE)
            self.text((left+20, y+26), key, 26, INK, True, width=355)
            self.text((split+18, y+27), value, 24, INK, width=770)


def run_ffmpeg(*args, cwd=None):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True, cwd=cwd)


def timecode(frames):
    millis = round(frames * 1000 / FPS)
    minutes, millis = divmod(millis, 60000)
    hours, minutes = divmod(minutes, 60)
    seconds, millis = divmod(millis, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"


@lru_cache
def event_timeline():
    proof = read_json(HERE / "eco-timing/events.json")
    entries = []
    for event in proof["events"]:
        if event["phase"] != "return":
            continue
        name = event["method"]
        if name == "previewEcoRoute":
            detail = f"可替换 {event['oldLines']} 条旧线"
        elif name == "applyEcoRouteCopy":
            assert event["saved"] and event["copyId"] == proof["savedBoardId"]
            detail = "副本已保存" if not any(row[1] == name for row in entries) else "重试返回同一副本"
        elif name == "readInterface" and event["boardId"] == proof["savedBoardId"]:
            detail = f"重开后飞线 {sum(event['ratlines'].values())} 根"
        elif name == "runDrc":
            detail = f"整板 {event['totalCount']} 项违规"
        else:
            continue
        entries.append((event["t"], name, detail))
    return proof, entries


def get_pcm(temp, index, sentence, silent):
    if silent:
        return bytes(int(max(3.0, len(sentence) / 5.8) * SAMPLE_RATE) * 2)
    with wave.open(str(temp / f"speech-{index:02}.wav"), "rb") as clip:
        if (clip.getnchannels(), clip.getsampwidth(), clip.getframerate()) != (1, 2, SAMPLE_RATE):
            raise ValueError("Narration must be mono 16-bit PCM at 22050 Hz")
        return clip.readframes(clip.getnframes())


def render(out, scenes, font, bold_font, rate, silent):
    check_images()
    out.mkdir(parents=True, exist_ok=True)
    video = out / "ChatElectra-demo.mp4"
    subtitles = out / "ChatElectra-demo.zh-CN.srt"
    with tempfile.TemporaryDirectory(prefix="chatelectra-video-") as workspace:
        temp = Path(workspace)
        if not silent:
            if sys.platform != "win32":
                raise ValueError("Use --silent on systems without Windows Desktop SAPI")
            subprocess.run([
                "powershell", "-NoProfile", "-File", str(HERE/"tts.ps1"),
                "-Storyboard", str(HERE/"storyboard.json"), "-OutputDirectory", str(temp), "-Rate", str(rate),
            ], check=True)
        concat = ["ffconcat version 1.0"]
        chapters = [";FFMETADATA1", "title=ChatElectra | 嘉立创 EDA 工程回放", "comment=#嘉立创EDA AI生态热身赛"]
        srt = []
        frame = index = 0
        with wave.open(str(temp/"narration.wav"), "wb") as soundtrack:
            soundtrack.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
            for scene in scenes:
                start = frame
                for position, sentence in enumerate(scene["speech"]):
                    pcm = get_pcm(temp, index, sentence, silent)
                    pause = 0.6 if position + 1 == len(scene["speech"]) else 0.15
                    length = math.ceil((len(pcm)/(2*SAMPLE_RATE) + pause) * FPS)
                    end = frame + length
                    # Round absolute sample positions so chapter padding cannot drift vs. frame times.
                    sample_count = round(end * SAMPLE_RATE/FPS) - round(frame * SAMPLE_RATE/FPS)
                    soundtrack.writeframesraw(pcm + bytes(sample_count * 2 - len(pcm)))
                    cuts = [frame, end]
                    if scene.get("replay"):
                        for ms, _, _ in event_timeline()[1]:
                            moment = start + math.ceil(ms * FPS / 1000)
                            if frame < moment < end:
                                cuts.append(moment)
                    cuts = sorted(set(cuts))
                    for step, (first, last) in enumerate(zip(cuts, cuts[1:])):
                        name = f"frame-{index:02}-{step}.png"
                        elapsed = (first-start)*1000/FPS
                        Canvas(font, bold_font).render(scene, sentence, elapsed).save(temp/name)
                        concat.extend([f"file '{name}'", f"duration {(last-first)/FPS:.7f}"])
                    srt.extend([str(index+1), f"{timecode(frame)} --> {timecode(end)}", sentence, ""])
                    frame, index = end, index+1
                chapters.extend(["[CHAPTER]", f"TIMEBASE=1/{FPS}", f"START={start}", f"END={frame}",
                                 f"title={scene['title']}"])
                print(f"{timecode(start)}  {scene['title']}", flush=True)
        concat.append(f"file '{name}'")
        (temp/"frames.txt").write_text("\n".join(concat)+"\n", encoding="utf-8")
        (temp/"chapters.txt").write_text("\n".join(chapters)+"\n", encoding="utf-8")
        run_ffmpeg("-f", "concat", "-safe", 1, "-i", "frames.txt", "-i", "narration.wav",
                   "-f", "ffmetadata", "-i", "chapters.txt", "-map", "0:v:0", "-map", "1:a:0",
                   "-map_metadata", 2, "-map_chapters", 2, "-vf", f"fps={FPS}", "-t", str(frame/FPS),
                   "-c:v", "libx264", "-threads", 4, "-preset", "veryfast", "-tune", "stillimage",
                   "-crf", 18, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k",
                   "-metadata:s:a:0", "language=zho", "-movflags", "+faststart", temp/"render.mp4", cwd=temp)
        shutil.copyfile(temp/"render.mp4", video)
        subtitles.write_text("\n".join(srt), encoding="utf-8")
        print(f"{video} ({frame/FPS:.2f} seconds, {video.stat().st_size} bytes)")


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--out", type=Path, required=True, help="Directory for the .mp4 and .srt")
    args.add_argument("--font", help="Path to a Simplified Chinese typeface")
    args.add_argument("--bold-font", help="Path to a bold Simplified Chinese typeface")
    args.add_argument("--rate", type=int, default=4, choices=range(-10, 11), help="SAPI narration rate")
    args.add_argument("--silent", action="store_true", help="Use the embedded captions and a silent track")
    opt = args.parse_args()
    render(opt.out.resolve(), read_json(HERE/"storyboard.json"), select_font(opt.font),
           select_font(opt.bold_font or opt.font, bold=True), opt.rate, opt.silent)
