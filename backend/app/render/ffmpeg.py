"""FFmpeg video renderer for AI Trend Creator - local, cost-free rendering."""

import asyncio
import concurrent.futures
import hashlib
import json
import logging
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from backend.app.core.config import get_settings
from backend.app.schemas.render import RenderPreset, DEFAULT_RENDER_PRESET

logger = logging.getLogger(__name__)


@dataclass
class RenderConfig:
    """Configuration for video rendering."""
    preset: RenderPreset = field(default_factory=lambda: DEFAULT_RENDER_PRESET)
    width: int = 1080
    height: int = 1920
    fps: int = 30
    target_duration_ms: int = 30000
    background_audio_path: Path | None = None
    background_audio_volume: float = 0.1
    force_cpu: bool = False


@dataclass
class RenderResult:
    """Result of video rendering."""
    video_path: Path
    thumbnail_path: Path
    sha256: str
    duration_ms: int
    width: int
    height: int
    fps: float
    video_codec: str
    audio_codec: str
    file_size_bytes: int
    ffmpeg_cmd: str
    render_time_ms: int


class FFmpegRenderer:
    """FFmpeg-based video renderer with thread pool for Windows compatibility."""

    def __init__(
        self,
        output_dir: Path | None = None,
        config: RenderConfig | None = None,
        project_root: str | None = None,
    ):
        """
        Args:
            output_dir: Directory for rendered videos
            config: Render configuration
            project_root: Project root directory for subprocess cwd (Windows compat)
        """
        import os
        settings = get_settings()
        self._output_dir = output_dir or Path(settings.LOCAL_STORAGE_ROOT) / "exports"
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._config = config or RenderConfig()
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=2)
        self._project_root = project_root or os.getcwd()

    def _run_ffmpeg_sync(self, cmd: list[str], cwd: str | None = None) -> tuple[int, str, str]:
        """Execute FFmpeg synchronously in thread pool."""
        try:
            import os
            if cwd is None:
                cwd = os.getcwd()
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=300,  # 5 min max render
                cwd=cwd,
            )
            return (
                result.returncode,
                result.stdout.decode("utf-8", errors="replace"),
                result.stderr.decode("utf-8", errors="replace"),
            )
        except subprocess.TimeoutExpired:
            return -1, "", "timeout"
        except Exception as e:
            return -1, "", str(e)

    def _run_ffprobe_sync(self, cmd: list[str], cwd: str | None = None) -> tuple[int, str, str]:
        """Execute ffprobe synchronously in thread pool."""
        try:
            import os
            if cwd is None:
                cwd = os.getcwd()
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=30,
                cwd=cwd,
            )
            return (
                result.returncode,
                result.stdout.decode("utf-8", errors="replace"),
                result.stderr.decode("utf-8", errors="replace"),
            )
        except subprocess.TimeoutExpired:
            return -1, "", "timeout"
        except Exception as e:
            return -1, "", str(e)

    def _calculate_sha256(self, file_path: Path) -> str:
        h = hashlib.sha256()
        with file_path.open("rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
        return h.hexdigest()

    async def _probe_duration_ms(self, media_path: Path) -> int:
        """Duração de um arquivo de mídia (ms) via ffprobe."""
        cmd = [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", media_path.as_posix(),
        ]
        loop = asyncio.get_event_loop()
        code, out, err = await loop.run_in_executor(self._executor, self._run_ffprobe_sync, cmd, self._project_root)
        if code != 0 or not out.strip():
            raise RuntimeError(f"ffprobe não leu a duração de {media_path.name}: {err.strip()}")
        return round(float(out.strip()) * 1000)

    async def render_video(
        self,
        scene_files: list[Path],
        audio_path: Path,
        subtitle_path: Path | None = None,
        thumbnail_time_ms: int = 1000,
        output_id: str | None = None,
        scene_durations_ms: list[int] | None = None,
    ) -> RenderResult:
        """
        Render final video from scenes, audio, and optional subtitles.

        A duração final segue a narração real (+ cauda curta); as cenas são reescaladas
        proporcionalmente para cobrir exatamente esse tempo.

        Args:
            scene_files: imagens ou clipes de vídeo de cada cena (em ordem)
            audio_path: narração
            subtitle_path: legenda SRT/ASS opcional
            thumbnail_time_ms: instante da miniatura
            scene_durations_ms: duração planejada de cada cena (proporções); None = iguais
        """
        start_time = time.perf_counter()

        # Um output_id estável permite retry sem criar artefatos duplicados.
        file_id = output_id or uuid.uuid4().hex[:12]
        video_path = self._output_dir / f"render_{file_id}.mp4"
        thumbnail_path = self._output_dir / f"thumb_{file_id}.jpg"

        audio_ms = await self._probe_duration_ms(audio_path)
        cmd = build_render_command(
            scene_files=scene_files,
            audio_path=audio_path,
            subtitle_path=subtitle_path if subtitle_path and subtitle_path.exists() else None,
            output_path=video_path,
            audio_duration_ms=audio_ms,
            scene_durations_ms=scene_durations_ms,
            config=self._config,
        )

        # Log command for reproducibility
        ffmpeg_cmd_str = " ".join(cmd)
        logger.info("Iniciando renderização FFmpeg", extra={
            "scenes": len(scene_files),
            "audio_ms": audio_ms,
            "output": str(video_path),
            "cmd": ffmpeg_cmd_str,
        })

        loop = asyncio.get_event_loop()
        returncode, stdout, stderr = await loop.run_in_executor(
            self._executor,
            self._run_ffmpeg_sync,
            cmd,
            self._project_root,
        )

        render_time_ms = int((time.perf_counter() - start_time) * 1000)

        if returncode != 0:
            logger.error("FFmpeg falhou", extra={"stderr": stderr[-4000:], "cmd": ffmpeg_cmd_str})
            raise RuntimeError(f"FFmpeg falhou (exit {returncode}): {stderr[-2000:]}")

        if not video_path.exists():
            raise RuntimeError(f"FFmpeg não gerou arquivo de saída: {video_path}")

        await self._extract_thumbnail(video_path, thumbnail_path, thumbnail_time_ms)
        video_info = await self._probe_video(video_path)
        sha256 = self._calculate_sha256(video_path)
        file_size = video_path.stat().st_size

        return RenderResult(
            video_path=video_path,
            thumbnail_path=thumbnail_path,
            sha256=sha256,
            duration_ms=video_info["duration_ms"],
            width=video_info["width"],
            height=video_info["height"],
            fps=video_info["fps"],
            video_codec=video_info["video_codec"],
            audio_codec=video_info["audio_codec"],
            file_size_bytes=file_size,
            ffmpeg_cmd=ffmpeg_cmd_str,
            render_time_ms=render_time_ms,
        )

    async def _extract_thumbnail(
        self,
        video_path: Path,
        thumbnail_path: Path,
        time_ms: int,
    ) -> None:
        """Extract thumbnail from video at specified time."""
        time_sec = time_ms / 1000.0
        cmd = [
            "ffmpeg", "-y",
            "-ss", str(time_sec),
            "-i", video_path.as_posix(),
            "-vframes", "1",
            "-vf", f"scale={self._config.width}:{self._config.height}:force_original_aspect_ratio=decrease,pad={self._config.width}:{self._config.height}:(ow-iw)/2:(oh-ih)/2",
            thumbnail_path.as_posix(),
        ]

        loop = asyncio.get_event_loop()
        returncode, stdout, stderr = await loop.run_in_executor(
            self._executor,
            self._run_ffmpeg_sync,
            cmd,
            self._project_root,
        )

        if returncode != 0 or not thumbnail_path.exists():
            logger.warning("Falha ao extrair thumbnail", extra={"stderr": stderr})
            # Create placeholder if extraction fails
            if not thumbnail_path.exists():
                from PIL import Image
                img = Image.new("RGB", (self._config.width, self._config.height), (30, 30, 30))
                img.save(thumbnail_path, "JPEG", quality=85)

    async def _probe_video(self, video_path: Path) -> dict[str, Any]:
        """Return measured ffprobe metadata or raise; never invent QA evidence."""
        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries",
            "stream=codec_type,codec_name,width,height,r_frame_rate,bit_rate:format=duration",
            "-of", "json",
            video_path.as_posix(),
        ]

        loop = asyncio.get_event_loop()
        returncode, stdout, stderr = await loop.run_in_executor(
            self._executor,
            self._run_ffprobe_sync,
            cmd,
            self._project_root,
        )
        if returncode != 0:
            raise RuntimeError(f"ffprobe falhou (exit {returncode}): {stderr.strip()}")

        try:
            probe = json.loads(stdout)
            streams = probe["streams"]
            video = next(stream for stream in streams if stream.get("codec_type") == "video")
            duration_seconds = float(probe["format"]["duration"])
            width = int(video["width"])
            height = int(video["height"])
            video_codec = str(video["codec_name"])
        except (KeyError, TypeError, ValueError, StopIteration, json.JSONDecodeError) as exc:
            raise RuntimeError("ffprobe retornou metadados de vídeo incompletos") from exc

        frame_rate = str(video.get("r_frame_rate", "0/1"))
        numerator, denominator = frame_rate.split("/", maxsplit=1)
        fps = float(numerator) / float(denominator) if float(denominator) else 0.0
        audio = next(
            (stream for stream in streams if stream.get("codec_type") == "audio"),
            None,
        )
        audio_bitrate_kbps = None
        if audio and audio.get("bit_rate"):
            audio_bitrate_kbps = round(int(audio["bit_rate"]) / 1000)

        return {
            "width": width,
            "height": height,
            "fps": fps,
            "video_codec": video_codec,
            "audio_codec": audio.get("codec_name") if audio else None,
            "duration_ms": round(duration_seconds * 1000),
            "has_audio": audio is not None,
            "audio_bitrate_kbps": audio_bitrate_kbps,
        }

    async def health_check(self) -> bool:
        """Check if FFmpeg and ffprobe are available."""
        try:
            for cmd in [["ffmpeg", "-version"], ["ffprobe", "-version"]]:
                loop = asyncio.get_event_loop()
                returncode, stdout, stderr = await loop.run_in_executor(
                    self._executor,
                    self._run_ffmpeg_sync if cmd[0] == "ffmpeg" else self._run_ffprobe_sync,
                    cmd,
                )
                if returncode != 0:
                    return False
            return True
        except Exception:
            return False

    async def close(self) -> None:
        """Close thread pool."""
        self._executor.shutdown(wait=True)


VIDEO_SUFFIXES = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
TAIL_MS = 400  # respiro depois da última palavra
PROGRESS_BAR_HEIGHT = 10


def allocate_durations(weights_ms: list[int] | None, count: int, total_ms: int) -> list[int]:
    """Distribui `total_ms` entre as cenas proporcionalmente aos pesos (soma exata)."""
    if count <= 0:
        return []
    weights = [max(1, int(w)) for w in (weights_ms or [])][:count]
    if len(weights) != count:
        weights = [1] * count
    total_weight = sum(weights)
    durations = [int(total_ms * w / total_weight) for w in weights]
    durations[-1] += total_ms - sum(durations)  # arredondamento vai para a última cena
    return durations


def escape_filter_path(path: Path) -> str:
    """Caminho dentro de um filtro do FFmpeg (subtitles=...): escapa ':' e aspas (Windows)."""
    return path.as_posix().replace(":", "\\:").replace("'", "\\'")


def build_render_command(
    *,
    scene_files: list[Path],
    audio_path: Path,
    subtitle_path: Path | None,
    output_path: Path,
    audio_duration_ms: int,
    scene_durations_ms: list[int] | None,
    config: "RenderConfig",
) -> list[str]:
    """Monta o comando FFmpeg (função pura, testável sem executar o FFmpeg)."""
    if not scene_files:
        raise ValueError("Nenhuma cena para renderizar")
    w, h, fps = config.width, config.height, config.fps
    total_ms = audio_duration_ms + TAIL_MS
    durations = allocate_durations(scene_durations_ms, len(scene_files), total_ms)

    inputs: list[str] = []
    filters: list[str] = []
    cover = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
    for i, (scene_file, dur_ms) in enumerate(zip(scene_files, durations)):
        dur_s = f"{dur_ms / 1000:.3f}"
        if scene_file.suffix.lower() in VIDEO_SUFFIXES:
            # Clipe: repete se for mais curto que a cena; o áudio do clipe é descartado.
            inputs += ["-stream_loop", "-1", "-t", dur_s, "-i", scene_file.as_posix()]
            filters.append(
                f"[{i}:v]{cover},fps={fps},trim=duration={dur_s},setpts=PTS-STARTPTS[v{i}]"
            )
        else:
            # Imagem: preencher a tela e aplicar zoom lento (Ken Burns).
            frames = max(1, round(dur_ms / 1000 * fps))
            inputs += ["-i", scene_file.as_posix()]
            filters.append(
                f"[{i}:v]{cover},zoompan=z='min(zoom+0.0008,1.12)':"
                f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps},"
                f"trim=duration={dur_s},setpts=PTS-STARTPTS[v{i}]"
            )

    audio_idx = len(scene_files)
    inputs += ["-i", audio_path.as_posix()]

    n = len(scene_files)
    if n > 1:
        filters.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[vcat]")
        current = "[vcat]"
    else:
        current = "[v0]"

    # Barra de progresso no topo (cresce com o tempo do vídeo)
    total_s = f"{total_ms / 1000:.3f}"
    filters.append(f"color=c=white@0.9:s={w}x{PROGRESS_BAR_HEIGHT}:r={fps}[bar]")
    filters.append(f"{current}[bar]overlay=x='-W+W*t/{total_s}':y=0:shortest=1[vbar]")
    current = "[vbar]"

    if subtitle_path is not None:
        filters.append(f"{current}subtitles='{escape_filter_path(subtitle_path)}'[vsub]")
        current = "[vsub]"

    # Áudio: narração + silêncio até o fim da cauda
    filters.append(f"[{audio_idx}:a]apad[aout]")

    preset = config.preset
    return [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", ";".join(filters),
        "-map", current,
        "-map", "[aout]",
        "-t", total_s,
        "-c:v", preset.video_codec,
        *preset.video_codec_params,
        "-c:a", preset.audio_codec,
        "-b:a", preset.audio_bitrate,
        "-r", str(preset.fps),
        "-pix_fmt", preset.pixel_format,
        "-movflags", preset.movflags,
        output_path.as_posix(),
    ]
