"""Parsing e enriquecimento de lugares, reutilizando o walker da v1."""

from __future__ import annotations

import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import main as v1  # noqa: E402  (reutiliza decode_payload/extrair_lugares/place_from_seed)

decode_payload = v1.decode_payload
find_results_list = v1.find_results_list
place_from_seed = v1.place_from_seed
extrair_lugares = v1.extrair_lugares
pid_from_url = v1.pid_from_url
norm = v1.norm
slug = v1.slug
uf_of = v1.uf_of
safe_pid = v1.safe_pid


def slug_cidade(
    nome: str, uf: str | None, com_uf: bool = False, sufixo: str | None = None
) -> str:
    """Slug da cidade; em multi-UF prefixa a sigla para separar homonimos.

    ``sufixo`` (o termo da busca) separa as pastas das passadas multi-termo.
    """
    base = f"{str(uf).lower()}-{slug(nome)}" if com_uf and uf else slug(nome)
    if sufixo:
        return f"{base}-{slug(sufixo)}"
    return base


CEP_RE = re.compile(r"\b(\d{5}-?\d{3})\b\s*$")
UF_RE = re.compile(r"[,\-]\s*([A-Z]{2})\s*,?\s*(?:\d{5}-?\d{3})?\s*$")
CIDADE_RE = re.compile(r"([^,]+?)\s*[-–]\s*([A-Z]{2})\s*,?\s*(?:\d{5}-?\d{3})?\s*$")
WA_RE = re.compile(r"(?:wa\.me/|api\.whatsapp\.com/send\?phone=)(\d+)")


def find_single_seed(payload):
    """Fallback para buscas que abrem o painel de um unico lugar.

    Nesse formato o seed nao esta na lista de resultados (payload[64]); ele
    aparece em um ramo como payload[0][1][0][14]. Procuramos qualquer lista
    com a assinatura de place seed, sem depender do caminho.
    """
    stack = [(payload, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > 14:
            continue
        if isinstance(node, list):
            if v1.is_place_seed(node):
                return node
            for child in reversed(node):
                if isinstance(child, (list, dict)):
                    stack.append((child, depth + 1))
        elif isinstance(node, dict):
            for child in reversed(list(node.values())):
                if isinstance(child, (list, dict)):
                    stack.append((child, depth + 1))
    return None


def parse_endereco(endereco: str | None) -> dict:
    """Extrai bairro, CEP, cidade e UF de um endereco brasileiro do Maps."""
    result = {
        "bairro": None,
        "cep": None,
        "cidade_endereco": None,
        "uf_endereco": None,
    }
    if not isinstance(endereco, str):
        return result
    text = endereco.strip()
    if not text:
        return result

    cep = CEP_RE.search(text)
    if cep:
        result["cep"] = cep.group(1)

    uf = UF_RE.search(text)
    if uf:
        result["uf_endereco"] = uf.group(1)

    cidade = CIDADE_RE.search(text)
    if cidade:
        result["cidade_endereco"] = cidade.group(1).strip()
        result["uf_endereco"] = result["uf_endereco"] or cidade.group(2)

    if result["cidade_endereco"]:
        city = re.escape(result["cidade_endereco"])
        m = re.search(
            r"-\s*([^,]+?)\s*,\s*" + city + r"\s*[-–]\s*[A-Z]{2}",
            text,
        )
        if m:
            result["bairro"] = m.group(1).strip()
    if not result["bairro"]:
        m = re.search(r"-\s*([^,\-]+)\s*,", text)
        if m:
            result["bairro"] = m.group(1).strip()

    return result


def normalize_phone(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    if text.lower().startswith("0800"):
        digits = re.sub(r"\D", "", text)
        if len(digits) == 11:
            return f"0800 {digits[4:7]}-{digits[7:]}"
        return text
    digits = re.sub(r"\D", "", text)
    if not digits:
        return None
    if len(digits) == 13 and digits.startswith("55"):
        digits = digits[2:]
    if len(digits) == 12 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) in (10, 11):
        ddd, number = digits[:2], digits[2:]
        if len(number) == 9:
            return f"+55 ({ddd}) {number[:5]}-{number[5:]}"
        return f"+55 ({ddd}) {number[:4]}-{number[4:]}"
    return text


def extract_whatsapp(url: str | None) -> str | None:
    if not isinstance(url, str):
        return None
    m = WA_RE.search(url)
    if not m:
        return None
    return normalize_phone(m.group(1))


def enrich_place(place: dict, cidade: str, uf: str) -> dict:
    """Completa bairro/CEP/cidade/UF, normaliza telefone e separa WhatsApp."""
    end = parse_endereco(place.get("endereco"))
    if not place.get("bairro"):
        place["bairro"] = end["bairro"]
    place["cep"] = place.get("cep") or end["cep"]
    place["cidade_endereco"] = place.get("cidade_endereco") or end["cidade_endereco"]
    place["uf_endereco"] = place.get("uf_endereco") or end["uf_endereco"]

    if place.get("cidade_endereco"):
        place["municipio_confere"] = norm(place["cidade_endereco"]) == norm(cidade)
    else:
        place["municipio_confere"] = None

    place["telefone"] = normalize_phone(place.get("telefone"))
    wa = place.get("whatsapp")
    if isinstance(wa, str) and wa.startswith("http"):
        place["whatsapp_url"] = wa
        place["whatsapp"] = extract_whatsapp(wa)
    else:
        place["whatsapp_url"] = place.get("whatsapp_url")
        place["whatsapp"] = normalize_phone(wa) if wa else None

    place["uf"] = uf
    place["cidade_coleta"] = cidade
    return place


def places_from_payload(payload, offset: int) -> list[dict]:
    """Extrai lugares de uma pagina do endpoint, com fallback de lugar unico."""
    page_no = offset // 20 + 1
    places = v1.extrair_lugares(payload, page_no)
    if places:
        for pos, place in enumerate(places):
            place["origem"] = {
                "engine": "endpoint",
                "offset": offset,
                "posicao": pos,
                "lote": page_no,
            }
        return places

    seed = find_single_seed(payload)
    if not seed:
        return []
    place = v1.place_from_seed(seed, page_no, 0)
    if not place:
        return []
    place["origem"] = {
        "engine": "endpoint",
        "offset": offset,
        "posicao": 0,
        "lote": page_no,
        "single": True,
    }
    return [place]
