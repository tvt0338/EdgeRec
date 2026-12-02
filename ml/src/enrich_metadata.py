from __future__ import annotations

import argparse
import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from ml.src.config import (
    ANDROID_ASSETS,
    ANDROID_MOVIES_FILE,
    EXPORTS_DIR,
    EXPORTS_MOVIES_FILE,
    PROCESSED_DIR,
    ServeConfig,
    TMDB_CACHE_FILE,
    TMDB_KEY_FILE,
    TmdbConfig,
)

try:
    from tqdm import tqdm
except ImportError:  # pragma: no cover
    tqdm = None

YEAR_SUFFIX_RE = re.compile(r"\s*\((\d{4})\)\s*$")
PAREN_ALT_RE = re.compile(r"\(([^()]+)\)")
TRAILING_ARTICLE_RE = re.compile(
    r"^(.+),\s*(The|An|A|Les|La|Le|L'|Il|Lo|I|Gli|El|Los|Las|Das|Der|Die|De|Het|Os|As|O)$",
    re.IGNORECASE,
)


class _RateLimiter:
    """Thread-safe pacing and shared 429 backoff across concurrent TMDB workers."""

    def __init__(self, min_interval: float) -> None:
        self._min_interval = max(0.0, min_interval)
        self._lock = threading.Lock()
        self._next_allowed = 0.0

    def wait(self) -> None:
        if self._min_interval <= 0.0:
            return
        with self._lock:
            now = time.monotonic()
            delay = self._next_allowed - now
            if delay > 0:
                self._next_allowed += self._min_interval
            else:
                self._next_allowed = now + self._min_interval
                delay = 0.0
        if delay > 0:
            time.sleep(delay)

    def push_back(self, seconds: float) -> None:
        with self._lock:
            target = time.monotonic() + max(0.5, seconds)
            if target > self._next_allowed:
                self._next_allowed = target


class _TmdbSessionPool:
    """Thread-local HTTP Keep-Alive connection pool for fast TMDB requests."""

    def __init__(self, cfg: TmdbConfig) -> None:
        self._cfg = cfg
        parsed = urllib.parse.urlsplit(cfg.api_base.rstrip("/"))
        self._scheme = parsed.scheme or "https"
        self._host = parsed.hostname or "api.themoviedb.org"
        self._port = parsed.port or (443 if self._scheme == "https" else 80)
        self._base_path = parsed.path.rstrip("/")
        self._use_urllib = bool(urllib.request.getproxies())
        self._local = threading.local()

    def _get_conn(self) -> http.client.HTTPConnection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            if self._scheme == "https":
                conn = http.client.HTTPSConnection(self._host, self._port, timeout=self._cfg.timeout)
            else:
                conn = http.client.HTTPConnection(self._host, self._port, timeout=self._cfg.timeout)
            self._local.conn = conn
        return conn

    def _reset_conn(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            self._local.conn = None

    def get_json(
        self,
        endpoint: str,
        params: dict[str, Any],
        auth: tuple[str, str],
        limiter: _RateLimiter,
        *,
        allow_404: bool = False,
    ) -> dict[str, Any]:
        kind, secret = auth
        query = dict(params)
        headers = {
            "Accept": "application/json",
            "User-Agent": "EdgeRec/0.1",
            "Connection": "keep-alive",
        }
        if kind == "bearer":
            headers["Authorization"] = f"Bearer {secret}"
        else:
            query["api_key"] = secret

        qs = urllib.parse.urlencode(query)
        rel_path = f"{self._base_path}/{endpoint.lstrip('/')}?{qs}"

        for attempt in range(self._cfg.max_retries + 1):
            limiter.wait()
            if self._use_urllib:
                url = f"{self._scheme}://{self._host}:{self._port}{rel_path}"
                req = urllib.request.Request(url, headers=headers, method="GET")
                try:
                    with urllib.request.urlopen(req, timeout=self._cfg.timeout) as resp:
                        return json.loads(resp.read().decode("utf-8"))
                except urllib.error.HTTPError as err:
                    if allow_404 and err.code == 404:
                        return {}
                    if err.code in (401, 403):
                        raise RuntimeError(
                            f"TMDB từ chối xác thực (HTTP {err.code}). Kiểm tra lại {TMDB_KEY_FILE}."
                        ) from err
                    if err.code == 429 and attempt < self._cfg.max_retries:
                        ra = err.headers.get("Retry-After")
                        wait = float(ra) if ra and ra.isdigit() else (1.5 * (attempt + 1))
                        limiter.push_back(wait)
                        continue
                    if err.code >= 500 and attempt < self._cfg.max_retries:
                        time.sleep(1.0 * (attempt + 1))
                        continue
                    raise RuntimeError(f"TMDB HTTP {err.code}: {err.reason}") from err
                except (urllib.error.URLError, TimeoutError) as err:
                    if attempt < self._cfg.max_retries:
                        time.sleep(1.0 * (attempt + 1))
                        continue
                    raise RuntimeError(f"Lỗi kết nối TMDB: {err}") from err
            else:
                try:
                    conn = self._get_conn()
                    conn.request("GET", rel_path, headers=headers)
                    resp = conn.getresponse()
                    raw = resp.read()
                    if resp.will_close:
                        self._reset_conn()
                    if allow_404 and resp.status == 404:
                        return {}
                    if resp.status in (401, 403):
                        raise RuntimeError(
                            f"TMDB từ chối xác thực (HTTP {resp.status}). Kiểm tra lại {TMDB_KEY_FILE}."
                        )
                    if resp.status == 429 and attempt < self._cfg.max_retries:
                        ra = resp.getheader("Retry-After")
                        wait = float(ra) if ra and ra.isdigit() else (1.5 * (attempt + 1))
                        limiter.push_back(wait)
                        continue
                    if resp.status >= 500 and attempt < self._cfg.max_retries:
                        time.sleep(1.0 * (attempt + 1))
                        continue
                    if resp.status >= 400:
                        raise RuntimeError(f"TMDB HTTP {resp.status}: {resp.reason}")
                    return json.loads(raw.decode("utf-8"))
                except (http.client.HTTPException, OSError, TimeoutError) as err:
                    self._reset_conn()
                    if attempt < self._cfg.max_retries:
                        time.sleep(0.5 * (attempt + 1))
                        continue
                    raise RuntimeError(f"Lỗi kết nối TMDB: {err}") from err
        return {}


def load_tmdb_auth(key_file: Path = TMDB_KEY_FILE) -> tuple[str, str]:
    """Load TMDB v3 API key or v4 Bearer token from key_file without exposing it."""
    if not key_file.is_file():
        raise FileNotFoundError(
            f"Không tìm thấy {key_file}. Hãy tạo file chứa TMDB API key hoặc Read Access Token."
        )
    token = ""
    for raw_line in key_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line and not line.startswith("eyJ"):
            _, rhs = line.split("=", 1)
            line = rhs.strip()
        token = line.strip("\"' ")
        if token:
            break
    if not token:
        raise ValueError(f"File {key_file} đang trống. Hãy dán TMDB API key vào dòng đầu tiên.")
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
        return ("bearer", token)
    if token.startswith("eyJ") or len(token) > 64:
        return ("bearer", token)
    return ("api_key", token)


def _normalize_article(title: str) -> str:
    m = TRAILING_ARTICLE_RE.match(title.strip())
    if not m:
        return title.strip()
    body, article = m.group(1).strip(), m.group(2).strip()
    if article.endswith("'"):
        return f"{article}{body}"
    return f"{article} {body}"


def title_candidates(raw_title: str, explicit_year: int | None = None) -> tuple[list[str], int | None]:
    """Extract release year and ordered search-title candidates from a MovieLens title."""
    title = raw_title.strip()
    year = explicit_year
    ym = YEAR_SUFFIX_RE.search(title)
    if ym:
        if year is None:
            year = int(ym.group(1))
        title = title[: ym.start()].strip()

    alts = [a.strip() for a in PAREN_ALT_RE.findall(title)]
    main_without_paren = PAREN_ALT_RE.sub("", title).strip()
    main_without_paren = re.sub(r"\s{2,}", " ", main_without_paren)

    raw_variants: list[str] = []
    if main_without_paren:
        raw_variants.append(_normalize_article(main_without_paren))
        raw_variants.append(main_without_paren)
    for alt in alts:
        cleaned_alt = re.sub(r"^(?:a\.k\.a\.?|aka)\s+", "", alt, flags=re.IGNORECASE).strip()
        if cleaned_alt:
            raw_variants.append(_normalize_article(cleaned_alt))
            raw_variants.append(cleaned_alt)
    if title:
        raw_variants.append(_normalize_article(title))
        raw_variants.append(title)

    seen: set[str] = set()
    candidates: list[str] = []
    for v in raw_variants:
        key = v.lower()
        if v and key not in seen:
            seen.add(key)
            candidates.append(v)
    return candidates, year


def _parse_release_year(result: dict[str, Any]) -> int | None:
    rd = str(result.get("release_date") or "").strip()
    if len(rd) >= 4 and rd[:4].isdigit():
        return int(rd[:4])
    return None


def pick_best_result(results: list[dict[str, Any]], target_year: int | None) -> dict[str, Any] | None:
    """Rank TMDB search results by year proximity, poster availability, and popularity."""
    if not results:
        return None

    def score(idx_item: tuple[int, dict[str, Any]]) -> float:
        idx, r = idx_item
        s = max(0.0, 10.0 - idx * 1.5)
        ry = _parse_release_year(r)
        if target_year is not None and ry is not None:
            diff = abs(ry - target_year)
            if diff == 0:
                s += 100.0
            elif diff == 1:
                s += 55.0
            elif diff <= 3:
                s += 10.0
            else:
                s -= 25.0
        if r.get("poster_path"):
            s += 25.0
        if str(r.get("overview") or "").strip():
            s += 10.0
        pop = float(r.get("popularity") or 0.0)
        s += min(pop, 50.0) * 0.1
        return s

    _, best = max(enumerate(results), key=score)
    return best


def fetch_tmdb_movie_by_id(
    tmdb_id: int,
    language: str,
    auth: tuple[str, str],
    pool: _TmdbSessionPool,
    limiter: _RateLimiter,
) -> dict[str, Any]:
    return pool.get_json(
        f"movie/{tmdb_id}",
        {"language": language},
        auth,
        limiter,
        allow_404=True,
    )


TMDB_GENRE_MAP: dict[str, str] = {
    "Action": "Action",
    "Adventure": "Adventure",
    "Animation": "Animation",
    "Comedy": "Comedy",
    "Crime": "Crime",
    "Documentary": "Documentary",
    "Drama": "Drama",
    "Family": "Children's",
    "Fantasy": "Fantasy",
    "History": "Drama",
    "Horror": "Horror",
    "Music": "Musical",
    "Mystery": "Mystery",
    "Romance": "Romance",
    "Science Fiction": "Sci-Fi",
    "TV Movie": "Drama",
    "Thriller": "Thriller",
    "War": "War",
    "Western": "Western",
}


def fetch_tmdb_trailer(
    tmdb_id: int,
    auth: tuple[str, str],
    cfg: TmdbConfig,
    pool: _TmdbSessionPool,
    limiter: _RateLimiter,
) -> tuple[str, str]:
    """Fetch YouTube trailer key and watch URL from TMDB (streaming only, never downloads)."""
    lang_attempts: list[str | None] = [cfg.language]
    if cfg.fallback_language and cfg.fallback_language not in lang_attempts:
        lang_attempts.append(cfg.fallback_language)
    lang_attempts.append(None)

    candidates: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for lang in lang_attempts:
        params: dict[str, Any] = {"language": lang} if lang else {}
        data = pool.get_json(f"movie/{tmdb_id}/videos", params, auth, limiter, allow_404=True)
        for v in data.get("results") or []:
            if str(v.get("site") or "").lower() != "youtube":
                continue
            key = str(v.get("key") or "").strip()
            if not key or key in seen_keys:
                continue
            seen_keys.add(key)
            candidates.append(v)
        # Stop early once we have an official YouTube Trailer.
        if any(str(v.get("type") or "").lower() == "trailer" and v.get("official") for v in candidates):
            break

    if not candidates:
        return "", ""

    def _rank(v: dict[str, Any]) -> tuple[int, int, int]:
        vtype = str(v.get("type") or "").lower()
        type_score = 3 if vtype == "trailer" else (2 if vtype == "teaser" else 1)
        official_score = 1 if v.get("official") else 0
        lang_score = 1 if str(v.get("iso_639_1") or "").lower() in {"vi", "en"} else 0
        return (type_score, official_score, lang_score)

    best = max(candidates, key=_rank)
    key = str(best.get("key") or "").strip()
    return key, (f"https://www.youtube.com/watch?v={key}" if key else "")


def search_tmdb_candidates(
    query: str,
    auth: tuple[str, str],
    cfg: TmdbConfig,
    pool: _TmdbSessionPool,
    limiter: _RateLimiter,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Search TMDB by user-entered movie name and return candidate matches."""
    clean_q = query.strip()
    if not clean_q:
        return []
    data = pool.get_json(
        "search/movie",
        {
            "query": clean_q,
            "language": cfg.language,
            "include_adult": str(cfg.include_adult).lower(),
        },
        auth,
        limiter,
    )
    results = data.get("results") or []
    if not results and cfg.fallback_language and cfg.fallback_language != cfg.language:
        data = pool.get_json(
            "search/movie",
            {
                "query": clean_q,
                "language": cfg.fallback_language,
                "include_adult": str(cfg.include_adult).lower(),
            },
            auth,
            limiter,
        )
        results = data.get("results") or []

    out: list[dict[str, Any]] = []
    for r in results[:limit]:
        tmdb_id = r.get("id")
        if not tmdb_id:
            continue
        poster_path = str(r.get("poster_path") or "").strip()
        poster_url = f"{cfg.image_base.rstrip('/')}{poster_path}" if poster_path else ""
        out.append(
            {
                "tmdbId": int(tmdb_id),
                "localTitle": str(r.get("title") or "").strip(),
                "originalTitle": str(r.get("original_title") or r.get("title") or "").strip(),
                "year": _parse_release_year(r),
                "releaseDate": str(r.get("release_date") or "").strip(),
                "posterUrl": poster_url,
                "overview": str(r.get("overview") or "").strip(),
                "voteAverage": round(float(r.get("vote_average") or 0.0), 2),
                "popularity": round(float(r.get("popularity") or 0.0), 2),
            }
        )
    return out


def fetch_tmdb_full_movie(
    tmdb_id: int,
    auth: tuple[str, str],
    cfg: TmdbConfig,
    pool: _TmdbSessionPool,
    limiter: _RateLimiter,
) -> dict[str, Any] | None:
    """Fetch complete TMDB metadata, poster, genres, and YouTube trailer for a confirmed tmdb_id."""
    vi_data = fetch_tmdb_movie_by_id(tmdb_id, cfg.language, auth, pool, limiter)
    en_data = (
        fetch_tmdb_movie_by_id(tmdb_id, cfg.fallback_language, auth, pool, limiter)
        if cfg.fallback_language and cfg.fallback_language != cfg.language
        else {}
    )
    primary = vi_data if vi_data and vi_data.get("id") else en_data
    if not primary or not primary.get("id"):
        return None

    overview = str((vi_data or {}).get("overview") or "").strip()
    overview_lang = cfg.language if overview else ""
    if not overview:
        overview = str((en_data or {}).get("overview") or "").strip()
        overview_lang = cfg.fallback_language if overview else ""

    poster_path = str((vi_data or {}).get("poster_path") or (en_data or {}).get("poster_path") or "").strip()
    poster_url = f"{cfg.image_base.rstrip('/')}{poster_path}" if poster_path else ""
    local_title = str((vi_data or {}).get("title") or (en_data or {}).get("title") or "").strip()
    en_title = str((en_data or {}).get("title") or (primary.get("original_title") or local_title)).strip()
    year = _parse_release_year(primary) or _parse_release_year(en_data or {})

    # Map TMDB genres (use English genre names for canonical MovieLens mapping)
    raw_genres = (en_data or primary).get("genres") or []
    mapped_genres: list[str] = []
    for g in raw_genres:
        name = str(g.get("name") or "").strip()
        canon = TMDB_GENRE_MAP.get(name, name)
        if canon and canon not in mapped_genres:
            mapped_genres.append(canon)
    if not mapped_genres:
        mapped_genres = ["Drama"]

    trailer_key, trailer_url = fetch_tmdb_trailer(tmdb_id, auth, cfg, pool, limiter)
    dataset_title = f"{en_title} ({year})" if year else en_title

    return {
        "tmdbId": int(primary["id"]),
        "title": dataset_title,
        "originalTitle": str(primary.get("original_title") or en_title).strip(),
        "localTitle": local_title,
        "year": year,
        "genres": mapped_genres,
        "overview": overview,
        "overviewLang": overview_lang,
        "posterUrl": poster_url,
        "voteAverage": round(float(primary.get("vote_average") or 0.0), 2),
        "trailerKey": trailer_key,
        "trailerUrl": trailer_url,
    }


def search_tmdb_movie(
    raw_title: str,
    explicit_year: int | None,
    auth: tuple[str, str],
    cfg: TmdbConfig,
    pool: _TmdbSessionPool,
    limiter: _RateLimiter,
) -> dict[str, Any] | None:
    """Search TMDB for a MovieLens title, trying year-constrained then unconstrained queries."""
    candidates, year = title_candidates(raw_title, explicit_year)
    if not candidates:
        return None

    queries: list[tuple[str, int | None]] = []
    if year is not None:
        for cand in candidates:
            queries.append((cand, year))
    queries.append((candidates[0], None))
    if len(candidates) > 1:
        queries.append((candidates[1], None))

    for query_title, query_year in queries:
        params: dict[str, Any] = {
            "query": query_title,
            "language": cfg.language,
            "include_adult": str(cfg.include_adult).lower(),
        }
        if query_year is not None:
            params["year"] = query_year
        data = pool.get_json("search/movie", params, auth, limiter)
        results = data.get("results") or []
        best = pick_best_result(results, year)
        if best is not None:
            return best
    return None


def enrich_single_movie(
    movie: dict[str, Any],
    existing_entry: dict[str, Any] | None,
    auth: tuple[str, str],
    cfg: TmdbConfig,
    pool: _TmdbSessionPool,
    limiter: _RateLimiter,
) -> dict[str, Any]:
    """Fetch or upgrade metadata for one movie in cfg.language with fallback_language overview."""
    hit: dict[str, Any] | None = None
    existing_overview = ""
    existing_lang = ""
    if existing_entry and existing_entry.get("status") == "ok" and existing_entry.get("tmdbId"):
        existing_overview = str(existing_entry.get("overview") or "").strip()
        existing_lang = str(existing_entry.get("overviewLang") or existing_entry.get("lang") or "")
        by_id = fetch_tmdb_movie_by_id(int(existing_entry["tmdbId"]), cfg.language, auth, pool, limiter)
        if by_id and by_id.get("id"):
            hit = by_id

    if hit is None:
        hit = search_tmdb_movie(str(movie["title"]), movie.get("year"), auth, cfg, pool, limiter)

    if hit is None:
        return {
            "status": "not_found",
            "lang": cfg.language,
            "overviewLang": "",
            "tmdbId": None,
            "matchedTitle": "",
            "localTitle": "",
            "posterUrl": "",
            "overview": "",
            "voteAverage": 0.0,
        }

    tmdb_id = hit.get("id")
    overview = str(hit.get("overview") or "").strip()
    overview_lang = cfg.language if overview else ""

    if not overview and existing_overview:
        overview = existing_overview
        overview_lang = existing_lang or cfg.fallback_language

    if not overview and tmdb_id and cfg.fallback_language and cfg.fallback_language != cfg.language:
        fb = fetch_tmdb_movie_by_id(int(tmdb_id), cfg.fallback_language, auth, pool, limiter)
        fb_overview = str(fb.get("overview") or "").strip() if fb else ""
        if fb_overview:
            overview = fb_overview
            overview_lang = cfg.fallback_language
        if not hit.get("poster_path") and fb and fb.get("poster_path"):
            hit["poster_path"] = fb["poster_path"]

    poster_path = str(hit.get("poster_path") or "").strip()
    poster_url = f"{cfg.image_base.rstrip('/')}{poster_path}" if poster_path else str(
        (existing_entry or {}).get("posterUrl") or ""
    )
    local_title = str(hit.get("title") or "").strip()
    original_title = str(hit.get("original_title") or local_title).strip()

    return {
        "status": "ok",
        "lang": cfg.language,
        "overviewLang": overview_lang,
        "tmdbId": tmdb_id,
        "matchedTitle": original_title,
        "localTitle": local_title,
        "posterUrl": poster_url,
        "overview": overview,
        "voteAverage": round(float(hit.get("vote_average") or (existing_entry or {}).get("voteAverage") or 0.0), 2),
    }


def load_tmdb_cache(cache_path: Path = TMDB_CACHE_FILE) -> dict[str, dict[str, Any]]:
    if not cache_path.is_file():
        return {}
    try:
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def save_tmdb_cache(cache: dict[str, dict[str, Any]], cache_path: Path = TMDB_CACHE_FILE) -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def apply_cache_to_catalog(catalog: dict[str, Any], cache: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], int]:
    """Merge cached TMDB posterUrl, overview, localTitle, and voteAverage into catalog movies."""
    movies = catalog.get("movies") or []
    poster_count = 0
    vi_overview_count = 0
    any_overview_count = 0
    for m in movies:
        entry = cache.get(str(m.get("movieId")))
        if entry and entry.get("status") == "ok":
            if entry.get("tmdbId"):
                m["tmdbId"] = int(entry["tmdbId"])
            if entry.get("overview"):
                m["overview"] = str(entry["overview"])
            if entry.get("overviewLang"):
                m["overviewLang"] = str(entry["overviewLang"])
            if entry.get("localTitle"):
                m["localTitle"] = str(entry["localTitle"])
            if entry.get("posterUrl"):
                m["posterUrl"] = str(entry["posterUrl"])
            if entry.get("trailerKey"):
                m["trailerKey"] = str(entry["trailerKey"])
            if entry.get("trailerUrl"):
                m["trailerUrl"] = str(entry["trailerUrl"])
            if entry.get("voteAverage") is not None:
                m["voteAverage"] = round(float(entry["voteAverage"]), 2)
        if str(m.get("posterUrl") or "").strip():
            poster_count += 1
        if str(m.get("overview") or "").strip():
            any_overview_count += 1
            if str(m.get("overviewLang") or "").lower().startswith("vi"):
                vi_overview_count += 1

    catalog["posterNote"] = (
        f"TMDB metadata: {poster_count}/{len(movies)} poster · "
        f"{vi_overview_count}/{len(movies)} overview tiếng Việt ({any_overview_count} tổng)."
    )
    return catalog, poster_count


def _load_source_catalog() -> dict[str, Any]:
    for path in (EXPORTS_MOVIES_FILE, ANDROID_MOVIES_FILE):
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    raise FileNotFoundError(
        "Chưa có movies.json. Chạy trước: python -m ml.src.export_model"
    )


def _save_catalog(catalog: dict[str, Any], sync_android: bool) -> None:
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    text = json.dumps(catalog, ensure_ascii=False, indent=2)
    EXPORTS_MOVIES_FILE.write_text(text, encoding="utf-8")
    if sync_android:
        ANDROID_ASSETS.mkdir(parents=True, exist_ok=True)
        ANDROID_MOVIES_FILE.write_text(text, encoding="utf-8")


def run(
    *,
    limit: int | None = None,
    retry_missing: bool = False,
    refresh: bool = False,
    language: str | None = None,
    workers: int | None = None,
    sync_android: bool | None = None,
) -> None:
    cfg = TmdbConfig()
    if language:
        cfg.language = language
    if workers is not None and workers >= 1:
        cfg.workers = workers
    serve_cfg = ServeConfig()
    do_sync_android = serve_cfg.sync_android_assets if sync_android is None else sync_android

    auth = load_tmdb_auth(TMDB_KEY_FILE)
    catalog = _load_source_catalog()
    cache = {} if refresh else load_tmdb_cache(TMDB_CACHE_FILE)

    movies = catalog.get("movies") or []
    pending: list[tuple[dict[str, Any], dict[str, Any] | None]] = []
    for m in movies:
        mid = str(m["movieId"])
        cached = cache.get(mid)
        if cached is None:
            pending.append((m, None))
        elif cached.get("status") != "ok":
            if retry_missing:
                pending.append((m, cached))
        elif cached.get("lang") != cfg.language:
            pending.append((m, cached))

    if limit is not None and limit >= 0:
        pending = pending[:limit]

    print(
        f"TMDB enrich ({cfg.language}, fallback {cfg.fallback_language}): "
        f"tổng {len(movies)} phim · đã cache {len(cache)} · "
        f"cần cập nhật {len(pending)} phim ({cfg.workers} luồng).",
        flush=True,
    )

    fetched = 0
    matched = 0
    vi_count = 0
    pool = _TmdbSessionPool(cfg)
    limiter = _RateLimiter(cfg.request_delay)

    def _task(item: tuple[dict[str, Any], dict[str, Any] | None]) -> tuple[str, dict[str, Any]]:
        movie, prev = item
        entry = enrich_single_movie(movie, prev, auth, cfg, pool, limiter)
        return str(movie["movieId"]), entry

    pbar = tqdm(total=len(pending), desc="TMDB") if tqdm is not None and pending else None
    ex = ThreadPoolExecutor(max_workers=max(1, cfg.workers)) if pending else None
    try:
        if pending and ex is not None:
            futures = [ex.submit(_task, item) for item in pending]
            for idx, fut in enumerate(as_completed(futures), start=1):
                mid, entry = fut.result()
                cache[mid] = entry
                fetched += 1
                if entry["status"] == "ok":
                    matched += 1
                    if str(entry.get("overviewLang") or "").lower().startswith("vi"):
                        vi_count += 1
                if pbar is not None:
                    pbar.update(1)
                if idx % cfg.save_every == 0:
                    save_tmdb_cache(cache, TMDB_CACHE_FILE)
                    updated_catalog, _ = apply_cache_to_catalog(catalog, cache)
                    _save_catalog(updated_catalog, do_sync_android)
                    if pbar is None:
                        print(f"  Đã xử lý {idx}/{len(pending)} (khớp {matched}, tiếng Việt {vi_count})...", flush=True)
    except KeyboardInterrupt:
        print("\nĐã tạm dừng theo yêu cầu. Đang lưu tiến độ hiện tại...", flush=True)
    finally:
        if ex is not None:
            ex.shutdown(wait=False, cancel_futures=True)
        if pbar is not None:
            pbar.close()
        save_tmdb_cache(cache, TMDB_CACHE_FILE)
        updated_catalog, poster_count = apply_cache_to_catalog(catalog, cache)
        _save_catalog(updated_catalog, do_sync_android)

    target_msg = f"{EXPORTS_MOVIES_FILE} & {ANDROID_MOVIES_FILE}" if do_sync_android else str(EXPORTS_MOVIES_FILE)
    print(
        f"Hoàn tất enrich: xử lý {fetched} phim (khớp {matched}, overview tiếng Việt mới {vi_count}) · "
        f"{poster_count}/{len(movies)} phim có poster → {target_msg}",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Enrich MovieLens catalog with TMDB posters and Vietnamese overviews.")
    parser.add_argument("--limit", type=int, default=None, help="Chỉ gọi API tối đa N phim cần cập nhật.")
    parser.add_argument("--retry-missing", action="store_true", help="Thử tìm lại các phim trước đó not_found.")
    parser.add_argument("--refresh", action="store_true", help="Bỏ qua cache cũ và gọi lại toàn bộ.")
    parser.add_argument("--language", type=str, default=None, help="Ngôn ngữ TMDB (mặc định vi-VN).")
    parser.add_argument("--workers", type=int, default=None, help="Số luồng gọi API song song (mặc định 8).")
    parser.add_argument(
        "--no-android-sync",
        action="store_true",
        help="Chỉ cập nhật ml/data/exports/movies.json cho web local, chưa ghi sang android/assets.",
    )
    args = parser.parse_args()
    run(
        limit=args.limit,
        retry_missing=args.retry_missing,
        refresh=args.refresh,
        language=args.language,
        workers=args.workers,
        sync_android=False if args.no_android_sync else None,
    )


if __name__ == "__main__":
    main()
