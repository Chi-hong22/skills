#!/usr/bin/env python3
"""Input: 音视频文件路径、可选参会人数/称呼/临时热词，以及本机自动发现的 FunASR Python 环境与 FFmpeg。
Output: 带时间戳与发言人标签的离线会议记录（.txt / .srt），以及热词库查询与增量同步结果。
Pos: funasr-transcribe 技能的主命令行入口。
一旦本文件被更新，务必更新开头注释、scripts/README.md 与 SKILL.md。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from _hotwords import append_hotwords_to_file, dedupe_words, load_hotwords, parse_word_list

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SKILL_DIR = Path(__file__).resolve().parent.parent
HOTWORDS_FILE = SKILL_DIR / "assets" / "hotwords.txt"

MODEL_IDS = {
    "asr": "iic/speech_seaco_paraformer_large_asr_nat-zh-cn-16k-common-vocab8404-pytorch",
    "vad": "iic/speech_fsmn_vad_zh-cn-16k-common-pytorch",
    "punc": "iic/punc_ct-transformer_cn-en-common-vocab471067-large",
    "spk": "iic/speech_campplus_sv_zh-cn_16k-common",
}

ENV_SEARCH_HINTS = (
    "funasr",
    "asr",
    "speech",
    "audio",
    "voice",
    "tookit",
    "toolkit",
    "tools",
    "code",
    "workspace",
    "projects",
    "ai",
)
SKIP_WALK_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".cache",
    "models",
    "site-packages",
    "windows",
    "program files",
    "program files (x86)",
    "programdata",
    "users",
    "$recycle.bin",
    "system volume information",
    "recovery",
    "perflogs",
}


@dataclass(frozen=True)
class Utterance:
    start: int
    end: int
    spk: int | str
    text: str


def _python_in_env(env_dir: Path) -> Path | None:
    for rel in (
        Path("Scripts") / "python.exe",
        Path("bin") / "python",
        Path("python.exe"),
        Path("python"),
    ):
        cand = env_dir / rel
        if cand.is_file():
            return cand
    return None


def _has_funasr_package(python_exe: Path) -> bool:
    """不启动子进程，直接检查对应 Python 环境是否安装了 funasr 包。"""
    resolved = python_exe.resolve()
    env_root = resolved.parent.parent if resolved.parent.name.lower() in ("scripts", "bin") else resolved.parent
    for sp in (
        env_root / "Lib" / "site-packages" / "funasr",
        *env_root.glob("lib/python*/site-packages/funasr"),
    ):
        if sp.is_dir():
            return True
    return False


def _iter_venv_pythons_under(root: Path, max_depth: int = 3) -> Iterable[Path]:
    """在有限深度内扫描与 ASR/工具目录相关的虚拟环境解释器。"""
    if not root.is_dir():
        return
    base_depth = len(root.parts)
    for cur_root, dirs, _ in os.walk(root):
        cur = Path(cur_root)
        depth = len(cur.parts) - base_depth

        for venv_name in (".venv", "venv"):
            if venv_name in dirs:
                py = _python_in_env(cur / venv_name)
                if py:
                    yield py

        if depth >= max_depth:
            dirs[:] = []
            continue

        # 仅深入与语音识别/工具箱命名相关的分支，控制扫描在毫秒级
        dirs[:] = [
            d
            for d in dirs
            if d.lower() not in SKIP_WALK_DIRS
            and d not in (".venv", "venv")
            and any(h in d.lower() for h in ENV_SEARCH_HINTS)
        ]


def _iter_local_drive_roots() -> Iterable[Path]:
    """返回本机存在的磁盘根目录（Windows 扫描 C..Z，非 Windows 返回 /）。"""
    if os.name == "nt":
        for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
            root = Path(f"{letter}:\\")
            if root.is_dir():
                yield root
    else:
        yield Path("/")


def _resolve_explicit_python(spec: str) -> Path | None:
    p = Path(spec).expanduser()
    if p.is_file():
        return p.resolve()
    if p.is_dir():
        for sub in (p / ".venv", p / "venv", p):
            py = _python_in_env(sub)
            if py:
                return py.resolve()
    which = shutil.which(spec)
    return Path(which).resolve() if which else None


def discover_funasr_python(explicit_python: str | None = None, explicit_runtime: str | None = None) -> Path | None:
    """按优先级自动发现本机已安装 FunASR 的 Python 解释器（零个人路径硬编码）。"""
    # 1. 命令行显式指定
    for raw in (explicit_python, explicit_runtime):
        if raw:
            return _resolve_explicit_python(raw)

    # 2. 环境变量指定
    for env_key in ("FUNASR_PYTHON", "FUNASR_HOME"):
        val = os.environ.get(env_key)
        if val:
            found = _resolve_explicit_python(val)
            if found:
                return found

    # 3. 当前运行的 Python 本身已安装 FunASR
    cur_py = Path(sys.executable).resolve()
    if _has_funasr_package(cur_py):
        return cur_py

    # 4. PATH 中的 funasr CLI 对应环境
    funasr_cmd = shutil.which("funasr")
    if funasr_cmd:
        py = _python_in_env(Path(funasr_cmd).resolve().parent.parent)
        if py and _has_funasr_package(py):
            return py.resolve()

    # 5. Conda 环境清单与常用环境变量
    conda_envs: list[Path] = []
    env_txt = Path.home() / ".conda" / "environments.txt"
    if env_txt.is_file():
        for ln in env_txt.read_text(encoding="utf-8", errors="ignore").splitlines():
            p = Path(ln.strip())
            if p.is_dir():
                conda_envs.append(p)
    conda_prefix = os.environ.get("CONDA_PREFIX")
    if conda_prefix:
        conda_envs.append(Path(conda_prefix))
    for env_dir in conda_envs:
        py = _python_in_env(env_dir)
        if py and _has_funasr_package(py):
            return py.resolve()

    # 6. 自动扫描工作区祖先目录、当前目录与家目录下的 ASR/FunASR 虚拟环境
    search_roots: list[Path] = []
    cwd = Path.cwd()
    if len(cwd.parts) > 1:
        search_roots.append(cwd)
    for ancestor in list(SKILL_DIR.parents)[:4]:
        if len(ancestor.parts) > 1:  # 不直接把盘符根目录混入祖先深度扫描
            search_roots.append(ancestor)
    search_roots.append(Path.home())

    seen_roots: set[Path] = set()
    for root in search_roots:
        try:
            r = root.resolve()
        except OSError:
            continue
        if r in seen_roots:
            continue
        seen_roots.add(r)
        for py in _iter_venv_pythons_under(r, max_depth=3):
            if _has_funasr_package(py):
                return py.resolve()

    # 7. 跨盘符浅层扫描（解决 Skill 安装在 C 盘而 FunASR 运行时放在 D/E 盘等场景）
    for drive_root in _iter_local_drive_roots():
        for py in _iter_venv_pythons_under(drive_root, max_depth=4):
            if _has_funasr_package(py):
                return py.resolve()

    return None


def resolve_runtime_and_models(python_exe: Path | None, explicit_runtime: str | None = None) -> tuple[Path | None, Path | None]:
    """根据已发现的 Python 解释器推断运行时根目录与本地模型缓存目录。"""
    runtime_dir: Path | None = None
    if explicit_runtime:
        runtime_dir = Path(explicit_runtime).expanduser().resolve()
    elif os.environ.get("FUNASR_HOME"):
        runtime_dir = Path(os.environ["FUNASR_HOME"]).expanduser().resolve()
    elif python_exe:
        env_root = (
            python_exe.parent.parent
            if python_exe.parent.name.lower() in ("scripts", "bin")
            else python_exe.parent
        )
        runtime_dir = env_root.parent if env_root.name in (".venv", "venv") else env_root

    env_cache = os.environ.get("MODELSCOPE_CACHE")
    if env_cache:
        return runtime_dir, Path(env_cache).expanduser().resolve()
    if runtime_dir and (runtime_dir / "models").is_dir():
        return runtime_dir, (runtime_dir / "models").resolve()
    if runtime_dir:
        return runtime_dir, (runtime_dir / "models").resolve()
    return None, None


def apply_cache_env(env: dict[str, str], models_dir: Path | None) -> None:
    """统一写入 ModelScope / HuggingFace 本地缓存环境变量。"""
    if models_dir:
        env["MODELSCOPE_CACHE"] = str(models_dir)
        env["HF_HOME"] = str(models_dir / "hf")


def discover_ffmpeg(explicit: str | None = None, runtime_dir: Path | None = None) -> Path | None:
    """按优先级自动发现 ffmpeg：显式参数 -> FUNASR_FFMPEG -> PATH -> 运行时 bin/venv -> imageio_ffmpeg。"""
    for raw in (explicit, os.environ.get("FUNASR_FFMPEG")):
        if raw:
            p = Path(raw).expanduser()
            if p.is_file():
                return p.resolve()
            w = shutil.which(raw)
            if w:
                return Path(w).resolve()

    in_path = shutil.which("ffmpeg")
    if in_path:
        return Path(in_path).resolve()

    if runtime_dir:
        for cand in (
            runtime_dir / "bin" / "ffmpeg.exe",
            runtime_dir / "bin" / "ffmpeg",
            runtime_dir / ".venv" / "Scripts" / "ffmpeg.exe",
            runtime_dir / ".venv" / "bin" / "ffmpeg",
        ):
            if cand.is_file():
                return cand.resolve()

    try:
        import imageio_ffmpeg  # type: ignore

        exe = Path(imageio_ffmpeg.get_ffmpeg_exe())
        if exe.is_file():
            return exe.resolve()
    except Exception:
        pass

    return None


def maybe_reexec_in_funasr_env(
    funasr_python: Path,
    models_dir: Path | None,
    ffmpeg_path: Path | None,
) -> None:
    """若当前解释器不是已发现的 FunASR 环境，则自动切换并透传参数执行。"""
    if os.environ.get("_FUNASR_REEXEC") == "1":
        return
    try:
        same = Path(sys.executable).resolve() == funasr_python.resolve()
    except OSError:
        same = False
    if same:
        return

    env = os.environ.copy()
    env["_FUNASR_REEXEC"] = "1"
    env["PYTHONUTF8"] = "1"
    apply_cache_env(env, models_dir)
    if ffmpeg_path:
        env["PATH"] = str(ffmpeg_path.parent) + os.pathsep + env.get("PATH", "")

    proc = subprocess.run([str(funasr_python), str(Path(__file__).resolve()), *sys.argv[1:]], env=env)
    raise SystemExit(proc.returncode)


def find_cached_model_dir(models_dir: Path | None, model_id: str) -> Path | None:
    """定位本地已完整缓存的模型快照目录，实现真正断网免校验离线加载。"""
    if not models_dir or not models_dir.is_dir():
        return None
    org, name = model_id.split("/", 1)
    candidates = [
        models_dir / "models" / f"{org}--{name}" / "snapshots" / "master",
        models_dir / "hub" / "models" / org / name,
        models_dir / "hub" / org / name,
    ]
    for c in candidates:
        if c.is_dir() and ((c / "config.yaml").is_file() or (c / "configuration.json").is_file()):
            return c
    # 兼容其他非 master 分支快照名
    snap_parent = models_dir / "models" / f"{org}--{name}" / "snapshots"
    if snap_parent.is_dir():
        for sub in sorted(snap_parent.iterdir()):
            if sub.is_dir() and ((sub / "config.yaml").is_file() or (sub / "configuration.json").is_file()):
                return sub
    return None


def is_model_cached(models_dir: Path | None, model_id: str) -> bool:
    return find_cached_model_dir(models_dir, model_id) is not None


def resolve_model_ref(models_dir: Path | None, model_id: str) -> str:
    """本地已缓存时直接返回本地目录路径（零网络握手），否则返回 ModelScope ID 触发首次下载。"""
    local_dir = find_cached_model_dir(models_dir, model_id)
    return str(local_dir) if local_dir else model_id


def cmd_list_hotwords() -> int:
    words = load_hotwords(HOTWORDS_FILE)
    print(f"热词文件: {HOTWORDS_FILE}")
    print(f"词条总数: {len(words)}")
    if words:
        print("词条列表: " + ", ".join(words))
    return 0


def cmd_add_hotwords(raw_words: str, group: str, sync_targets: list[str]) -> int:
    words = parse_word_list(raw_words)
    if not words:
        print("未解析到有效热词。", file=sys.stderr)
        return 1

    added = append_hotwords_to_file(HOTWORDS_FILE, words, group)
    if added:
        print(f"已新增 {len(added)} 条热词到 {HOTWORDS_FILE}（分组：{group}）：{', '.join(added)}")
    else:
        print(f"输入词条均已存在于 {HOTWORDS_FILE}，无需重复添加。")

    primary_resolved = HOTWORDS_FILE.resolve()
    for raw_target in sync_targets:
        target = Path(raw_target).expanduser()
        if target.is_file() and target.resolve() != primary_resolved:
            synced = append_hotwords_to_file(target, words, group)
            if synced:
                print(f"已同步 {len(synced)} 条热词到副本: {target}")
    return 0


def cmd_check(
    funasr_python: Path | None,
    runtime_dir: Path | None,
    models_dir: Path | None,
    ffmpeg_path: Path | None,
) -> int:
    hotwords = load_hotwords(HOTWORDS_FILE)
    print(f"Skill 目录   : {SKILL_DIR}")
    print(f"FunASR 环境  : {funasr_python if funasr_python else '未自动发现（可传 --python/--runtime 或设置 FUNASR_HOME）'}")
    print(f"运行时目录   : {runtime_dir if runtime_dir else '未定位'}")
    print(f"当前 Python  : {sys.executable}")
    print(f"FFmpeg       : {ffmpeg_path if ffmpeg_path else '未找到（请安装 ffmpeg 或在 FunASR 环境中安装 imageio-ffmpeg）'}")
    print(f"模型缓存目录 : {models_dir if models_dir else '默认 ModelScope 缓存'}")
    print(f"热词库       : {HOTWORDS_FILE} ({len(hotwords)} 条)")

    ok = bool(funasr_python and ffmpeg_path)
    try:
        import torch  # type: ignore

        cuda_ok = torch.cuda.is_available()
        gpu_name = torch.cuda.get_device_name(0) if cuda_ok else "无"
        print(f"PyTorch      : {torch.__version__} (CUDA 可用: {cuda_ok}, GPU: {gpu_name})")
    except Exception as exc:
        print(f"PyTorch      : 不可用 ({exc})")
        ok = False

    try:
        import funasr  # type: ignore

        print(f"FunASR       : {funasr.__version__}")
    except Exception as exc:
        print(f"FunASR       : 不可用 ({exc})")
        ok = False

    model_status = [
        f"{short}:{'已缓存' if is_model_cached(models_dir, mid) else '首次运行自动下载'}"
        for short, mid in MODEL_IDS.items()
    ]
    print("核心模型     : " + ", ".join(model_status))
    return 0 if ok else 2


def format_hms(ms: int) -> str:
    total_sec = max(0, int(round(ms / 1000.0)))
    h, rem = divmod(total_sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def format_srt_time(ms: int) -> str:
    ms = max(0, int(ms))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, millis = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{millis:03d}"


def prepare_wav_16k(input_path: Path, ffmpeg_path: Path, temp_dir: Path) -> Path:
    wav_path = temp_dir / "input_16k_mono.wav"
    cmd = [
        str(ffmpeg_path),
        "-y",
        "-i",
        str(input_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(wav_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not wav_path.is_file():
        raise RuntimeError(f"FFmpeg 解码失败:\n{proc.stderr[-800:]}")
    return wav_path


def resolve_speaker_label(spk_id: int | str, name_map: dict[int, str]) -> str:
    try:
        idx = int(spk_id)
    except (TypeError, ValueError):
        return str(spk_id)
    return name_map.get(idx, f"发言人{idx + 1}")


def extract_utterances(result_item: dict) -> list[Utterance]:
    """从 FunASR 输出字典中提取并清洗有效句段，过滤纯空句。"""
    raw_sentences = result_item.get("sentence_info") or []
    utterances: list[Utterance] = []

    if raw_sentences:
        for s in raw_sentences:
            text = str(s.get("text", "")).strip()
            if not text:
                continue
            start = int(s.get("start", 0) or 0)
            end = int(s.get("end", start) or start)
            spk = s.get("spk", 0)
            utterances.append(Utterance(start=start, end=end, spk=0 if spk is None else spk, text=text))
    else:
        fallback_text = str(result_item.get("text", "")).strip()
        if fallback_text:
            utterances.append(Utterance(start=0, end=0, spk=0, text=fallback_text))

    return utterances


def merge_speaker_turns(
    utterances: list[Utterance], max_gap_ms: int = 3000, max_chars: int = 280
) -> list[Utterance]:
    if not utterances:
        return []
    merged: list[Utterance] = []
    for u in utterances:
        if (
            merged
            and merged[-1].spk == u.spk
            and (u.start - merged[-1].end) <= max_gap_ms
            and (len(merged[-1].text) + len(u.text)) <= max_chars
        ):
            prev = merged[-1]
            sep = (
                " "
                if (
                    prev.text[-1].isascii()
                    and prev.text[-1].isalnum()
                    and u.text[0].isascii()
                    and u.text[0].isalnum()
                )
                else ""
            )
            merged[-1] = Utterance(
                start=prev.start,
                end=max(prev.end, u.end),
                spk=prev.spk,
                text=prev.text + sep + u.text,
            )
        else:
            merged.append(u)
    return merged


def write_outputs(
    input_path: Path,
    utterances: list[Utterance],
    turns: list[Utterance],
    args: argparse.Namespace,
    hotword_count: int,
    name_map: dict[int, str],
) -> list[Path]:
    unique_spks = {t.spk for t in turns}
    if args.output:
        out_txt = Path(args.output).expanduser().resolve()
        out_srt = out_txt.with_suffix(".srt")
    else:
        out_txt = input_path.with_name(f"{input_path.stem}_会议记录.txt")
        out_srt = input_path.with_name(f"{input_path.stem}_会议记录.srt")

    out_txt.parent.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    if args.format in ("txt", "both"):
        header = [
            f"# 会议转写记录：{input_path.name}",
            f"# 模型：SeACo-Paraformer-large + CAM++ 声纹分离 | 检测到发言人数：{len(unique_spks)} | 生效热词：{hotword_count} 条",
            "",
        ]
        body = [
            f"[{format_hms(t.start)}] [{resolve_speaker_label(t.spk, name_map)}] {t.text}"
            for t in turns
        ]
        out_txt.write_text("\n".join(header + body) + "\n", encoding="utf-8")
        written.append(out_txt)

    if args.format in ("srt", "both"):
        blocks = [
            f"{idx}\n{format_srt_time(u.start)} --> {format_srt_time(u.end)}\n"
            f"[{resolve_speaker_label(u.spk, name_map)}] {u.text}\n"
            for idx, u in enumerate(utterances, start=1)
        ]
        out_srt.write_text("\n".join(blocks), encoding="utf-8")
        written.append(out_srt)

    return written


def cmd_transcribe(
    args: argparse.Namespace,
    models_dir: Path | None,
    ffmpeg_path: Path | None,
) -> int:
    input_path = Path(args.input).expanduser().resolve()
    if not input_path.is_file():
        print(f"错误: 找不到输入文件 {input_path}", file=sys.stderr)
        return 2
    if not ffmpeg_path:
        print("错误: 未找到 ffmpeg，请安装 ffmpeg 或通过 --ffmpeg 指定路径。", file=sys.stderr)
        return 2

    apply_cache_env(os.environ, models_dir)
    if not args.use_proxy:
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            os.environ.pop(key, None)

    import torch  # type: ignore
    from funasr import AutoModel  # type: ignore

    device = ("cuda:0" if torch.cuda.is_available() else "cpu") if args.device == "auto" else args.device

    base_hotwords = load_hotwords(HOTWORDS_FILE)
    extra_hotwords = parse_word_list(args.extra_hotwords)
    all_hotwords = dedupe_words([*base_hotwords, *extra_hotwords])
    name_map = {i: name for i, name in enumerate(parse_word_list(args.speaker_names))}

    t0 = time.perf_counter()
    gpu_desc = f" ({torch.cuda.get_device_name(0)})" if device.startswith("cuda") and torch.cuda.is_available() else ""
    print(f"输入文件 : {input_path}")
    print(f"推理设备 : {device}{gpu_desc}")
    print(f"生效热词 : {len(all_hotwords)} 条（常驻 {len(base_hotwords)} + 临时 {len(extra_hotwords)}）")
    if args.speakers:
        print(f"预设人数 : {args.speakers} 人")

    print("正在加载 FunASR 离线模型（SeACo-Paraformer-large + VAD + 标点 + CAM++ 声纹）...")
    model = AutoModel(
        model=resolve_model_ref(models_dir, MODEL_IDS["asr"]),
        vad_model=resolve_model_ref(models_dir, MODEL_IDS["vad"]),
        punc_model=resolve_model_ref(models_dir, MODEL_IDS["punc"]),
        spk_model=resolve_model_ref(models_dir, MODEL_IDS["spk"]),
        device=device,
        disable_update=True,
        disable_pbar=True,
    )
    print(f"模型加载完成 ({time.perf_counter() - t0:.1f}s)，正在转码并识别语音...")

    with tempfile.TemporaryDirectory(prefix="funasr_") as tmp:
        wav_path = prepare_wav_16k(input_path, ffmpeg_path, Path(tmp))
        gen_kwargs = {
            "input": str(wav_path),
            "batch_size_s": args.batch_size_s,
            "hotword": " ".join(all_hotwords),
            "sentence_timestamp": True,
        }
        if args.speakers and args.speakers > 0:
            gen_kwargs["preset_spk_num"] = args.speakers
        res = model.generate(**gen_kwargs)

    utterances = extract_utterances(res[0]) if res else []
    if not utterances:
        print("警告: 未识别到有效语音内容（可能为静音或无语音片段），未生成输出文件。", file=sys.stderr)
        return 1

    turns = utterances if args.no_merge_turns else merge_speaker_turns(utterances)
    written = write_outputs(input_path, utterances, turns, args, len(all_hotwords), name_map)

    unique_spks = {t.spk for t in turns}
    print(f"转写完成！总耗时 {time.perf_counter() - t0:.1f}s，检测到 {len(unique_spks)} 位发言人，共 {len(turns)} 段。")
    for p in written:
        print(f"输出文件 : {p}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="FunASR 离线科研会议转写与热词同步工具")
    p.add_argument("input", nargs="?", help="待转写的音频或视频文件路径")
    p.add_argument("-o", "--output", help="输出文件路径（默认保存在原文件同目录）")
    p.add_argument("--speakers", type=int, default=None, help="已知参会发言人数（如 2），用于提升声纹分离精度")
    p.add_argument("--speaker-names", default="", help="逗号分隔的发言人称呼映射（如 导师,我）")
    p.add_argument("--extra-hotwords", default="", help="本次转写临时追加的热词（逗号分隔）")
    p.add_argument("--format", choices=("txt", "srt", "both"), default="txt", help="输出格式（默认 txt）")
    p.add_argument("--no-merge-turns", action="store_true", help="不合并同一发言人的连续短句，保留逐句时间戳")
    p.add_argument("--batch-size-s", type=int, default=300, help="FunASR 动态批处理时长秒数（默认 300）")
    p.add_argument("--device", default="auto", help="推理设备：auto / cuda:0 / cpu")
    p.add_argument("--python", dest="funasr_python", default=None, help="显式指定已安装 FunASR 的 Python 路径（默认自动发现）")
    p.add_argument("--runtime", default=None, help="显式指定 FunASR 运行时根目录（默认自动发现）")
    p.add_argument("--ffmpeg", default=None, help="显式指定 ffmpeg 可执行文件路径（默认自动发现）")
    p.add_argument("--use-proxy", action="store_true", help="下载模型时保留环境变量代理（默认直连国内 ModelScope）")
    p.add_argument("--check", action="store_true", help="检查本地 FunASR 环境、CUDA GPU、FFmpeg 与模型状态")
    p.add_argument("--list-hotwords", action="store_true", help="列出当前热词库内容")
    p.add_argument("--add-hotwords", default="", help="增量去重写入新热词到 assets/hotwords.txt（逗号分隔）")
    p.add_argument("--group", default="用户校对新增", help="配合 --add-hotwords 使用的分组名称")
    p.add_argument("--sync-to", action="append", default=[], help="可选：新增热词时同步写入其他热词文件路径")
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.list_hotwords:
        return cmd_list_hotwords()
    if args.add_hotwords:
        env_sync = [p for p in os.environ.get("FUNASR_SYNC_HOTWORDS", "").split(os.pathsep) if p.strip()]
        return cmd_add_hotwords(args.add_hotwords, args.group, [*args.sync_to, *env_sync])

    funasr_python = discover_funasr_python(args.funasr_python, args.runtime)
    runtime_dir, models_dir = resolve_runtime_and_models(funasr_python, args.runtime)
    ffmpeg_path = discover_ffmpeg(args.ffmpeg, runtime_dir)

    if funasr_python:
        maybe_reexec_in_funasr_env(funasr_python, models_dir, ffmpeg_path)
        # 切入 FunASR 虚拟环境后重新探测一次（可发现虚拟环境内安装的 imageio_ffmpeg）
        ffmpeg_path = discover_ffmpeg(args.ffmpeg, runtime_dir)

    if args.check:
        return cmd_check(funasr_python, runtime_dir, models_dir, ffmpeg_path)

    if not funasr_python:
        print("错误: 未自动发现本地 FunASR Python 环境，请先安装或通过 --runtime / --python / FUNASR_HOME 指定。", file=sys.stderr)
        return 2

    if not args.input:
        parser.print_help()
        return 2

    return cmd_transcribe(args, models_dir, ffmpeg_path)


if __name__ == "__main__":
    raise SystemExit(main())
