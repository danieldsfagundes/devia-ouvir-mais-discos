import unicodedata
import re

def _normalizar_texto(texto):
    if not texto:
        return ""
    s = unicodedata.normalize("NFKD", str(texto))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\b(o|os|a|as|the|el|la|los|las)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def _pontuar_candidato(artist_alvo, album_alvo, artist_cand, album_cand):
    a_alvo = _normalizar_texto(artist_alvo)
    t_alvo = _normalizar_texto(album_alvo)
    a_cand = _normalizar_texto(artist_cand)
    t_cand = _normalizar_texto(album_cand)

    score = 0
    if a_alvo and a_cand:
        if a_alvo == a_cand:
            score += 50
        elif a_alvo in a_cand or a_cand in a_alvo:
            score += 30

    if t_alvo and t_cand:
        if t_alvo == t_cand:
            score += 50
        elif t_alvo in t_cand or t_cand in t_alvo:
            score += 30
        else:
            palavras_alvo = set(t_alvo.split())
            palavras_cand = set(t_cand.split())
            if palavras_alvo:
                score += int(25 * (len(palavras_alvo & palavras_cand) / len(palavras_alvo)))
    return score

@st.cache_data(show_spinner=False)
def buscar_capa_album(artist, album, released=None):
    artist_str = str(artist or "").strip()
    album_str = str(album or "").strip()
    if not artist_str and not album_str:
        return None

    # 1. iTunes Search (BR primeiro, com múltiplos candidatos)
    consultas = [f"{artist_str} {album_str}".strip()]
    if album_str.lower().startswith("o "):
        consultas.append(f"{artist_str} {album_str[2:]}".strip())

    melhor_url = None
    melhor_score = 0

    for termo in consultas:
        try:
            url = (
                f"https://itunes.apple.com/search"
                f"?term={urllib.parse.quote(termo)}&entity=album&country=BR&limit=8"
            )
            res = requests.get(url, timeout=4)
            if res.status_code == 200:
                for item in res.json().get("results", []):
                    score = _pontuar_candidato(
                        artist_str,
                        album_str,
                        item.get("artistName", ""),
                        item.get("collectionName", ""),
                    )
                    art = item.get("artworkUrl100", "")
                    if score > melhor_score and art:
                        melhor_score = score
                        melhor_url = (
                            art.replace("100x100bb.jpg", "600x600bb.jpg")
                            .replace("100x100b.jpg", "600x600bb.jpg")
                            .replace("100x100", "600x600")
                        )
        except Exception:
            pass

    if melhor_url and melhor_score >= 55:
        return melhor_url

    # 2. Fallback: MusicBrainz + Cover Art Archive
    try:
        query_mb = f'artist:"{artist_str}" AND release:"{album_str}"'
        url_mb = (
            f"https://musicbrainz.org/ws/2/release-group/"
            f"?query={urllib.parse.quote(query_mb)}&fmt=json&limit=5"
        )
        headers_mb = {"User-Agent": "DeviaOuvirMaisDiscos/1.0 (contato@exemplo.local)"}
        res_mb = requests.get(url_mb, headers=headers_mb, timeout=5)
        if res_mb.status_code == 200:
            grupos = res_mb.json().get("release-groups", [])
            grupos_ordenados = sorted(
                grupos,
                key=lambda g: _pontuar_candidato(
                    artist_str,
                    album_str,
                    " ".join(
                        c.get("name", "") for c in g.get("artist-credit", []) if isinstance(c, dict)
                    ),
                    g.get("title", ""),
                ),
                reverse=True,
            )
            for g in grupos_ordenados[:3]:
                mbid = g.get("id")
                if not mbid:
                    continue
                caa_url = f"https://coverartarchive.org/release-group/{mbid}/front-500"
                check = requests.head(caa_url, allow_redirects=True, timeout=4)
                if check.status_code == 200:
                    return caa_url
    except Exception:
        pass

    return melhor_url