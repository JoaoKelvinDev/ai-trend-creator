"""Histórias de teste da Etapa 10 (escritas à mão). Na 10C o diretor (LLM) gera cenas assim."""

from backend.app.render.explainer.engine import Actor, LabelItem, PropItem, Scene


def golpe() -> list[Scene]:
    """Formato: golpe passo a passo."""
    v, g, a = 31, 47, 22  # sementes do elenco (vítima, golpista, atendente)
    return [
        Scene("sala", "Seu telefone toca. É o banco dizendo que sua conta foi invadida.", variant=5,
              actors=[Actor("usuario", v, 0.3, "idle", actions=[(0.35, "surprised"), (0.75, "worried")]),
                      Actor("golpista", g, 0.78, "sneaky", enter="walk_right", flip=True,
                            emotes=[(0.55, "dinheiro")])],
              props=[PropItem("celular", 0.5, 0.36, 200, 0.05, "pop", "shake")],
              labels=[LabelItem("URGENTE", 0.7, 0.2, 0.45)], impacts=[0.35]),
        Scene("sala", "Do outro lado, uma voz calma pede para você confirmar seus dados.", variant=5,
              actors=[Actor("usuario", v, 0.3, "think"),
                      Actor("golpista", g, 0.75, "idle", flip=True, speaking=True)],
              labels=[LabelItem("SEUS DADOS", 0.5, 0.22, 0.4)], camera="close:1"),
        Scene("sala", "Depois pede o código que chegou por mensagem. Parece seguro, né?", variant=5,
              actors=[Actor("usuario", v, 0.3, "typing", actions=[(0.6, "shrug")]),
                      Actor("golpista", g, 0.75, "sneaky", flip=True, actions=[(0.7, "wink")])],
              props=[PropItem("celular", 0.5, 0.38, 200, 0.05, "pop", "pulse")],
              labels=[LabelItem("CÓDIGO: 4821", 0.62, 0.24, 0.3, 54)], camera="push_in"),
        Scene("data_center", "Com esse código, o golpista entra na sua conta e faz um Pix em segundos.", variant=3,
              actors=[Actor("golpista", g, 0.3, "typing", enter="pop", actions=[(0.55, "laugh")],
                            moves=[(0.6, 0.42)])],
              props=[PropItem("dinheiro", 0.72, 0.26, 200, 0.3, "drop", "float"),
                     PropItem("grafico_queda", 0.74, 0.45, 220, 0.6, "pop", "shake")],
              impacts=[0.62], transition="slide"),
        Scene("banco", "Lembre: o banco nunca pede código, senha ou transferência por telefone.", variant=2,
              actors=[Actor("atendente", a, 0.3, "idle", speaking=True, actions=[(0.55, "stop")]),
                      Actor("usuario", v, 0.74, "facepalm", flip=True, actions=[(0.6, "idle")],
                            emotes=[(0.7, "ideia")])],
              props=[PropItem("escudo", 0.5, 0.42, 200, 0.5, "pop", "pulse")],
              labels=[LabelItem("NUNCA", 0.25, 0.26, 0.2, 70)], transition="flash"),
        Scene("estudio", "Desligou? Ligue você para o número do cartão. Segue o TecSimples pra não cair em golpe.",
              variant=0, actors=[Actor("usuario", v, 0.3, "cheer", enter="pop"),
                                 Actor("atendente", a, 0.72, "wave", flip=True, actions=[(0.5, "wink")])],
              follow_card=True, transition="zoom"),
    ]


def investigacao() -> list[Scene]:
    """Formato: investigação."""
    d, p, u, h = 58, 61, 73, 84
    return [
        Scene("delegacia", "Uma conta de rede social foi roubada. O detetive começa pela pista.", variant=4,
              actors=[Actor("detetive", d, 0.28, "think", moves=[(0.45, 0.4)], actions=[(0.75, "point_up")]),
                      Actor("policial", p, 0.76, "hands_hips", flip=True)],
              labels=[LabelItem("CASO 42", 0.25, 0.2, 0.15)],
              props=[PropItem("alerta", 0.78, 0.3, 160, 0.3, "pop", "pulse")]),
        Scene("cafe", "A vítima entrou na conta usando o wi-fi grátis de um café.", variant=6,
              actors=[Actor("usuario", u, 0.33, "typing", emotes=[(0.2, "coracao")]),
                      Actor("hacker", h, 0.8, "sneaky", enter="walk_right", flip=True)],
              props=[PropItem("notebook", 0.33, 0.55, 190, 0.05, "pop")],
              labels=[LabelItem("WI-FI GRÁTIS", 0.58, 0.36, 0.35)], transition="slide"),
        Scene("cafe", "Só que, na mesma mesa, alguém criou um wi-fi falso com o mesmo nome.", variant=6,
              actors=[Actor("usuario", u, 0.33, "typing"),
                      Actor("hacker", h, 0.78, "idle", flip=True, speaking=True, actions=[(0.65, "laugh")])],
              labels=[LabelItem("REDE FALSA", 0.55, 0.28, 0.4, 66)], camera="close:1"),
        Scene("data_center", "Tudo que a vítima digitou passou primeiro pelo computador dele.", variant=6,
              actors=[Actor("hacker", h, 0.35, "typing", actions=[(0.55, "cheer")])],
              props=[PropItem("chave", 0.72, 0.25, 180, 0.2, "slide", "float"),
                     PropItem("email_alerta", 0.72, 0.42, 190, 0.5, "pop", "shake")],
              impacts=[0.5], transition="flash"),
        Scene("delegacia", "Caso resolvido: o culpado foi a rede pública sem proteção.", variant=4,
              actors=[Actor("detetive", d, 0.3, "idle", speaking=True, actions=[(0.5, "point_up")]),
                      Actor("policial", p, 0.74, "surprised", flip=True, actions=[(0.55, "cheer")])],
              props=[PropItem("cadeado_aberto", 0.72, 0.28, 190, 0.3, "pop", "shake")],
              labels=[LabelItem("CULPADO", 0.28, 0.24, 0.45, 70)], camera="push_in", impacts=[0.45],
              transition="slide"),
        Scene("estudio", "Em rede aberta, use dados móveis ou VPN. Segue o TecSimples.", variant=1,
              actors=[Actor("dev", 92, 0.3, "wave", enter="pop"), Actor("detetive", d, 0.72, "wink", flip=True)],
              props=[PropItem("escudo", 0.5, 0.42, 160, 0.4, "pop", "pulse")], follow_card=True, transition="zoom"),
    ]


def leigo() -> list[Scene]:
    """Formato: explicando pro leigo."""
    c, dv, e, r = 105, 117, 121, 133
    return [
        Scene("escritorio", "O chefe pergunta: afinal, o que é essa tal de inteligência artificial?", variant=4,
              actors=[Actor("chefe", c, 0.3, "shrug", enter="walk_left"),
                      Actor("dev", dv, 0.74, "idle", flip=True, actions=[(0.6, "think")])],
              labels=[LabelItem("IA ???", 0.3, 0.24, 0.5, 70)]),
        Scene("escritorio", "O dev explica: é um programa que aprendeu com milhões de exemplos.", variant=4,
              actors=[Actor("chefe", c, 0.3, "think"), Actor("dev", dv, 0.74, "idle", flip=True, speaking=True)],
              props=[PropItem("chip_ia", 0.5, 0.3, 220, 0.25, "pop", "pulse")], camera="push_in"),
        Scene("escola", "Do mesmo jeito que você aprendeu a ler vendo muitas palavras.", variant=5,
              actors=[Actor("estudante", e, 0.3, "think", actions=[(0.6, "cheer")], emotes=[(0.55, "ideia")]),
                      Actor("dev", dv, 0.74, "point_up", flip=True)],
              transition="slide"),
        Scene("escritorio", "Mas ela não pensa como gente. Ela chuta a resposta mais provável.", variant=4,
              actors=[Actor("robo", r, 0.74, "idle", enter="walk_right", flip=True, speaking=True),
                      Actor("chefe", c, 0.3, "surprised")],
              props=[PropItem("grafico_alta", 0.5, 0.28, 200, 0.4, "pop")],
              labels=[LabelItem("PROBABILIDADE", 0.5, 0.17, 0.55, 54)], impacts=[0.05], transition="flash"),
        Scene("escritorio", "Então posso demitir todo mundo? Calma, chefe. Ela ainda erra bastante.", variant=4,
              actors=[Actor("chefe", c, 0.3, "cheer", actions=[(0.5, "sad")]),
                      Actor("robo", r, 0.74, "shrug", flip=True, actions=[(0.5, "facepalm")])],
              props=[PropItem("alerta", 0.5, 0.3, 200, 0.5, "pop", "shake")], camera="close:0", impacts=[0.5]),
        Scene("estudio", "Entendeu? Segue o TecSimples.", variant=2,
              actors=[Actor("robo", r, 0.3, "wave", enter="pop"), Actor("dev", dv, 0.72, "laugh", flip=True)],
              follow_card=True, transition="zoom"),
    ]


STORIES = {"golpe": golpe, "investigacao": investigacao, "leigo": leigo}
