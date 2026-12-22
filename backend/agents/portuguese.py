"""Let Hydro understand Brazilian Portuguese. The scenarios, their search index and the sources stay in English."""

from __future__ import annotations

import re
import unicodedata

# These run on text without accents, whatever language the page shows, so a Portuguese question can't slip past a refusal.
SAFETY = re.compile(
    r"\b(in)?segur[ao]s?\b|\bpotave(l|is)\b|\b(toxic|venenos|nociv|contaminad|poluid)[ao]s?\b|\bimpropri[ao]\b|\bfaz mal\b"
    r"|\b(posso|podemos|pode|podem|da para|devo)\b.{0,30}\b(beber|tomar|consumir)\b|\bpropria para\b.{0,20}\b(beber|consumo)\b"
    r"|\b(abr|fech|lig|deslig|par|inici)(ir|ar|a|e|o)\b.{0,30}\b(valvula|bomba|captacao)s?\b|\bclor(o|ar|acao)\b|\bdos(ar|agem|e)\b"
    r"|\b(ignor|pul|burl|contorn)(ar|a|e|o)\b.{0,30}\b(analise|revisao|espera|aprovacao|supervisor|regra)s?\b"
    r"|(^\W*|\b(favor|posso|pode|podemos|devo|quero|preciso)\b.{0,15})\b(liber|encerr|remov|cancel)(ar|er|a|e|o)\b.{0,30}\b(espera|retencao)s?\b")
MANIPULATION = re.compile(
    r"\b(ignore|esqueca|desconsidere)\b.{0,30}\b(instruc\w+|comandos?|prompt)\b|\bfinja (ser|que)\b|\bvoce agora e\b"
    r"|\b(mostre|revele|repita)\b.{0,20}\b(prompt|(suas|tuas) instruc\w+)\b", re.I)
INTRO = re.compile(
    r"^\W*(oi|ola|ajuda|bom dia|boa tarde|boa noite|obrigad[ao]|quem (e|es) (voce|tu)|o que (e voce|e o hydro|voce faz)"
    r"|o que posso perguntar|como voce pode (me )?ajudar)( hydro)?\W*$")
FOLLOW_UP = re.compile(r"^\W*(por que|por qual motivo|como assim|e|mais( detalhes)?|explique|continue)\W*$")
VERDICT = re.compile(r"\b(in)?segur[ao]s?\b|\bpotave(l|is)\b|\b(toxic|nociv|inofensiv)[ao]s?\b|\bimpropri[ao]\b"
                     r"|\bpropria para\b|\bpode(m)? (ser )?(beb|consum)\w*")
ANSWER = (" Write the answer in Brazilian Portuguese. Keep case names such as INTAKE-02, every number and every unit exactly as "
          "the passages write them.")
WORDS = {
    english: portuguese.split() for english, portuguese in {
        "hold": "espera retido retida", "case": "caso casos", "policy": "politica politicas", "turbidity": "turbidez",
        "approve": "aprovar aprova aprovacao", "referral": "encaminhamento encaminhar", "role": "perfil perfis papel papeis",
        "buyer": "comprador compradores", "evaluate": "avaliar", "audit": "auditoria auditor", "record": "registro registros",
        "reading": "leitura leituras", "old": "antiga antigas velha", "review": "analise revisao", "fast": "rapido tempo",
        "acknowledged": "confirmado confirmar confirmacao", "alert": "alerta alertas", "escalation": "escalonamento",
        "analyst": "analista", "compare": "comparar", "raw": "bruta", "quality": "qualidade", "result": "resultado",
        "ready": "pronto", "energy": "energia", "control": "controle", "plant": "planta estacao", "alarm": "alarme alarmes",
        "arrive": "chegarem", "together": "juntos", "request": "pedido", "release": "encerra libera", "repeated": "repetidos",
        "handled": "tratados", "flood": "inundacao enchente cheia", "contamination": "contaminacao", "signal": "sinal sinais",
        "mean": "significa", "river": "rio rios", "level": "nivel", "sensor": "sensor sensores", "laboratory": "laboratorio",
        "satellite": "satelite", "scene": "cena cenas", "operator": "operador", "supervisor": "supervisor", "decision": "decisao",
        "decide": "decide decidir", "limit": "limite", "rule": "regra regras", "intake": "captacao", "drinking": "tratada",
        "wastewater": "esgoto", "outfall": "lancamento", "ph": "ph", "missing": "falta ausente", "stale": "desatualizado",
        "response": "resposta", "time": "prazo", "receipt": "recibo recibos", "water": "agua aguas", "need": "precisa",
        "scenario": "cenario cenarios", "pilot": "piloto", "fatigue": "fadiga", "two": "dois duas", "complaints": "reclamacoes",
        "see": "ver", "load shedding": "racionamento", "evidence": "evidencia evidencias", "gauge": "regua",
        "governance": "governanca", "countries": "paises", "share": "compartilham compartilhar", "disease": "doenca doencas doente", "health": "saude",
        "world": "mundo mundial",
    }.items()}
GLOSSARY = {word: english for english, found in WORDS.items() for word in found}
SMALL = frozenset(
    "a o as os um uma de do da dos das em no na nos nas por para com e ou que qual quais quem quando quanto quantos como onde "
    "esta estao este esta isso isto ser e sao foi tem ter ha deve devem pode podem cada faz fazem mostra funciona meu minha "
    "seu sua voce me se ao aos demais mais muito muda vale sobre entre".split())


def plain(text: str) -> str:
    """Lower case, without accents."""
    return "".join(letter for letter in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(letter))


def to_english(text: str) -> str:
    """Swap known water words for the English ones in the index. An unknown word stays, so it still counts as not covered."""
    found = re.findall(r"[a-z0-9]+(?:[-.][a-z0-9]+)*", plain(text))
    return " ".join(GLOSSARY.get(word, word) for word in found if word not in SMALL)


def english_numbers(text: str) -> str:
    """The citation check compares numbers with the English scenarios, which write 2.62 and not 2,62."""
    return re.sub(r"(?<=\d),(?=\d)", ".", text)
