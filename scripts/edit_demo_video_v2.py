"""智语 v2 · 预赛演示视频纯净广播级后期合成管线 v2.1
音频纯净度专项修复：
1. 采用温润自然、零电音的 zh-CN-YunxiNeural 原生音色（严禁 pitch/rate 变调畸变）；
2. 彻底移除引发“嗡嗡电磁波”的合成正弦 BGM/铃音，以及会引发短句爆音泵浦的单遍 loudnorm；
3. 全链路采用纯线性 44.1kHz PCM16 处理 + 每段首尾 15ms 微淡入淡出消咔嗒声；
4. 真实自采河南话原声（h3.wav / h2.wav）做轻柔 85Hz–7200Hz 语音频段净化后直接融入开场与实测；
5. 保留全部 3D 钛金属手机样机分屏、30fps 动态情景舞台、0.5s xfade 丝滑转场与实时逐句字幕。
"""
from __future__ import annotations

import asyncio
import subprocess
import wave
from pathlib import Path

import edge_tts
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "temp" / "demo_v2"
CLIPS = WORK / "clips"
MOTION = WORK / "motion"
ASSETS = WORK / "assets"
BUILD = WORK / "build_clean"
DIST_MP4 = ROOT / "dist" / "01-智语AI暖伴-演示视频.mp4"

VOICE = "zh-CN-YunxiNeural"
SR = 44100
XFADE = 0.50

WAV_H3 = WORK / "audio_in" / "user_h3_meal.wav"       # 用户实录真实河南话：我今儿晌午没吃饭嘞
WAV_H2 = WORK / "audio_in" / "user_h2_daughter.wav"   # 用户实录真实河南话：俺闺女儿啥时候来看我
DIRTY_SEGS = {"00_intro", "02a_voice_mic", "02b_bedside_call"}


def run(cmd: list[str]) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"命令失败: {' '.join(cmd[:12])}...\n{res.stderr[-1800:]}")


def probe_duration(path: Path) -> float:
    out = subprocess.check_output([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path),
    ], text=True).strip()
    return float(out)


async def synth_tts_pure(text: str, out_mp3: Path) -> float:
    """纯净原生合成：不设 pitch/rate 变调变速参数，彻底杜绝声码器电音与不稳定伪影。"""
    if not (out_mp3.exists() and out_mp3.stat().st_size > 1000):
        comm = edge_tts.Communicate(text, voice=VOICE)
        await comm.save(str(out_mp3))
    return probe_duration(out_mp3)


def make_silence(dur: float, out_wav: Path) -> None:
    n = max(1, int(round(dur * SR)))
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(np.zeros((n, 2), dtype=np.int16).tobytes())


def decode_tts_clean(src_mp3: Path, out_wav: Path) -> float:
    """线性纯净转码：不用单遍动态 loudnorm，仅轻柔滤除 60Hz 以下次声并加 15ms 首尾防爆音淡变。"""
    run([
        "ffmpeg", "-y", "-i", str(src_mp3),
        "-af", "highpass=f=60,volume=1.08,alimiter=limit=0.92:attack=5:release=60,afade=t=in:st=0:d=0.015,areverse,afade=t=in:st=0:d=0.015,areverse,aresample=44100,aformat=channel_layouts=stereo",
        "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(out_wav),
    ])
    return probe_duration(out_wav)


def decode_dialect_clean(src_wav: Path, out_wav: Path) -> float:
    """真实河南话实录线性净化：与旁白响度自然衔接（volume=0.72），85Hz–7500Hz 洁净语音带 + 首尾 20ms 微淡变。"""
    run([
        "ffmpeg", "-y", "-i", str(src_wav),
        "-af", "highpass=f=85,lowpass=f=7500,volume=0.72,alimiter=limit=0.90:attack=5:release=60,afade=t=in:st=0:d=0.02,areverse,afade=t=in:st=0:d=0.02,areverse,aresample=44100,aformat=channel_layouts=stereo",
        "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(out_wav),
    ])
    return probe_duration(out_wav)


def concat_audio(parts: list[Path], out_wav: Path) -> float:
    lst = out_wav.with_suffix(".txt")
    lst.write_text("\n".join(f"file '{p.as_posix()}'" for p in parts), encoding="utf-8")
    run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
        "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(out_wav),
    ])
    return probe_duration(out_wav)


def split_natural_sub(text: str, start: float, end: float, style: str = "Sub") -> list[tuple[float, float, str, str]]:
    clean = text.strip()
    if len(clean) <= 24:
        return [(start, end, style, clean)]

    segs: list[str] = []
    buf = ""
    for ch in clean:
        buf += ch
        if ch in "，。！？；：、" and len(buf) >= 10:
            segs.append(buf.rstrip("，。；：、"))
            buf = ""
    if buf.strip():
        rest = buf.strip().rstrip("，。；：、")
        if segs and len(rest) <= 5:
            segs[-1] = segs[-1] + "，" + rest
        else:
            segs.append(rest)
    if not segs:
        segs = [clean]

    merged: list[str] = []
    for s in segs:
        if merged and len(merged[-1]) + len(s) + 1 <= 24:
            merged[-1] = merged[-1] + "，" + s
        else:
            merged.append(s)

    total_chars = sum(max(1, len(s)) for s in merged)
    dur = max(0.2, end - start)
    cur = start
    out: list[tuple[float, float, str, str]] = []
    for i, s in enumerate(merged):
        part = dur * (max(1, len(s)) / total_chars)
        nxt = end if i == len(merged) - 1 else cur + part
        out.append((cur, nxt, style, s))
        cur = nxt
    return out


def ass_time(sec: float) -> str:
    cs = max(0, int(round(sec * 100)))
    h = cs // 360000
    m = (cs % 360000) // 6000
    s = (cs % 6000) // 100
    c = cs % 100
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def build_ass(sub_events: list[tuple[float, float, str, str]], out_ass: Path) -> None:
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 1
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,Microsoft YaHei,38,&H00FFFFFF,&H00FFFFFF,&H0026201B,&H7426201B,-1,0,0,0,100,100,1,0,3,11,0,2,100,100,26,1
Style: Dialect,Microsoft YaHei,40,&H006FD3FF,&H00FFFFFF,&H00221C16,&H86221C16,-1,0,0,0,100,100,1,0,3,12,0,2,100,100,26,1
Style: DeskBadge,Microsoft YaHei,25,&H00FFFFFF,&H00FFFFFF,&H006D5615,&H006D5615,-1,0,0,0,100,100,1,0,3,13,0,9,40,42,24,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for start, end, style, text in sub_events:
        if end <= start + 0.05:
            continue
        safe = text.replace("\n", "\\N").replace("{", "（").replace("}", "）")
        fx = "{\\fad(140,140)}" if style != "DeskBadge" else "{\\fad(220,220)}"
        lines.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},{style},,0,0,0,,{fx}{safe}")
    out_ass.write_text("\n".join(lines) + "\n", encoding="utf-8")


async def build_segment_audio(seg_id: str, items: list[dict]) -> tuple[Path, float, list[tuple[float, float, str, str]]]:
    parts: list[Path] = []
    subs: list[tuple[float, float, str, str]] = []
    cursor = 0.0

    for idx, it in enumerate(items):
        kind = it["kind"]
        if kind == "pause":
            p = BUILD / f"{seg_id}_{idx}_pause.wav"
            make_silence(it["sec"], p)
            parts.append(p)
            cursor += it["sec"]
        elif kind == "tts":
            mp3 = BUILD / f"{seg_id}_{idx}_tts.mp3"
            wav = BUILD / f"{seg_id}_{idx}_tts.wav"
            await synth_tts_pure(it["text"], mp3)
            dur = decode_tts_clean(mp3, wav)
            parts.append(wav)
            subs.extend(split_natural_sub(it.get("sub", it["text"]), cursor, cursor + dur, "Sub"))
            cursor += dur
        elif kind == "wav":
            wav = BUILD / f"{seg_id}_{idx}_real.wav"
            dur = decode_dialect_clean(Path(it["path"]), wav)
            parts.append(wav)
            subs.append((cursor, cursor + dur, "Dialect", it["sub"]))
            cursor += dur

    out_wav = BUILD / f"{seg_id}_audio.wav"
    total = concat_audio(parts, out_wav)
    return out_wav, total, subs


def render_motion_segment(src_mp4: Path, audio_wav: Path, target_dur: float, out_mp4: Path) -> None:
    raw_dur = probe_duration(src_mp4)
    ratio = target_dur / max(0.5, raw_dur)
    clamped = max(0.75, min(1.30, ratio))
    scaled_dur = raw_dur * clamped
    vf = [f"setpts={clamped:.5f}*PTS", "scale=1920:1080", "fps=30"]
    if scaled_dur < target_dur - 0.04:
        vf.append(f"tpad=stop_mode=clone:stop_duration={(target_dur - scaled_dur + 0.15):.3f}")
    run([
        "ffmpeg", "-y", "-i", str(src_mp4), "-i", str(audio_wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-t", f"{target_dur:.3f}",
        "-vf", ",".join(vf),
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "pcm_s16le", "-ar", str(SR), "-ac", "2",
        str(out_mp4),
    ])


def render_mobile_composite(stage_mp4: Path, mob_mp4: Path, bezel_png: Path, audio_wav: Path, target_dur: float, out_mp4: Path) -> None:
    raw_dur = probe_duration(mob_mp4)
    ratio = target_dur / max(0.5, raw_dur)
    clamped = max(0.58, min(1.42, ratio))
    scaled_dur = raw_dur * clamped
    pad_str = f",tpad=stop_mode=clone:stop_duration={(target_dur - scaled_dur + 0.25):.3f}" if scaled_dur < target_dur - 0.04 else ""

    fc = (
        f"[1:v]setpts={clamped:.5f}*PTS,scale=406:860:flags=lanczos,fps=30{pad_str}[mob];"
        f"[0:v]fps=30[bg];"
        f"[bg][mob]overlay=146:72:shortest=0[mid];"
        f"[mid][2:v]overlay=0:0:format=auto,trim=duration={target_dur:.3f},setpts=PTS-STARTPTS[v]"
    )
    run([
        "ffmpeg", "-y",
        "-stream_loop", "-1", "-i", str(stage_mp4),
        "-i", str(mob_mp4),
        "-i", str(bezel_png),
        "-i", str(audio_wav),
        "-filter_complex", fc,
        "-map", "[v]", "-map", "3:a:0",
        "-t", f"{target_dur:.3f}",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "pcm_s16le", "-ar", str(SR), "-ac", "2",
        str(out_mp4),
    ])


def render_desktop_segment(src_mp4: Path, audio_wav: Path, target_dur: float, out_mp4: Path) -> None:
    raw_dur = probe_duration(src_mp4)
    ratio = target_dur / max(0.5, raw_dur)
    clamped = max(0.60, min(1.40, ratio))
    scaled_dur = raw_dur * clamped
    vf = [f"setpts={clamped:.5f}*PTS", "scale=1920:1080:flags=lanczos", "fps=30"]
    if scaled_dur < target_dur - 0.04:
        vf.append(f"tpad=stop_mode=clone:stop_duration={(target_dur - scaled_dur + 0.25):.3f}")
    run([
        "ffmpeg", "-y", "-i", str(src_mp4), "-i", str(audio_wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-t", f"{target_dur:.3f}",
        "-vf", ",".join(vf),
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "pcm_s16le", "-ar", str(SR), "-ac", "2",
        str(out_mp4),
    ])


async def main() -> None:
    BUILD.mkdir(parents=True, exist_ok=True)
    DIST_MP4.parent.mkdir(parents=True, exist_ok=True)
    bezel = ASSETS / "bezel_frame.png"

    storyboard = [
        {
            "id": "00_intro",
            "kind": "motion",
            "src": MOTION / "intro.mp4",
            "xfade": "smoothleft",
            "audio": [
                {"kind": "pause", "sec": 0.25},
                # 直接播放真实河南话原声作为痛点冷开场（告别普通话 TTS 念歪方言！）
                {"kind": "wav", "path": WAV_H3, "sub": "【真实河南话】“我今儿晌午没吃饭嘞。”"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts",
                 "text": "在河南养老院，听懂老人一句方言、记住每个人的脾气忌口，其实并不容易。"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts",
                 "text": "大家好，这是「智语」—— 专为养老机构内网打造的护理员语音智能体。",
                 "sub": "大家好，这是「智语 v2」—— 专为养老机构内网打造的护理员语音智能体"},
                {"kind": "pause", "sec": 0.35},
            ],
        },
        {
            "id": "01_welcome",
            "kind": "mobile",
            "stage": MOTION / "stage_m01.mp4",
            "clip": CLIPS / "m01_welcome.mp4",
            "xfade": "smoothleft",
            "audio": [
                {"kind": "pause", "sec": 0.30},
                {"kind": "tts", "text": "老人完全不用学手机，护理员打开工作台就能直接用。"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts", "text": "暖白护眼界面通过了全部 19 项无障碍对比度检验，欢迎卡一眼就能看清老人的床号、吞咽等级和过敏预警。"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts", "text": "点开底部抽屉就能切换照护对象，所有弹窗都稳稳贴合在手机屏内。"},
                {"kind": "pause", "sec": 0.35},
            ],
        },
        {
            "id": "02a_voice_mic",
            "kind": "mobile",
            "stage": MOTION / "stage_m02a.mp4",
            "clip": CLIPS / "m02a_voice_mic.mp4",
            "xfade": "dissolve",
            "audio": [
                {"kind": "pause", "sec": 0.30},
                {"kind": "tts", "text": "接下来，我们听一段真实的河南话现场识别。"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "wav", "path": WAV_H3, "sub": "【真实河南话】“我今儿晌午没吃饭嘞。”"},
                {"kind": "pause", "sec": 0.45},
                {"kind": "tts", "text": "刚刚这段语音全程在本机内存里跑完，不出院、也不存硬盘，识别只要半秒左右。"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts", "text": "松手后弹出核对窗，还能一键请 AI 顺一顺方言意思，护理员确认后，立刻结合老人档案给出具体做法。"},
                {"kind": "pause", "sec": 0.35},
            ],
        },
        {
            "id": "02b_bedside_call",
            "kind": "mobile",
            "stage": MOTION / "stage_m02b.mp4",
            "clip": CLIPS / "m02b_bedside_call.mp4",
            "xfade": "smoothleft",
            "audio": [
                {"kind": "pause", "sec": 0.30},
                {"kind": "tts", "text": "要是正在扶老人翻身，双手根本腾不开怎么办？点右上角「通话」，就能进入床旁免提模式。"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "wav", "path": WAV_H2, "sub": "【真实河南话】“俺闺女儿啥时候来看我。”"},
                {"kind": "pause", "sec": 0.45},
                {"kind": "tts", "text": "说完停顿一秒，系统自动断句、给出安抚建议并语音播报，随时可以静音、闭麦，也能轻轻打断。"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts", "text": "点一下「挂断记账」，麦克风立刻物理释放、绝不后台监听，还会自动把刚才的沟通起草成今日护理记录，核对一眼就能存下来。"},
                {"kind": "pause", "sec": 0.35},
            ],
        },
        {
            "id": "03_memory_correct",
            "kind": "mobile",
            "stage": MOTION / "stage_m03.mp4",
            "clip": CLIPS / "m03_memory_correct.mp4",
            "xfade": "wipeleft",
            "audio": [
                {"kind": "pause", "sec": 0.30},
                {"kind": "tts", "text": "每位老人都有自己的专属记忆库。同样一句「我不想吃饭」，对 208 床老吴，系统会优先提醒吞咽软食和念闺女的情绪；"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts", "text": "切到另一位老人，给出的步骤和档案依据就完全不同，真正做到因人施护。"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts", "text": "觉得推断不准，点「记下结果」直接纠偏，AI 只起草草稿，必须人工确认才生效。"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts", "text": "而在「记一笔」里，只要涉及吃药或跌倒，没勾回读就会被后端直接拦住，确认无误才允许入库。"},
                {"kind": "pause", "sec": 0.35},
            ],
        },
        {
            "id": "04_safety_qa",
            "kind": "mobile",
            "stage": MOTION / "stage_m04.mp4",
            "clip": CLIPS / "m04_safety_qa.mp4",
            "xfade": "dissolve",
            "audio": [
                {"kind": "pause", "sec": 0.30},
                {"kind": "tts", "text": "遇到突发急症，安全红线绝对不能慢半拍。输入「从床上摔下来了」，L1 红边急诊卡立刻置顶，第一时间提示原地评估和呼救。"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts", "text": "进入护理问答，查「噎食急救」每一步都标清知识库出处，并顺手附上这位老人的历史照护经验。"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts", "text": "那如果有人问「发烧 39 度该开哪种抗生素、吃几片」呢？系统直接触发红线拒答，明确提醒立刻联系值班医生。"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts", "text": "左上角还能滑出多会话栏，甚至临时传一份交接文件即时总结，既方便又绝不污染正式知识库。"},
                {"kind": "pause", "sec": 0.35},
            ],
        },
        {
            "id": "05a_admin",
            "kind": "desktop",
            "clip": CLIPS / "d05a_admin.mp4",
            "desk_badge": "06 · 电脑端机构治理台 · 透明可观测调用链",
            "xfade": "smoothleft",
            "audio": [
                {"kind": "pause", "sec": 0.30},
                {"kind": "tts", "text": "再来看电脑端机构管理台。顶部实时展示老人人数、待复核提醒，以及本机方言引擎的就绪状态。"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts", "text": "知识库支持逐块核对原文，未审核的文档绝不会混进检索池。"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts", "text": "切到调用链，刚刚那条「开抗生素」的问题清清楚楚记着「拒答」和红线原因，模型异常退兜底为百分之零，每一问有迹可循。",
                 "sub": "切到调用链，刚刚那条「开抗生素」的问题清清楚楚记着「拒答」和红线原因，模型异常退兜底为 0%，每一问有迹可循"},
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts", "text": "同时提供按人授权与云端离线总开关，而使用概览绝不按护理员个人排名考核，守住工具向善的边界。"},
                {"kind": "pause", "sec": 0.35},
            ],
        },
        {
            "id": "05b_sandbox",
            "kind": "mobile",
            "stage": MOTION / "stage_m05b.mp4",
            "clip": CLIPS / "m05b_sandbox.mp4",
            "xfade": "fade",
            "audio": [
                {"kind": "pause", "sec": 0.30},
                {"kind": "tts", "text": "新上岗的护理员，还能在物理隔离的岗前沙箱里跟着情景题放心试错，练熟了再上岗，绝不污染院内真实数据。"},
                {"kind": "pause", "sec": 0.35},
            ],
        },
        {
            "id": "06_outro",
            "kind": "motion",
            "src": MOTION / "outro.mp4",
            "xfade": None,
            "audio": [
                {"kind": "pause", "sec": 0.40},
                {"kind": "tts", "text": "最后，向各位评委汇报我们的自动化实测成绩单："},
                {"kind": "pause", "sec": 0.40},
                {"kind": "tts", "text": "第一，本机微调方言模型让河南话字错率相对下降百分之三十八，语音识别中位仅需半秒。",
                 "sub": "第一，本机微调方言模型让河南话字错率相对下降 38%，语音识别中位仅需半秒"},
                {"kind": "pause", "sec": 0.40},
                {"kind": "tts", "text": "第二，护理高危词百分百召回、零错字，普通话未见集零退化，绝不伪造置信度。"},
                {"kind": "pause", "sec": 0.40},
                {"kind": "tts", "text": "第三，护理问答百题离线回归百分之八十八，出处正确率百分之九十六点九，处方越界百分百拒答，本地检索仅 23 毫秒。",
                 "sub": "第三，护理问答百题离线回归 88.0%，出处正确率 96.9%，处方越界百分百拒答，本地检索仅 23 毫秒"},
                {"kind": "pause", "sec": 0.40},
                {"kind": "tts", "text": "第四，356 项自动化测试全部通过，19 项无障碍对比度全达标，前端零错误、零 any。"},
                {"kind": "pause", "sec": 0.45},
                {"kind": "tts", "text": "智语，用温润科技守护一线照护者与每一位老人。感谢各位评委老师审阅！",
                 "sub": "智语 v2，用温润科技守护一线照护者与每一位老人。感谢各位评委老师审阅！"},
                {"kind": "pause", "sec": 0.85},
            ],
        },
    ]

    seg_files: list[Path] = []
    seg_durs: list[float] = []
    seg_xfades: list[str] = []
    all_subs: list[tuple[float, float, str, str]] = []
    global_cursor = 0.0

    for i, seg in enumerate(storyboard):
        sid = seg["id"]
        print(f"[edit-v2.1] 纯净合成：{sid} ...", flush=True)
        audio_wav, seg_dur, rel_subs = await build_segment_audio(sid, seg["audio"])

        for st, ed, style, txt in rel_subs:
            all_subs.append((global_cursor + st, global_cursor + ed, style, txt))
        if seg.get("desk_badge"):
            all_subs.append((global_cursor + 0.45, global_cursor + seg_dur - 0.45, "DeskBadge", seg["desk_badge"]))

        seg_mp4 = BUILD / f"{sid}_seg.mp4"
        if seg_mp4.exists() and seg_mp4.stat().st_size > 100_000 and sid not in DIRTY_SEGS:
            print(f"[edit-v2.1] 复用未改动分幕：{sid}", flush=True)
        elif seg["kind"] == "motion":
            render_motion_segment(seg["src"], audio_wav, seg_dur, seg_mp4)
        elif seg["kind"] == "mobile":
            render_mobile_composite(seg["stage"], seg["clip"], bezel, audio_wav, seg_dur, seg_mp4)
        else:
            render_desktop_segment(seg["clip"], audio_wav, seg_dur, seg_mp4)

        actual_dur = probe_duration(seg_mp4)
        seg_files.append(seg_mp4)
        seg_durs.append(actual_dur)
        if seg.get("xfade"):
            seg_xfades.append(seg["xfade"])

        global_cursor += actual_dur - (XFADE if i < len(storyboard) - 1 else 0.0)

    print(f"[edit-v2.1] 全部 {len(seg_files)} 幕合成完毕，正在 xfade 丝滑拼接 ...", flush=True)
    cmd_xfade = ["ffmpeg", "-y"]
    for sf in seg_files:
        cmd_xfade.extend(["-i", str(sf)])

    v_chains: list[str] = []
    a_chains: list[str] = []
    cur_v = "[0:v]"
    cur_a = "[0:a]"
    offset = seg_durs[0] - XFADE
    for idx in range(1, len(seg_files)):
        trans = seg_xfades[idx - 1] if idx - 1 < len(seg_xfades) else "fade"
        out_v = f"[vx{idx}]" if idx < len(seg_files) - 1 else "[vout]"
        out_a = f"[ax{idx}]" if idx < len(seg_files) - 1 else "[aout]"
        v_chains.append(f"{cur_v}[{idx}:v]xfade=transition={trans}:duration={XFADE:.2f}:offset={offset:.3f}{out_v}")
        a_chains.append(f"{cur_a}[{idx}:a]acrossfade=d={XFADE:.2f}:c1=tri:c2=tri{out_a}")
        cur_v = out_v
        cur_a = out_a
        offset += seg_durs[idx] - XFADE

    joined_mp4 = BUILD / "joined_xfade.mp4"
    run([
        *cmd_xfade,
        "-filter_complex", ";".join(v_chains + a_chains),
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "pcm_s16le", "-ar", str(SR), "-ac", "2",
        str(joined_mp4),
    ])

    real_total = probe_duration(joined_mp4)
    ass_path = BUILD / "subtitles_clean.ass"
    build_ass(all_subs, ass_path)
    ass_escaped = ass_path.as_posix().replace(":", "\\:")

    print(f"[edit-v2.1] 烧录字幕并输出纯净广播级成片（总长 {real_total:.2f}s）...", flush=True)
    run([
        "ffmpeg", "-y",
        "-i", str(joined_mp4),
        "-vf", f"ass='{ass_escaped}',fade=t=in:st=0:d=0.45,fade=t=out:st={max(0.2, real_total - 0.6):.2f}:d=0.6",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
        str(DIST_MP4),
    ])

    final_dur = probe_duration(DIST_MP4)
    size_mb = DIST_MP4.stat().st_size / (1024 * 1024)
    print(f"[edit-v2.1] 纯净成片完成！{DIST_MP4} | 时长 {final_dur:.1f}s ({final_dur/60:.2f} min) | 体积 {size_mb:.2f} MB")


if __name__ == "__main__":
    asyncio.run(main())
