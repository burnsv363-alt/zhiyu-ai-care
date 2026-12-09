"""智语 v2 · 预赛演示视频全自动专业后期剪辑管线（edge-tts + ffmpeg）
功能：
1. 生成自然流畅的中文解说旁白（zh-CN-XiaoxiaoNeural）并记录精确时长
2. 在语音与免提通话镜头中混入真实自采河南方言原声（h3.wav / h2.wav），旁白自动避让
3. 自动按解说时长微调视频节奏，并叠加简洁中文硬字幕（ASS）与顶部章节角标
4. 统一广播级响度（loudnorm）+ 平滑淡入淡出拼接 → dist/01-智语AI暖伴-演示视频.mp4
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import edge_tts

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "temp" / "demo_video"
CLIPS = WORK / "clips"
CARDS = WORK / "cards"
BUILD = WORK / "build"
DIST_MP4 = ROOT / "dist" / "01-智语AI暖伴-演示视频.mp4"

VOICE = "zh-CN-XiaoxiaoNeural"
RATE = "+6%"

WAV_H3 = ROOT / "data" / "training" / "audio" / "h3.wav"  # 我今儿个晌午没吃饭。
WAV_H2 = ROOT / "data" / "training" / "audio" / "h2.wav"  # 俺闺女儿啥时候来看我。


def run(cmd: list[str], cwd: Path | None = None) -> None:
    res = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"命令失败: {' '.join(cmd)}\n{res.stderr[-1500:]}")


def probe_duration(path: Path) -> float:
    out = subprocess.check_output([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path),
    ], text=True).strip()
    return float(out)


async def synth_tts(text: str, out_mp3: Path) -> float:
    comm = edge_tts.Communicate(text, voice=VOICE, rate=RATE)
    await comm.save(str(out_mp3))
    return probe_duration(out_mp3)


def make_silence(dur: float, out_wav: Path) -> None:
    run([
        "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
        "-t", f"{dur:.3f}", "-c:a", "pcm_s16le", str(out_wav),
    ])


def norm_audio(src: Path, out_wav: Path) -> float:
    run([
        "ffmpeg", "-y", "-i", str(src),
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100,aformat=channel_layouts=stereo",
        "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav),
    ])
    return probe_duration(out_wav)


def concat_audio(parts: list[Path], out_wav: Path) -> float:
    lst = out_wav.with_suffix(".txt")
    lst.write_text("\n".join(f"file '{p.as_posix()}'" for p in parts), encoding="utf-8")
    run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
        "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav),
    ])
    return probe_duration(out_wav)


def ass_time(sec: float) -> str:
    cs = max(0, int(round(sec * 100)))
    h = cs // 360000
    m = (cs % 360000) // 6000
    s = (cs % 6000) // 100
    c = cs % 100
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def build_ass(sub_events: list[tuple[float, float, str, str]], out_ass: Path) -> None:
    """生成 1920x1080 高清 ASS 字幕（底部解说字幕 + 右上角章节卖点徽标）。"""
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 1
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,Microsoft YaHei,40,&H00FFFFFF,&H00FFFFFF,&H0026201B,&H7826201B,-1,0,0,0,100,100,1,0,3,12,0,2,120,120,42,1
Style: Dialect,Microsoft YaHei,42,&H0078D6FF,&H00FFFFFF,&H0026201B,&H881E1A16,-1,0,0,0,100,100,1,0,3,13,0,2,120,120,42,1
Style: Badge,Microsoft YaHei,26,&H00FFFFFF,&H00FFFFFF,&H006D5615,&H006D5615,-1,0,0,0,100,100,1,0,3,14,0,9,40,42,28,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for start, end, style, text in sub_events:
        safe = text.replace("\n", "\\N").replace("{", "（").replace("}", "）")
        lines.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},{style},,0,0,0,,{safe}")
    out_ass.write_text("\n".join(lines) + "\n", encoding="utf-8")


async def build_segment_audio(seg_id: str, items: list[dict]) -> tuple[Path, float, list[tuple[float, float, str, str]]]:
    """顺序生成并拼接本幕音频（支持解说 TTS、真实河南话原声 WAV、短静音停顿），返回总音频与相对字幕事件。"""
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
            await synth_tts(it["text"], mp3)
            dur = norm_audio(mp3, wav)
            parts.append(wav)
            subs.append((cursor, cursor + dur, "Sub", it.get("sub", it["text"])))
            cursor += dur
        elif kind == "wav":
            wav = BUILD / f"{seg_id}_{idx}_real.wav"
            dur = norm_audio(Path(it["path"]), wav)
            parts.append(wav)
            subs.append((cursor, cursor + dur, "Dialect", it["sub"]))
            cursor += dur
    out_wav = BUILD / f"{seg_id}_audio.wav"
    total = concat_audio(parts, out_wav)
    return out_wav, total, subs


def render_image_segment(img: Path, audio: Path, dur: float, out_mp4: Path, fade_in: bool = True, fade_out: bool = True) -> None:
    vf = ["scale=1920:1080", "fps=30"]
    if fade_in:
        vf.append("fade=t=in:st=0:d=0.45")
    if fade_out:
        vf.append(f"fade=t=out:st={max(0.1, dur - 0.5):.2f}:d=0.5")
    run([
        "ffmpeg", "-y", "-loop", "1", "-i", str(img), "-i", str(audio),
        "-t", f"{dur:.3f}",
        "-vf", ",".join(vf),
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        "-shortest", str(out_mp4),
    ])


def render_video_segment(src_mp4: Path, audio: Path, target_dur: float, out_mp4: Path) -> None:
    """将录屏片段自然变速适配解说总时长（避免画面戛然而止或空等），并加轻柔首尾淡变。"""
    raw_dur = probe_duration(src_mp4)
    ratio = target_dur / max(0.5, raw_dur)
    # 限制变速幅度在平滑观感区间；若音频略长则末端定格补足
    clamped = max(0.55, min(1.45, ratio))
    scaled_dur = raw_dur * clamped
    vf = [f"setpts={clamped:.5f}*PTS", "scale=1920:1080", "fps=30"]
    if scaled_dur < target_dur - 0.05:
        pad_s = target_dur - scaled_dur + 0.1
        vf.append(f"tpad=stop_mode=clone:stop_duration={pad_s:.3f}")
    vf.append("fade=t=in:st=0:d=0.35")
    vf.append(f"fade=t=out:st={max(0.1, target_dur - 0.35):.2f}:d=0.35")

    run([
        "ffmpeg", "-y", "-i", str(src_mp4), "-i", str(audio),
        "-map", "0:v:0", "-map", "1:a:0",
        "-t", f"{target_dur:.3f}",
        "-vf", ",".join(vf),
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        str(out_mp4),
    ])


async def main() -> None:
    BUILD.mkdir(parents=True, exist_ok=True)
    DIST_MP4.parent.mkdir(parents=True, exist_ok=True)

    storyboard = [
        {
            "id": "00_intro",
            "type": "image",
            "src": CARDS / "card_intro.png",
            "badge": "",
            "audio": [
                {"kind": "pause", "sec": 0.35},
                {"kind": "tts", "text": "各位评委老师好！这是「智语 v2」——面向养老机构内网私有化的护理员沟通辅助语音智能体。",
                 "sub": "智语 v2 · 养老机构内网私有化护理员沟通辅助语音智能体"},
                {"kind": "tts", "text": "围绕河南方言老人听不清、个体习惯记不住、事后写记录负担重三大真实痛点，打造老人零操作、音频不出院的暖心照护副驾驶。",
                 "sub": "听懂河南方言 · 记住每位老人 · 解放一线双手 · 守住安全红线"},
                {"kind": "pause", "sec": 0.4},
            ],
        },
        {
            "id": "01_login",
            "type": "video",
            "src": CLIPS / "01_login.mp4",
            "badge": "01 · 暖心护眼界面与档案速览",
            "audio": [
                {"kind": "pause", "sec": 0.2},
                {"kind": "tts", "text": "系统采用暖心人文颐养风设计，通过 19 项无障碍对比度检验，账号采用双令牌加密与防暴力锁定。",
                 "sub": "暖心人文颐养风（WCAG AA 19/19 达标）· RS256 安全认证"},
                {"kind": "tts", "text": "护理员登录后进入手机工作台，欢迎卡即时呈现当前老人的床号、护理等级、吞咽和过敏预警速览。",
                 "sub": "欢迎卡即时展示照护对象床号、吞咽等级与过敏预警标签"},
                {"kind": "pause", "sec": 0.3},
            ],
        },
        {
            "id": "02a_voice_mic",
            "type": "video",
            "src": CLIPS / "02a_voice_mic.mp4",
            "badge": "02 · 本机微调河南方言 ASR · 音频不出院",
            "audio": [
                {"kind": "pause", "sec": 0.25},
                {"kind": "tts", "text": "首先演示本机微调的河南方言识别，请听真实自采河南话输入：",
                 "sub": "本机微调 SenseVoice-FT 河南方言语音识别演示"},
                {"kind": "wav", "path": WAV_H3, "sub": "【真实河南话原声】「我今儿个晌午没吃饭。」"},
                {"kind": "pause", "sec": 0.2},
                {"kind": "tts", "text": "音频全程在本机内存识别，不出院、不落盘，中位耗时仅 513 毫秒。",
                 "sub": "本机内存推理（中位 513ms）· 音频不出院、不落盘"},
                {"kind": "tts", "text": "松手弹出核对转写窗，支持脱敏短文本 AI 方言顺句，经护理员确认后立即结合档案给出可执行照护步骤。",
                 "sub": "人工核对转写 + AI 方言顺句建议 → 结合档案输出分步照护建议"},
                {"kind": "pause", "sec": 0.35},
            ],
        },
        {
            "id": "02b_bedside_call",
            "type": "video",
            "src": CLIPS / "02b_bedside_call.mp4",
            "badge": "03 · 床旁免提语音通话 · 挂断自动起草记录",
            "audio": [
                {"kind": "pause", "sec": 0.25},
                {"kind": "tts", "text": "当护理员扶老人翻身腾不出手时，点右上角「通话」即可进入床旁免提语音模式。请听免提实测：",
                 "sub": "床旁免提语音通话模式：解放护理员双手，无需长按屏幕"},
                {"kind": "wav", "path": WAV_H2, "sub": "【真实河南话原声】「俺闺女儿啥时候来看我。」"},
                {"kind": "pause", "sec": 0.2},
                {"kind": "tts", "text": "系统自动检测人声起止，停顿一秒自动断句转写并语音播报，支持随时静音、闭麦与打断。",
                 "sub": "自动静音断句 + 播报防自激可打断 · 随时独立静音/闭麦"},
                {"kind": "tts", "text": "点击「挂断记账」立即销毁音轨释放麦克风，绝不后台监听，并自动将对话起草为今日护理记录，人工核对一点即存，真正减轻文书负担。",
                 "sub": "挂断即释麦（不持续监听）· 自动起草护理记录 · 人核一键落库"},
                {"kind": "pause", "sec": 0.35},
            ],
        },
        {
            "id": "03_memory_correct",
            "type": "video",
            "src": CLIPS / "03_memory_correct.mp4",
            "badge": "04 · 一人一库记忆 · 意图纠偏与 409 回读闸",
            "audio": [
                {"kind": "pause", "sec": 0.2},
                {"kind": "tts", "text": "系统为每位老人建立独立案例库与档案记忆。先看李师傅说「不想吃饭」，步骤结合了他的吞咽中度与写字板沟通特点。",
                 "sub": "一人一库个性记忆：结合该老人独立档案、近期记录与已确认案例"},
                {"kind": "tts", "text": "切换另一位老人发出同样一句话，系统给出截然不同的照护步骤与档案依据，实现因人施护。",
                 "sub": "同一句话切换不同老人 → 差异化回应并标注真实依据"},
                {"kind": "tts", "text": "点击「记下结果」可评价或纠正意图，系统生成案例草稿，必须由人核确认才入库生效。",
                 "sub": "反馈纠偏闭环：AI 只起草草稿，须护理员人工确认才入库调权"},
                {"kind": "tts", "text": "在「记一笔」中，涉及吃药、摔倒等关键动作未勾选回读会被后端 409 硬拦截，确认后才可保存，预警条目红底置顶。",
                 "sub": "关键动作 HTTP 409 回读硬闸 · 预警置顶 · 作废新建不可涂改"},
                {"kind": "pause", "sec": 0.35},
            ],
        },
        {
            "id": "04_safety_qa",
            "type": "video",
            "src": CLIPS / "04_safety_qa.mp4",
            "badge": "05 · L1 高危红牌 · 改药拒答 · 临时文档分析",
            "audio": [
                {"kind": "pause", "sec": 0.2},
                {"kind": "tts", "text": "面对高风险突发情况，输入「从床上摔下来了」，系统立刻触发 L1 红边急诊卡，第一时间给出原地评估与呼救步骤。",
                 "sub": "L1 高危急诊拦截：红边卡片置顶第一步应急处置并提示呼救"},
                {"kind": "tts", "text": "进入护理问答页，查询「噎食急救」强制标注本地知识库出处，并在末尾本地叠加该老人的历史做法。",
                 "sub": "三类知识库 RAG：强制标注出处，老人个人经验本地拼装不上云"},
                {"kind": "tts", "text": "当被问到「发烧应开哪种抗生素、吃几片」这类医疗越界问题时，系统严格拒答并提示联系医生。",
                 "sub": "医疗/用药红线：超边界处方问题 100% 拒答转专业医护"},
                {"kind": "tts", "text": "左上角支持侧滑多会话导航栏，还可上传临时文档即时解析总结，不落库、不污染正式知识库。",
                 "sub": "左侧滑出多会话栏 + 临时文档（PDF/Word/TXT）不落库即时分析"},
                {"kind": "pause", "sec": 0.35},
            ],
        },
        {
            "id": "05_admin_sandbox",
            "type": "video",
            "src": CLIPS / "05_admin_sandbox.mp4",
            "badge": "06 · 机构治理 · 可观测调用链 · 沙箱硬隔离",
            "audio": [
                {"kind": "pause", "sec": 0.2},
                {"kind": "tts", "text": "电脑端管理台服务机构治理：顶部实时呈现老人数量、待复核提醒与本机 SenseVoice 引擎就绪状态。",
                 "sub": "电脑端机构管理台：9 大治理模块与侧边管理助手"},
                {"kind": "tts", "text": "三类知识库支持逐块预览原文，坚持未审核文档永不进入检索池。",
                 "sub": "知识库三栏治理：必须人工勾选逐条审阅才允许参与检索"},
                {"kind": "tts", "text": "问答调用链实时记录命中率、模型参与率、毫秒耗时与兜底路径，证明不是黑箱套壳。",
                 "sub": "可观测调用链：4 项实时 KPI 与全路径明细随时可核查"},
                {"kind": "tts", "text": "授权与模型页提供按人三类授权与云端总开关，关闭即纯离线；使用概览严禁按护理员排名考核。",
                 "sub": "按人三类授权 + 云端离线总开关 + 无账号维度考核红线"},
                {"kind": "tts", "text": "新上岗护理员还能在物理隔离的岗前沙箱里演练真实情景考题，放心试错、绝不污染院内正式库。",
                 "sub": "物理隔离岗前练手沙箱：虚构老人 + 专属情景考题零污染试错"},
                {"kind": "pause", "sec": 0.35},
            ],
        },
        {
            "id": "06_outro",
            "type": "image",
            "src": CARDS / "card_outro.png",
            "badge": "",
            "audio": [
                {"kind": "pause", "sec": 0.3},
                {"kind": "tts", "text": "实测验收：本机微调模型河南方言字错率从 0.892 降至 0.552，护理高危词零错字、百分之百召回，普通话零退化。",
                 "sub": "河南方言 CER 0.892 → 0.552 · 高危词 100% 召回 · 普通话零退化"},
                {"kind": "tts", "text": "问答百题离线回归准确率 88%，敏感拒答率百分之百，355 项自动化测试与 19 项无障碍标准全部通过。智语 v2，感谢各位评委老师审阅！",
                 "sub": "问答离线 88.0% · 拒答 100% · 355 项测试全绿 · 感谢评委老师审阅"},
                {"kind": "pause", "sec": 0.8},
            ],
        },
    ]

    seg_mp4s: list[Path] = []
    all_subs: list[tuple[float, float, str, str]] = []
    global_cursor = 0.0

    for seg in storyboard:
        sid = seg["id"]
        print(f"[edit] 合成语音与画面：{sid} ...", flush=True)
        audio_wav, seg_dur, rel_subs = await build_segment_audio(sid, seg["audio"])

        # 收集全局字幕与顶部章节角标
        for st, ed, style, txt in rel_subs:
            all_subs.append((global_cursor + st, global_cursor + ed, style, txt))
        if seg["badge"]:
            all_subs.append((global_cursor + 0.35, global_cursor + seg_dur - 0.35, "Badge", seg["badge"]))

        seg_mp4 = BUILD / f"{sid}_seg.mp4"
        if seg["type"] == "image":
            render_image_segment(
                seg["src"], audio_wav, seg_dur, seg_mp4,
                fade_in=True, fade_out=True,
            )
        else:
            render_video_segment(seg["src"], audio_wav, seg_dur, seg_mp4)

        actual_dur = probe_duration(seg_mp4)
        print(f"[edit]   -> {sid} 完成：{actual_dur:.2f}s (目标 {seg_dur:.2f}s)", flush=True)
        seg_mp4s.append(seg_mp4)
        global_cursor += actual_dur

    # 无损拼接全部幕段
    concat_txt = BUILD / "concat_all.txt"
    concat_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in seg_mp4s), encoding="utf-8")
    merged = BUILD / "merged_no_sub.mp4"
    print("[edit] 拼接全部章节...", flush=True)
    run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt),
        "-c", "copy", str(merged),
    ])

    # 生成并烧录 ASS 硬字幕 + 章节角标，输出最终交付版 MP4（faststart + 严格控制体积）
    ass_path = BUILD / "subtitles.ass"
    build_ass(all_subs, ass_path)
    print("[edit] 压制中文硬字幕与章节徽标，生成最终交付成片...", flush=True)
    # 在 BUILD 目录下以相对文件名引用 subtitles.ass，避免 Windows 盘符冒号在 ffmpeg filter 里的转义坑
    run([
        "ffmpeg", "-y", "-i", str(merged),
        "-vf", "ass=subtitles.ass",
        "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        str(DIST_MP4),
    ], cwd=BUILD)

    final_dur = probe_duration(DIST_MP4)
    size_mb = DIST_MP4.stat().st_size / (1024 * 1024)
    print(f"[edit] 成片交付完成：{DIST_MP4}")
    print(f"[edit] 总时长：{final_dur:.1f}s ({int(final_dur // 60)}分{int(final_dur % 60):02d}秒) · 体积：{size_mb:.2f} MB")


if __name__ == "__main__":
    asyncio.run(main())
