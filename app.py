import streamlit as st
import pandas as pd
import requests
import hashlib
from datetime import datetime, timezone

# ==========================================
# CONFIGURAÇÕES E CONSTANTES
# ==========================================
st.set_page_config(
    page_title="devia ouvir mais discos",
    page_icon="💿",
    layout="wide"
)

SHEET_ID = "1pcXDsu1BlYq5r7ZeXIWmAkr3bM3zwcyqmk53tCKvwzc"
SHEET_GID = "426199618"
CSV_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={SHEET_GID}"
APPS_SCRIPT_URL = "https://script.google.com/macros/s/AKfycbzCSBNBbDg7U4VGGYa6eriu-73tDgFAYHhU_tKaiRI3wKQr6epknsttqK38-mSiOSMtkQ/exec"

COLUMNS = [
    "Artist", "Country", "Album", "Released", "Cover_Rating",
    "Total_Tracks", "Liked_Tracks", "Favorite_Track", "My_Review",
    "Spotify_Link", "Status", "Colecao", "Ultima_Audicao"
]

# ==========================================
# FUNÇÕES DE IDENTIFICAÇÃO ÚNICA (ARTISTA + ÁLBUM + ANO)
# ==========================================
def normalize_year(released_val) -> str:
    """Normaliza o ano de lançamento para string limpa (ex: 1974.0 -> '1974')."""
    if pd.isna(released_val):
        return ""
    s = str(released_val).strip()
    if s.endswith(".0"):
        s = s[:-2]
    return s


def make_album_key(artist: str, album: str, released) -> str:
    """Gera a chave única composta: Artista + Álbum + Ano."""
    a = str(artist).strip().lower()
    al = str(album).strip().lower()
    y = normalize_year(released)
    return f"{a}||{al}||{y}"


def format_album_label(artist: str, album: str, released) -> str:
    """Formata o rótulo visual para seletores e listas: Artista - Álbum (Ano)."""
    y = normalize_year(released)
    if y:
        return f"{str(artist).strip()} - {str(album).strip()} ({y})"
    return f"{str(artist).strip()} - {str(album).strip()}"


def find_album_row(df: pd.DataFrame, artist: str, album: str, released) -> pd.DataFrame:
    """Busca exata usando Artista + Álbum + Ano."""
    target_key = make_album_key(artist, album, released)
    return df[df["_unique_key"] == target_key]


def calculate_final_rating(row) -> float:
    """Calcula a nota final: 80% aproveitamento das faixas + 20% nota da capa (escala 0 a 10)."""
    try:
        total = float(row.get("Total_Tracks", 0) or 0)
        liked = float(row.get("Liked_Tracks", 0) or 0)
        cover = float(row.get("Cover_Rating", 0) or 0)
    except (ValueError, TypeError):
        return 0.0

    if total <= 0:
        return 0.0

    track_score = (liked / total) * 10.0  # 0 a 10
    cover_score = (cover / 5.0) * 10.0    # capa 0-5 convertida para 0-10
    final_score = (track_score * 0.80) + (cover_score * 0.20)
    return round(final_score, 2)


# ==========================================
# CARREGAMENTO E PERSISTÊNCIA (GOOGLE SHEETS)
# ==========================================
@st.cache_data(ttl=300)
def load_data() -> pd.DataFrame:
    df = pd.read_csv(CSV_URL)

    for col in COLUMNS:
        if col not in df.columns:
            df[col] = ""

    df["Artist"] = df["Artist"].fillna("").astype(str).str.strip()
    df["Country"] = df["Country"].fillna("").astype(str).str.strip()
    df["Album"] = df["Album"].fillna("").astype(str).str.strip()
    df["Released"] = df["Released"].apply(normalize_year)
    df["Cover_Rating"] = pd.to_numeric(df["Cover_Rating"], errors="coerce").fillna(0).astype(int)
    df["Total_Tracks"] = pd.to_numeric(df["Total_Tracks"], errors="coerce").fillna(10).astype(int)
    df["Liked_Tracks"] = pd.to_numeric(df["Liked_Tracks"], errors="coerce").fillna(0).astype(int)
    df["Favorite_Track"] = df["Favorite_Track"].fillna("").astype(str).str.strip()
    df["My_Review"] = df["My_Review"].fillna("").astype(str).str.strip()
    df["Spotify_Link"] = df["Spotify_Link"].fillna("Spotify").astype(str).str.strip()
    df["Status"] = df["Status"].fillna("Pendente").astype(str).str.strip()
    df["Colecao"] = df["Colecao"].fillna("Não").astype(str).str.strip()
    df["Ultima_Audicao"] = df["Ultima_Audicao"].fillna("").astype(str).str.strip()

    # Chave única composta (Artista + Álbum + Ano) e rótulo visual
    df["_unique_key"] = df.apply(
        lambda r: make_album_key(r["Artist"], r["Album"], r["Released"]), axis=1
    )
    df["_display_label"] = df.apply(
        lambda r: format_album_label(r["Artist"], r["Album"], r["Released"]), axis=1
    )
    df["Nota_Final"] = df.apply(calculate_final_rating, axis=1)

    return df


def save_to_sheets(action: str, payload: dict) -> bool:
    """Envia atualização ou inserção ao Google Apps Script com chave Artista + Álbum + Ano."""
    data = {
        "action": action,
        "unique_key": make_album_key(
            payload.get("Artist", ""),
            payload.get("Album", ""),
            payload.get("Released", "")
        ),
        **payload
    }
    try:
        response = requests.post(APPS_SCRIPT_URL, json=data, timeout=15)
        if response.status_code == 200:
            st.cache_data.clear()
            return True
        st.error(f"Erro ao salvar na planilha (HTTP {response.status_code}): {response.text}")
        return False
    except Exception as e:
        st.error(f"Falha de conexão com o Google Apps Script: {e}")
        return False


def get_daily_album(df: pd.DataFrame):
    """Seleciona 1 álbum pendente fixo por 24h usando seed UTC."""
    pendentes = df[df["Status"].str.lower() == "pendente"].reset_index(drop=True)
    if pendentes.empty:
        return None
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    seed_int = int(hashlib.sha256(today_utc.encode("utf-8")).hexdigest(), 16)
    idx = seed_int % len(pendentes)
    return pendentes.iloc[idx]


# ==========================================
# INTERFACE PRINCIPAL
# ==========================================
st.title("💿 devia ouvir mais discos")

with st.sidebar:
    st.header("Controles")
    if st.button("🔄 recarregar planilha", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

df = load_data()

# Métricas rápidas
total_discos = len(df)
avaliados_df = df[df["Status"].str.lower() == "avaliado"]
colecao_df = df[df["Colecao"].str.lower() == "sim"]

col1, col2, col3 = st.columns(3)
col1.metric("Total no catálogo", total_discos)
col2.metric("Discos avaliados", len(avaliados_df))
col3.metric("Na minha coleção", len(colecao_df))

aba_dia, aba_avaliar, aba_colecao, aba_catalogo, aba_novo = st.tabs([
    "🎲 Álbum do Dia",
    "✍️ Avaliar / Editar Disco",
    "📀 Minha Coleção",
    "📚 Catálogo Completo",
    "➕ Adicionar Disco"
])

# ------------------------------------------
# ABA 1: ÁLBUM DO DIA (REGRA 24H UTC)
# ------------------------------------------
with aba_dia:
    st.subheader("Sugestão do dia (atualiza a cada 24h UTC)")
    daily = get_daily_album(df)
    if daily is None:
        st.success("Nenhum disco pendente encontrado!")
    else:
        st.markdown(f"### {daily['Artist']} — *{daily['Album']}* ({daily['Released']})")
        st.write(f"**País:** {daily['Country']} | **Na coleção:** {daily['Colecao']}")
        if daily["Spotify_Link"] and daily["Spotify_Link"].startswith("http"):
            st.link_button("🎧 Ouvir no Spotify", daily["Spotify_Link"])

# ------------------------------------------
# ABA 2: AVALIAR / EDITAR DISCO (POR CHAVE ÚNICA)
# ------------------------------------------
with aba_avaliar:
    st.subheader("Selecionar disco para avaliar ou editar")
    opcoes_map = dict(zip(df["_display_label"], df["_unique_key"]))
    escolha_label = st.selectbox(
        "Busque por artista, álbum ou ano:",
        options=list(opcoes_map.keys())
    )

    if escolha_label:
        chave_escolhida = opcoes_map[escolha_label]
        disco = df[df["_unique_key"] == chave_escolhida].iloc[0]

        with st.form("form_editar_disco"):
            st.markdown(f"**Editando:** `{disco['Artist']}` — `{disco['Album']}` (`{disco['Released']}`)")
            c1, c2, c3 = st.columns(3)
            novo_status = c1.selectbox(
                "Status",
                ["Pendente", "Avaliado", "Avaliar Depois"],
                index=["Pendente", "Avaliado", "Avaliar Depois"].index(disco["Status"])
                if disco["Status"] in ["Pendente", "Avaliado", "Avaliar Depois"] else 0
            )
            nova_colecao = c2.selectbox(
                "Na coleção?",
                ["Sim", "Não"],
                index=0 if disco["Colecao"].lower() == "sim" else 1
            )
            nova_capa = c3.slider("Nota da Capa (0 a 5)", 0, 5, int(disco["Cover_Rating"]))

            c4, c5, c6 = st.columns(3)
            total_faixas = c4.number_input("Total de Faixas", min_value=1, max_value=100, value=max(1, int(disco["Total_Tracks"])))
            faixas_curtidas = c5.number_input("Faixas Curtidas", min_value=0, max_value=100, value=int(disco["Liked_Tracks"]))
            faixa_fav = c6.text_input("Faixa Favorita", value=disco["Favorite_Track"])

            review = st.text_area("Minha Resenha", value=disco["My_Review"])
            spotify = st.text_input("Link do Spotify", value=disco["Spotify_Link"])

            if st.form_submit_button("💾 Salvar Alterações", use_container_width=True):
                payload = {
                    "Artist": disco["Artist"],
                    "Country": disco["Country"],
                    "Album": disco["Album"],
                    "Released": disco["Released"],
                    "Cover_Rating": int(nova_capa),
                    "Total_Tracks": int(total_faixas),
                    "Liked_Tracks": int(faixas_curtidas),
                    "Favorite_Track": faixa_fav.strip(),
                    "My_Review": review.strip(),
                    "Spotify_Link": spotify.strip() or "Spotify",
                    "Status": novo_status,
                    "Colecao": nova_colecao,
                    "Ultima_Audicao": datetime.now().strftime("%Y-%m-%d") if novo_status == "Avaliado" else disco["Ultima_Audicao"]
                }
                if save_to_sheets("update", payload):
                    st.success(f"Disco '{disco['Artist']} - {disco['Album']} ({disco['Released']})' atualizado!")
                    st.rerun()

# ------------------------------------------
# ABA 3: MINHA COLEÇÃO
# ------------------------------------------
with aba_colecao:
    st.subheader(f"Minha Coleção ({len(colecao_df)} discos)")
    filtro_col = st.text_input("Filtrar na coleção (artista, álbum ou ano):", key="filtro_col")
    df_col_view = colecao_df.copy()
    if filtro_col:
        termo = filtro_col.lower().strip()
        df_col_view = df_col_view[df_col_view["_display_label"].str.lower().str.contains(termo, na=False)]

    st.dataframe(
        df_col_view[["Artist", "Album", "Released", "Country", "Status", "Nota_Final", "Favorite_Track"]],
        use_container_width=True,
        hide_index=True
    )

# ------------------------------------------
# ABA 4: CATÁLOGO COMPLETO E ESTATÍSTICAS
# ------------------------------------------
with aba_catalogo:
    st.subheader("Catálogo Completo")
    filtro_cat = st.text_input("Buscar no catálogo (artista, álbum ou ano):", key="filtro_cat")
    df_cat_view = df.copy()
    if filtro_cat:
        termo = filtro_cat.lower().strip()
        df_cat_view = df_cat_view[df_cat_view["_display_label"].str.lower().str.contains(termo, na=False)]

    st.dataframe(
        df_cat_view[["Artist", "Album", "Released", "Country", "Status", "Colecao", "Nota_Final"]],
        use_container_width=True,
        hide_index=True
    )

# ------------------------------------------
# ABA 5: ADICIONAR NOVO DISCO
# ------------------------------------------
with aba_novo:
    st.subheader("Cadastrar Novo Disco")
    with st.form("form_novo_disco"):
        n_artist = st.text_input("Artista *")
        n_album = st.text_input("Álbum (sem o ano no nome) *")
        c1, c2, c3 = st.columns(3)
        n_released = c1.text_input("Ano de Lançamento (Released) *", value="2026")
        n_country = c2.text_input("País", value="Brasil")
        n_colecao = c3.selectbox("Já está na coleção?", ["Não", "Sim"])
        n_spotify = st.text_input("Link do Spotify", value="Spotify")

        if st.form_submit_button("➕ Adicionar à Planilha", use_container_width=True):
            if not n_artist.strip() or not n_album.strip() or not n_released.strip():
                st.warning("Preencha Artista, Álbum e Ano de Lançamento.")
            elif not find_album_row(df, n_artist, n_album, n_released).empty:
                st.error(f"O disco '{n_artist} - {n_album} ({normalize_year(n_released)})' já existe na planilha!")
            else:
                payload = {
                    "Artist": n_artist.strip(),
                    "Country": n_country.strip() or "Brasil",
                    "Album": n_album.strip(),
                    "Released": normalize_year(n_released),
                    "Cover_Rating": 0,
                    "Total_Tracks": 10,
                    "Liked_Tracks": 0,
                    "Favorite_Track": "",
                    "My_Review": "",
                    "Spotify_Link": n_spotify.strip() or "Spotify",
                    "Status": "Pendente",
                    "Colecao": n_colecao,
                    "Ultima_Audicao": ""
                }
                if save_to_sheets("add", payload):
                    st.success(f"Disco '{n_artist} - {n_album} ({normalize_year(n_released)})' adicionado!")
                    st.rerun()