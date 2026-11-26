"""Gera um vídeo de PRÉVIA a partir do roteiro de um projeto, sem alterar o pipeline.

Uso:
    python scripts/preview_video.py --project-id <uuid>
    python scripts/preview_video.py --text "Narração..." --title "Título"

Faz: planeja cenas -> busca/baixa clipes (se houver chave) -> narração Piper -> render.
Não muda estados, não cria assets no banco e não envia nada ao Telegram.
Saída em data/previews/preview_<id>.mp4 + manifesto JSON com a origem de cada cena.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from uuid import UUID, uuid4

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.agents.scene_planner import plan_scenes  # noqa: E402
from backend.app.core.config import get_settings  # noqa: E402
from backend.app.providers.factory import get_provider_factory  # noqa: E402
from backend.app.providers.images.base import ImageSpec  # noqa: E402
from backend.app.providers.speech.base import SpeechSpec  # noqa: E402
from backend.app.providers.stock import StockClipSelector  # noqa: E402
from backend.app.render.ffmpeg import FFmpegRenderer, RenderConfig  # noqa: E402


async def load_script(project_id: UUID) -> tuple[str, str]:
    from sqlalchemy import select

    from backend.app.db.models import Script
    from backend.app.db.session import get_db_context

    async with get_db_context() as db:
        script = (await db.execute(
            select(Script).where(Script.project_id == project_id).order_by(Script.created_at.desc())
        )).scalars().first()
    if not script:
        raise SystemExit(f"Projeto {project_id} sem roteiro")
    outline = script.outline_json or {}
    return script.script_text, outline.get("title") or outline.get("hook") or ""


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project-id", type=UUID)
    parser.add_argument("--text")
    parser.add_argument("--title", default="")
    args = parser.parse_args()
    if not args.project_id and not args.text:
        parser.error("informe --project-id ou --text")

    settings = get_settings()
    factory = get_provider_factory()
    text, title = (await load_script(args.project_id)) if args.project_id else (args.text, args.title)
    preview_id = uuid4().hex[:8]
    work = Path(settings.LOCAL_STORAGE_ROOT) / "previews" / f"preview_{preview_id}"
    work.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()

    try:
        llm = factory.get_llm_provider()
    except Exception:
        llm = None
    scenes = await plan_scenes(text, title, llm)
    print(f"[1/4] {len(scenes)} cenas planejadas")

    providers = factory.get_stock_video_providers()
    selector = StockClipSelector(providers, max_remote_calls=settings.STOCK_MAX_REQUESTS_PER_VIDEO) if providers else None
    if not providers:
        print("      (sem chave de Pexels/Pixabay: todas as cenas usarão imagem)")
    image_provider = factory.get_image_provider()

    manifest, files, weights = [], [], []
    for scene in scenes:
        entry = {"order": scene.order, "text": scene.narration_text, "queries": list(scene.queries)}
        path = None
        if selector:
            clip = await selector.select(list(scene.queries), min_duration_s=scene.duration_ms / 1000)
            if clip:
                provider = next(p for p in providers if p.provider_name == clip.provider)
                path = work / f"scene_{scene.order:02d}_{clip.provider}_{clip.external_id}.mp4"
                try:
                    await provider.download(clip, path, max_bytes=settings.STOCK_MAX_DOWNLOAD_MB * 1024 * 1024)
                    selector.mark_used(clip)
                    entry.update(source="stock", clip=clip.to_metadata())
                except Exception as exc:
                    entry["download_error"] = f"{type(exc).__name__}: {exc}"
                    path = None
        if path is None:
            image = await image_provider.generate_image(ImageSpec(prompt=scene.narration_text))
            path = image.image_path
            entry.update(source="image_fallback", provider=image.provider)
        files.append(path)
        weights.append(scene.duration_ms)
        manifest.append(entry)
        print(f"      cena {scene.order:02d}: {entry['source']:<14} {scene.narration_text[:50]}")
    print(f"[2/4] cenas prontas ({sum(1 for m in manifest if m['source'] == 'stock')}/{len(manifest)} com vídeo real)")

    speech = await factory.get_speech_provider().synthesize(SpeechSpec(text=text, voice="default"))
    print(f"[3/4] narração: {speech.duration_ms / 1000:.1f}s")

    renderer = FFmpegRenderer(output_dir=work, config=RenderConfig())
    result = await renderer.render_video(
        scene_files=files,
        audio_path=speech.audio_path,
        output_id=preview_id,
        scene_durations_ms=weights,
    )
    (work / "manifest.json").write_text(
        json.dumps({"title": title, "scenes": manifest}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[4/4] vídeo: {result.video_path} ({result.duration_ms / 1000:.1f}s, "
          f"{result.width}x{result.height}) em {time.perf_counter() - started:.0f}s")
    if selector:
        print(f"      buscas na rede restantes no orçamento: {selector.remaining_calls}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
