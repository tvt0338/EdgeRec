package com.edgerec.app.data

import com.edgerec.app.BuildConfig
import com.edgerec.app.data.local.MovieEntity
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import kotlin.math.abs

data class TmdbCandidate(
    val tmdbId: Int,
    val localTitle: String,
    val originalTitle: String,
    val year: Int?,
    val posterUrl: String,
    val overview: String,
    val voteAverage: Double,
    val isDuplicate: Boolean = false,
    val duplicateReason: String = "",
)

data class TmdbFullMovie(
    val tmdbId: Int,
    val datasetTitle: String,
    val originalTitle: String,
    val localTitle: String,
    val year: Int?,
    val genres: String,
    val overview: String,
    val overviewLang: String,
    val posterUrl: String,
    val voteAverage: Double,
    val trailerKey: String,
    val trailerUrl: String,
)

data class DuplicateCheckResult(
    val isDuplicate: Boolean,
    val reason: String,
    val matchedMovie: MovieEntity? = null,
)

object TmdbClient {
    private const val API_BASE = "https://api.themoviedb.org/3"
    private const val IMAGE_BASE = "https://image.tmdb.org/t/p/w500"

    private val GENRE_MAP = mapOf(
        "Action" to "Action",
        "Adventure" to "Adventure",
        "Animation" to "Animation",
        "Comedy" to "Comedy",
        "Crime" to "Crime",
        "Documentary" to "Documentary",
        "Drama" to "Drama",
        "Family" to "Children's",
        "Fantasy" to "Fantasy",
        "History" to "Drama",
        "Horror" to "Horror",
        "Music" to "Musical",
        "Mystery" to "Mystery",
        "Romance" to "Romance",
        "Science Fiction" to "Sci-Fi",
        "TV Movie" to "Drama",
        "Thriller" to "Thriller",
        "War" to "War",
        "Western" to "Western",
    )

    fun defaultApiKey(): String = BuildConfig.TMDB_API_KEY.trim()

    fun searchMovies(
        query: String,
        apiKey: String = defaultApiKey(),
        existingMovies: List<MovieEntity> = emptyList(),
        limit: Int = 8,
    ): List<TmdbCandidate> {
        val clean = query.trim()
        if (clean.isEmpty()) return emptyList()
        val token = apiKey.trim()
        require(token.isNotEmpty()) {
            "Tính năng tìm kiếm phim hiện đang tạm bảo trì. Vui lòng thử lại sau."
        }

        val qEnc = URLEncoder.encode(clean, "UTF-8")
        var json = getJson("$API_BASE/search/movie?query=$qEnc&language=vi-VN&include_adult=false", token)
        var arr = json.optJSONArray("results")
        if (arr == null || arr.length() == 0) {
            json = getJson("$API_BASE/search/movie?query=$qEnc&language=en-US&include_adult=false", token)
            arr = json.optJSONArray("results")
        }
        if (arr == null) return emptyList()

        val out = mutableListOf<TmdbCandidate>()
        for (i in 0 until minOf(arr.length(), limit)) {
            val r = arr.getJSONObject(i)
            val tmdbId = r.optInt("id", 0)
            if (tmdbId <= 0) continue
            val localTitle = r.optString("title", "").trim()
            val originalTitle = r.optString("original_title", localTitle).trim().ifEmpty { localTitle }
            val year = parseYear(r.optString("release_date", ""))
            val posterPath = r.optString("poster_path", "").trim()
            val posterUrl = if (posterPath.isNotEmpty()) "$IMAGE_BASE$posterPath" else ""
            val dup = checkDuplicate(
                tmdbId = tmdbId,
                title = originalTitle,
                localTitle = localTitle,
                year = year,
                existingMovies = existingMovies,
            )
            out.add(
                TmdbCandidate(
                    tmdbId = tmdbId,
                    localTitle = localTitle,
                    originalTitle = originalTitle,
                    year = year,
                    posterUrl = posterUrl,
                    overview = r.optString("overview", "").trim(),
                    voteAverage = r.optDouble("vote_average", 0.0),
                    isDuplicate = dup.isDuplicate,
                    duplicateReason = dup.reason,
                ),
            )
        }
        return out
    }

    fun fetchFullMovie(tmdbId: Int, apiKey: String = defaultApiKey()): TmdbFullMovie? {
        val token = apiKey.trim()
        require(token.isNotEmpty()) {
            "Tính năng đóng góp phim hiện đang tạm bảo trì. Vui lòng thử lại sau."
        }

        val viJson = runCatching { getJson("$API_BASE/movie/$tmdbId?language=vi-VN", token) }.getOrNull()
        val enJson = runCatching { getJson("$API_BASE/movie/$tmdbId?language=en-US", token) }.getOrNull()
        val primary = viJson?.takeIf { it.optInt("id", 0) > 0 } ?: enJson?.takeIf { it.optInt("id", 0) > 0 }
        if (primary == null) return null

        val viOverview = viJson?.optString("overview", "")?.trim().orEmpty()
        val enOverview = enJson?.optString("overview", "")?.trim().orEmpty()
        val overview = viOverview.ifEmpty { enOverview }
        val overviewLang = when {
            viOverview.isNotEmpty() -> "vi-VN"
            enOverview.isNotEmpty() -> "en-US"
            else -> ""
        }

        val posterPath = viJson?.optString("poster_path", "")?.trim().orEmpty()
            .ifEmpty { enJson?.optString("poster_path", "")?.trim().orEmpty() }
        val posterUrl = if (posterPath.isNotEmpty()) "$IMAGE_BASE$posterPath" else ""

        val localTitle = viJson?.optString("title", "")?.trim().orEmpty()
            .ifEmpty { primary.optString("title", "").trim() }
        val enTitle = enJson?.optString("title", "")?.trim().orEmpty()
            .ifEmpty { primary.optString("original_title", localTitle).trim() }
        val year = parseYear(primary.optString("release_date", ""))
            ?: parseYear(enJson?.optString("release_date", "").orEmpty())

        val rawGenres = (enJson ?: primary).optJSONArray("genres")
        val genres = buildList {
            if (rawGenres != null) {
                for (i in 0 until rawGenres.length()) {
                    val name = rawGenres.getJSONObject(i).optString("name", "").trim()
                    val mapped = GENRE_MAP[name] ?: name
                    if (mapped.isNotEmpty() && mapped !in this) add(mapped)
                }
            }
        }.ifEmpty { listOf("Drama") }.joinToString("|")

        val (trailerKey, trailerUrl) = fetchTrailer(tmdbId, token)
        val datasetTitle = if (year != null) "$enTitle ($year)" else enTitle

        return TmdbFullMovie(
            tmdbId = primary.getInt("id"),
            datasetTitle = datasetTitle,
            originalTitle = primary.optString("original_title", enTitle).trim(),
            localTitle = localTitle,
            year = year,
            genres = genres,
            overview = overview,
            overviewLang = overviewLang,
            posterUrl = posterUrl,
            voteAverage = primary.optDouble("vote_average", 0.0),
            trailerKey = trailerKey,
            trailerUrl = trailerUrl,
        )
    }

    fun fetchTrailer(tmdbId: Int, apiKey: String = defaultApiKey()): Pair<String, String> {
        val token = apiKey.trim()
        if (token.isEmpty()) return "" to ""

        val candidates = mutableListOf<JSONObject>()
        val seenKeys = mutableSetOf<String>()
        for (lang in listOf("vi-VN", "en-US", "")) {
            val url = if (lang.isNotEmpty()) {
                "$API_BASE/movie/$tmdbId/videos?language=$lang"
            } else {
                "$API_BASE/movie/$tmdbId/videos"
            }
            val data = runCatching { getJson(url, token) }.getOrNull() ?: continue
            val arr = data.optJSONArray("results") ?: continue
            for (i in 0 until arr.length()) {
                val v = arr.getJSONObject(i)
                if (!v.optString("site", "").equals("YouTube", ignoreCase = true)) continue
                val key = v.optString("key", "").trim()
                if (key.isNotEmpty() && seenKeys.add(key)) {
                    candidates.add(v)
                }
            }
            if (candidates.any {
                    it.optString("type", "").equals("Trailer", ignoreCase = true) && it.optBoolean("official", false)
                }
            ) {
                break
            }
        }
        if (candidates.isEmpty()) return "" to ""

        val best = candidates.maxByOrNull { v ->
            val typeScore = when (v.optString("type", "").lowercase()) {
                "trailer" -> 30
                "teaser" -> 20
                else -> 10
            }
            val officialScore = if (v.optBoolean("official", false)) 5 else 0
            val langScore = if (v.optString("iso_639_1", "").lowercase() in setOf("vi", "en")) 2 else 0
            typeScore + officialScore + langScore
        } ?: return "" to ""

        val key = best.optString("key", "").trim()
        return if (key.isNotEmpty()) key to "https://www.youtube.com/watch?v=$key" else "" to ""
    }

    fun checkDuplicate(
        tmdbId: Int?,
        title: String,
        localTitle: String,
        year: Int?,
        existingMovies: List<MovieEntity>,
    ): DuplicateCheckResult {
        val candKeys = setOf(normalizeTitleKey(title), normalizeTitleKey(localTitle))
            .filter { it.isNotEmpty() }
            .toSet()

        for (m in existingMovies) {
            if (tmdbId != null && m.tmdbId != null && m.tmdbId == tmdbId) {
                return DuplicateCheckResult(
                    isDuplicate = true,
                    reason = "Trùng TMDB ID ($tmdbId) với phim '${m.title}' trong dataset.",
                    matchedMovie = m,
                )
            }
            val yearClose = year == null || m.year == null || abs(year - m.year) <= 1
            if (!yearClose) continue

            val mKeys = setOf(normalizeTitleKey(m.title), normalizeTitleKey(m.localTitle))
                .filter { it.isNotEmpty() }
                .toSet()
            if (candKeys.intersect(mKeys).isNotEmpty()) {
                return DuplicateCheckResult(
                    isDuplicate = true,
                    reason = "Trùng tên và năm phát hành với '${m.title}' trong dataset.",
                    matchedMovie = m,
                )
            }
            for (ck in candKeys) {
                for (mk in mKeys) {
                    if (ck.length >= 4 && mk.length >= 4) {
                        val sim = similarityRatio(ck, mk)
                        if (sim >= 0.88) {
                            return DuplicateCheckResult(
                                isDuplicate = true,
                                reason = "Tên phim tương đồng ${(sim * 100).toInt()}% với '${m.title}'.",
                                matchedMovie = m,
                            )
                        }
                    }
                }
            }
        }
        return DuplicateCheckResult(
            isDuplicate = false,
            reason = "Hợp lệ — không trùng lặp với dataset hiện tại.",
        )
    }

    private fun normalizeTitleKey(raw: String): String {
        var s = raw.trim().replace(Regex("\\s*\\(\\d{4}\\)\\s*$"), "")
        val article = Regex("^(.+),\\s*(The|A|An)$", RegexOption.IGNORE_CASE).matchEntire(s)
        if (article != null) {
            s = "${article.groupValues[2]} ${article.groupValues[1]}"
        }
        return s.lowercase()
            .replace(Regex("[^a-z0-9\\s]+"), " ")
            .replace(Regex("\\s+"), " ")
            .trim()
    }

    private fun similarityRatio(a: String, b: String): Double {
        if (a == b) return 1.0
        val maxLen = maxOf(a.length, b.length)
        if (maxLen == 0) return 1.0
        val dp = IntArray(b.length + 1) { it }
        for (i in 1..a.length) {
            var prev = dp[0]
            dp[0] = i
            for (j in 1..b.length) {
                val temp = dp[j]
                val cost = if (a[i - 1] == b[j - 1]) 0 else 1
                dp[j] = minOf(dp[j] + 1, dp[j - 1] + 1, prev + cost)
                prev = temp
            }
        }
        return 1.0 - dp[b.length].toDouble() / maxLen.toDouble()
    }

    private fun parseYear(releaseDate: String): Int? {
        val clean = releaseDate.trim()
        return if (clean.length >= 4 && clean.substring(0, 4).all { it.isDigit() }) {
            clean.substring(0, 4).toIntOrNull()
        } else {
            null
        }
    }

    private fun getJson(urlStr: String, token: String): JSONObject {
        val isBearer = token.startsWith("eyJ") || token.length > 64 || token.startsWith("Bearer ", ignoreCase = true)
        val cleanToken = token.removePrefix("Bearer ").removePrefix("bearer ").trim()
        val finalUrl = if (!isBearer) {
            val sep = if ("?" in urlStr) "&" else "?"
            "$urlStr${sep}api_key=${URLEncoder.encode(cleanToken, "UTF-8")}"
        } else {
            urlStr
        }

        val conn = (URL(finalUrl).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            connectTimeout = 10_000
            readTimeout = 12_000
            setRequestProperty("Accept", "application/json")
            if (isBearer) {
                setRequestProperty("Authorization", "Bearer $cleanToken")
            }
        }
        try {
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val body = stream?.use { BufferedReader(InputStreamReader(it, Charsets.UTF_8)).readText() }.orEmpty()
            if (code !in 200..299) {
                throw IllegalStateException("Không thể tìm thông tin phim lúc này. Vui lòng thử lại sau ít phút.")
            }
            return JSONObject(body)
        } finally {
            conn.disconnect()
        }
    }
}
