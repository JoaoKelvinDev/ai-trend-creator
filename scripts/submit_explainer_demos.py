"""Envia os vídeos de teste da Etapa 10B para aprovação no Telegram (fluxo real).

Uso: python scripts/submit_explainer_demos.py [golpe investigacao leigo]
Registra cada vídeo como projeto, roda a checagem de qualidade e envia os três ao mesmo tempo.
O processo fica aguardando as decisões (até APPROVAL_WAIT_TIMEOUT_SECONDS). Aprovado = pacote
exportado em data/exports + aviso no Telegram. Sem resposta = continua pendente.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.application.explainer import ExplainerSubmission, submit_explainer_for_approval  # noqa: E402
from backend.app.core.config import get_settings  # noqa: E402
from backend.app.providers.factory import get_provider_factory  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from explainer_stories import STORIES  # noqa: E402

DEMOS = {
    "golpe": dict(
        title="O golpe do falso atendente do banco",
        hook="Seu telefone toca. É o banco dizendo que sua conta foi invadida.",
        caption="O banco NUNCA pede código, senha ou transferência por telefone. Salva e manda pra quem precisa ver 👀",
        hashtags=("#golpe", "#pix", "#seguranca", "#tecsimples", "#dicas"),
        story_format="golpe_passo_a_passo",
    ),
    "investigacao": dict(
        title="Quem roubou a conta? O caso do wi-fi grátis",
        hook="Uma conta de rede social foi roubada. O detetive começa pela pista.",
        caption="Wi-fi grátis pode ser uma armadilha. Em rede aberta, use dados móveis ou VPN 🔐",
        hashtags=("#wifi", "#hacker", "#seguranca", "#tecsimples", "#tecnologia"),
        story_format="investigacao",
    ),
    "leigo": dict(
        title="O que é IA? Explicado pro chefe",
        hook="O chefe pergunta: afinal, o que é essa tal de inteligência artificial?",
        caption="IA não pensa como gente: ela chuta a resposta mais provável. Marca aquele chefe 😅",
        hashtags=("#ia", "#inteligenciaartificial", "#tecnologia", "#tecsimples", "#explicado"),
        story_format="explicando_pro_leigo",
    ),
}


async def main(names: list[str]) -> int:
    if not get_settings().TELEGRAM_ENABLED:
        print("TELEGRAM_ENABLED=false: nada será enviado.")
        return 1
    out = Path("data/previews/tecsimples")
    subs = []
    for name in names:
        video = out / f"demo_{name}.mp4"
        narration = " ".join(scene.narration for scene in STORIES[name]())
        subs.append(ExplainerSubmission(video_path=video, narration=narration, topic_key=f"demo-{name}", **DEMOS[name]))

    provider = get_provider_factory().get_approval_provider()
    await provider.start()  # um único polling para os três envios
    results = await asyncio.gather(*(submit_explainer_for_approval(s) for s in subs), return_exceptions=True)
    for name, res in zip(names, results):
        print(f"{name}: {'ERRO ' + repr(res) if isinstance(res, Exception) else 'projeto ' + str(res)}")
    await provider.stop()
    return 0 if not any(isinstance(r, Exception) for r in results) else 1


if __name__ == "__main__":
    chosen = sys.argv[1:] or list(DEMOS)
    raise SystemExit(asyncio.run(main(chosen)))
