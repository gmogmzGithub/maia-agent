"""FFmpeg adapter for asynchronous conversion of capture video."""

import json
import subprocess

from datalayer import capture_video as videos

INPUT_OPTIONS = [
    "-protocol_whitelist",
    "file",
    "-format_whitelist",
    "mov,matroska,webm",
]
INVALID_VIDEO = "No pudimos leer el video. Prueba con otro MP4, MOV o WebM."
TOO_LONG = "El video debe durar como máximo dos minutos."


def probe(path):
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            *INPUT_OPTIONS,
            "-select_streams",
            "V:0",
            "-show_entries",
            "format=duration:stream=width,height,duration",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=20,
    )
    return json.loads(result.stdout)


def transcode(source, target):
    try:
        input_info = probe(source)
        stream = next(iter(input_info.get("streams", [])), None)
        if not stream or stream["width"] * stream["height"] > 9_000_000:
            raise ValueError(INVALID_VIDEO)
        duration = stream.get("duration", input_info.get("format", {}).get("duration", "N/A"))
        if duration != "N/A" and float(duration) > videos.MAX_DURATION:
            raise ValueError(TOO_LONG)
        scale = (
            "scale=w='min(iw,if(gte(iw,ih),1280,720))':"
            "h='min(ih,if(gte(iw,ih),720,1280))':"
            "force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1"
        )
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-filter_threads",
                "2",
                "-threads",
                "2",
                *INPUT_OPTIONS,
                "-i",
                str(source),
                "-map",
                "0:V:0",
                "-map",
                "0:a:0?",
                "-map_metadata",
                "-1",
                "-map_chapters",
                "-1",
                "-t",
                str(videos.MAX_DURATION + 1),
                "-vf",
                scale,
                "-fpsmax",
                "30",
                "-pix_fmt",
                "yuv420p",
                "-c:v",
                "libx264",
                "-threads",
                "2",
                "-preset",
                "fast",
                "-crf",
                "23",
                "-maxrate",
                "1500k",
                "-bufsize",
                "2500k",
                "-c:a",
                "aac",
                "-ac",
                "2",
                "-b:a",
                "96k",
                "-movflags",
                "+faststart",
                str(target),
            ],
            check=True,
            capture_output=True,
            timeout=360,
        )
        output = probe(target)
        if float(output["streams"][0]["duration"]) > videos.MAX_DURATION:
            raise ValueError(TOO_LONG)
        if not 0 < target.stat().st_size <= videos.MAX_OUTPUT:
            raise ValueError("El video comprimido supera 25 MB. Prueba con un clip más corto.")
    except (subprocess.SubprocessError, KeyError, IndexError, json.JSONDecodeError) as exc:
        raise ValueError(INVALID_VIDEO) from exc


def maintain():
    videos.maintain(transcode)
