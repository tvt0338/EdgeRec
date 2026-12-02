package com.edgerec.app.data

import android.annotation.SuppressLint
import android.content.Context
import android.os.Build
import android.provider.Settings
import com.edgerec.app.BuildConfig
import com.edgerec.app.ai.GlobalFlItem
import com.edgerec.app.data.local.MovieEntity
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL

data class BackendSyncResult(
    val hiddenMovieIds: Set<Int>,
    val addedMovies: List<MovieEntity>,
)

data class BackendSubmitResult(
    val submitted: Boolean,
    val status: String,
    val message: String,
)

data class FlUploadItem(
    val movieId: Int,
    val deltaEmb: FloatArray,
    val deltaBias: Float,
)

data class FlGlobalResponse(
    val version: Long,
    val updates: List<GlobalFlItem>,
)

object BackendClient {
    private const val PREFS_NAME = "edgerec_backend_prefs"
    private const val KEY_SAVED_URL = "saved_backend_url"

    @Volatile
    private var resolvedBaseUrl: String? = null

    fun normalizeServerInput(raw: String): String {
        val trimmed = raw.trim().trimEnd('/')
        if (trimmed.isEmpty()) return ""
        val looksPublicHttps = trimmed.contains(".ngrok", ignoreCase = true) ||
            trimmed.contains(".trycloudflare.com", ignoreCase = true)
        val withScheme = when {
            trimmed.startsWith("http://") || trimmed.startsWith("https://") -> trimmed
            looksPublicHttps -> "https://$trimmed"
            else -> "http://$trimmed"
        }
        val parsed = runCatching { URL(withScheme) }.getOrNull() ?: return withScheme
        return if (parsed.port == -1 && parsed.protocol.equals("http", ignoreCase = true) && !trimmed.startsWith("http://")) {
            "http://${parsed.host}:7860"
        } else {
            withScheme
        }
    }

    fun getCurrentUrl(context: Context): String {
        resolvedBaseUrl?.let { return it }
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val saved = prefs.getString(KEY_SAVED_URL, "").orEmpty().trim()
        return saved.ifBlank {
            BuildConfig.LAN_BACKEND_URLS.split(",").firstOrNull { it.isNotBlank() }
                ?: BuildConfig.BACKEND_URL
        }
    }

    fun setCustomServerUrl(context: Context, rawUrl: String): Boolean {
        val clean = normalizeServerInput(rawUrl)
        if (clean.isEmpty()) return false
        if (pingUrl(clean, timeoutMs = 3_000)) {
            cacheWorkingUrl(context, clean)
            return true
        }
        return false
    }

    private fun cacheWorkingUrl(context: Context, url: String) {
        resolvedBaseUrl = url
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_SAVED_URL, url)
            .apply()
    }

    private fun candidateUrls(context: Context): List<String> {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val saved = prefs.getString(KEY_SAVED_URL, "").orEmpty().trim().trimEnd('/')
        val list = linkedSetOf<String>()
        if (saved.isNotEmpty()) list.add(saved)
        resolvedBaseUrl?.takeIf { it.isNotBlank() }?.let { list.add(it) }
        val configured = BuildConfig.BACKEND_URL.trim().trimEnd('/')
        if (configured.isNotEmpty()) list.add(configured)
        for (u in BuildConfig.LAN_BACKEND_URLS.split(",")) {
            val clean = u.trim().trimEnd('/')
            if (clean.isNotEmpty()) list.add(clean)
        }
        list.add("http://127.0.0.1:7860")
        return list.toList()
    }

    private fun pingUrl(base: String, timeoutMs: Int = 1_500): Boolean {
        return runCatching {
            val res = requestJson("GET", "$base/api/app/ping", null, timeoutMs = timeoutMs)
            res.optBoolean("ok", false)
        }.getOrDefault(false)
    }

    fun resolveWorkingBaseUrl(context: Context, forceProbe: Boolean = false): String? {
        if (!forceProbe) {
            resolvedBaseUrl?.let { cached ->
                if (pingUrl(cached, timeoutMs = 1_500)) return cached
            }
        }
        for (cand in candidateUrls(context)) {
            if (pingUrl(cand, timeoutMs = 1_500)) {
                cacheWorkingUrl(context, cand)
                return cand
            }
        }
        resolvedBaseUrl = null
        return null
    }

    @SuppressLint("HardwareIds")
    fun deviceId(context: Context): String {
        val raw = runCatching {
            Settings.Secure.getString(context.contentResolver, Settings.Secure.ANDROID_ID)
        }.getOrNull().orEmpty().trim()
        return raw.ifEmpty { "${Build.BRAND}-${Build.MODEL}".lowercase().replace(" ", "-") }
    }

    fun deviceName(): String {
        val manu = Build.MANUFACTURER.orEmpty().trim()
        val model = Build.MODEL.orEmpty().trim()
        return when {
            model.isEmpty() && manu.isEmpty() -> "Thiết bị Android"
            model.startsWith(manu, ignoreCase = true) -> model
            else -> "$manu $model".trim()
        }
    }

    fun sendHeartbeat(context: Context, interactionsCount: Int, flRounds: Int): Boolean {
        val base = resolveWorkingBaseUrl(context) ?: return false
        return runCatching {
            val payload = JSONObject().apply {
                put("deviceId", deviceId(context))
                put("deviceName", deviceName())
                put("platform", "android")
                put("interactionsCount", interactionsCount)
                put("flRounds", flRounds)
            }
            requestJson("POST", "$base/api/app/heartbeat", payload, timeoutMs = 4_000)
            true
        }.getOrDefault(false)
    }

    fun syncCatalog(context: Context, afterId: Int): BackendSyncResult? {
        val base = resolveWorkingBaseUrl(context) ?: return null
        return runCatching {
            val res = requestJson("GET", "$base/api/app/sync?afterId=$afterId", null, timeoutMs = 5_000)
            val hiddenArr = res.optJSONArray("hiddenMovieIds")
            val hidden = buildSet {
                if (hiddenArr != null) {
                    for (i in 0 until hiddenArr.length()) add(hiddenArr.getInt(i))
                }
            }
            val addedArr = res.optJSONArray("addedMovies")
            val added = buildList {
                if (addedArr != null) {
                    for (i in 0 until addedArr.length()) {
                        val o = addedArr.getJSONObject(i)
                        val genresArr = o.optJSONArray("genres")
                        val genres = buildList {
                            if (genresArr != null) {
                                for (g in 0 until genresArr.length()) add(genresArr.getString(g))
                            }
                        }.joinToString("|")
                        add(
                            MovieEntity(
                                movieId = o.getInt("movieId"),
                                itemIndex = o.getInt("itemIndex"),
                                title = o.getString("title"),
                                year = if (o.isNull("year")) null else o.optInt("year"),
                                genres = genres,
                                overview = o.optString("overview", ""),
                                posterUrl = o.optString("posterUrl", ""),
                                voteAverage = o.optDouble("voteAverage", 0.0),
                                localTitle = o.optString("localTitle", ""),
                                overviewLang = o.optString("overviewLang", ""),
                                tmdbId = if (o.isNull("tmdbId")) null else o.optInt("tmdbId"),
                                trailerKey = o.optString("trailerKey", ""),
                                trailerUrl = o.optString("trailerUrl", ""),
                                userContributed = true,
                            ),
                        )
                    }
                }
            }
            BackendSyncResult(hiddenMovieIds = hidden, addedMovies = added)
        }.getOrNull()
    }

    fun submitPendingContribution(context: Context, movie: TmdbFullMovie): BackendSubmitResult {
        val base = resolveWorkingBaseUrl(context, forceProbe = resolvedBaseUrl == null)
            ?: return BackendSubmitResult(
                submitted = false,
                status = "offline",
                message = "Hiện chưa kết nối được với máy chủ duyệt phim. Hãy đảm bảo máy chủ đang chạy và điện thoại dùng chung Wi-Fi, hoặc nhập địa chỉ máy chủ bên dưới.",
            )
        val movieJson = JSONObject().apply {
            put("tmdbId", movie.tmdbId)
            put("title", movie.datasetTitle)
            put("originalTitle", movie.originalTitle)
            put("localTitle", movie.localTitle)
            if (movie.year != null) put("year", movie.year)
            put("genres", JSONArray(movie.genres.split("|").filter { it.isNotBlank() }))
            put("overview", movie.overview)
            put("overviewLang", movie.overviewLang)
            put("posterUrl", movie.posterUrl)
            put("voteAverage", movie.voteAverage)
            put("trailerKey", movie.trailerKey)
            put("trailerUrl", movie.trailerUrl)
        }
        val body = JSONObject().apply {
            put("deviceId", deviceId(context))
            put("deviceName", deviceName())
            put("platform", "android")
            put("movie", movieJson)
        }
        val res = requestJson("POST", "$base/api/app/contribute/submit", body, timeoutMs = 8_000)
        return BackendSubmitResult(
            submitted = res.optBoolean("submitted", false),
            status = res.optString("status", "pending"),
            message = res.optString(
                "message",
                "Đã gửi phim đóng góp! Phim đang chờ quản trị viên duyệt trước khi hiển thị chung.",
            ),
        )
    }

    fun submitReport(
        context: Context,
        movieId: Int,
        movieTitle: String,
        reportType: String,
        description: String,
    ): String {
        val base = resolveWorkingBaseUrl(context, forceProbe = resolvedBaseUrl == null)
            ?: throw IllegalStateException("Hiện chưa thể kết nối tới máy chủ để gửi báo cáo. Vui lòng thử lại sau.")
        val body = JSONObject().apply {
            put("movieId", movieId)
            put("movieTitle", movieTitle)
            put("deviceId", deviceId(context))
            put("deviceName", deviceName())
            put("platform", "android")
            put("reportType", reportType)
            put("description", description)
        }
        requestJson("POST", "$base/api/app/reports", body, timeoutMs = 6_000)
        return "Đã gửi báo cáo thành công. Cảm ơn bạn đã góp phần cải thiện kho phim!"
    }

    fun fetchGlobalFederatedUpdates(context: Context, sinceVersion: Long): FlGlobalResponse? {
        val base = resolveWorkingBaseUrl(context) ?: return null
        return runCatching {
            val res = requestJson("GET", "$base/api/fl/global?sinceVersion=$sinceVersion", null, timeoutMs = 6_000)
            parseFlGlobalResponse(res)
        }.getOrNull()
    }

    fun submitFederatedUpdates(
        context: Context,
        deltas: List<FlUploadItem>,
        interactionsCount: Int,
        flRounds: Int,
        sinceVersion: Long,
    ): FlGlobalResponse? {
        val base = resolveWorkingBaseUrl(context) ?: return null
        return runCatching {
            val arr = JSONArray()
            for (d in deltas) {
                val embArr = JSONArray()
                for (v in d.deltaEmb) embArr.put(v.toDouble())
                arr.put(
                    JSONObject().apply {
                        put("movieId", d.movieId)
                        put("deltaEmb", embArr)
                        put("deltaBias", d.deltaBias.toDouble())
                        put("weight", 1.0)
                    },
                )
            }
            val body = JSONObject().apply {
                put("deviceId", deviceId(context))
                put("deviceName", deviceName())
                put("platform", "android")
                put("interactionsCount", interactionsCount)
                put("flRounds", flRounds)
                put("sinceVersion", sinceVersion)
                put("updates", arr)
            }
            val res = requestJson("POST", "$base/api/fl/submit", body, timeoutMs = 10_000)
            parseFlGlobalResponse(res)
        }.getOrNull()
    }

    private fun parseFlGlobalResponse(res: JSONObject): FlGlobalResponse {
        val version = res.optLong("version", 0L)
        val arr = res.optJSONArray("updates")
        val list = buildList {
            if (arr != null) {
                for (i in 0 until arr.length()) {
                    val o = arr.optJSONObject(i) ?: continue
                    val embArr = o.optJSONArray("embedding") ?: continue
                    val vec = FloatArray(embArr.length()) { idx -> embArr.optDouble(idx, 0.0).toFloat() }
                    add(
                        GlobalFlItem(
                            movieId = o.optInt("movieId", 0),
                            itemIndex = o.optInt("itemIndex", -1),
                            embedding = vec,
                            bias = o.optDouble("bias", 0.0).toFloat(),
                        ),
                    )
                }
            }
        }
        return FlGlobalResponse(version = version, updates = list)
    }

    private fun requestJson(method: String, urlStr: String, body: JSONObject?, timeoutMs: Int): JSONObject {
        val conn = (URL(urlStr).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = timeoutMs
            readTimeout = timeoutMs
            setRequestProperty("Accept", "application/json")
            setRequestProperty("ngrok-skip-browser-warning", "true")
            if (body != null) {
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
            }
        }
        try {
            if (body != null) {
                OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use {
                    it.write(body.toString())
                }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.use { BufferedReader(InputStreamReader(it, Charsets.UTF_8)).readText() }.orEmpty()
            val parsed = runCatching { JSONObject(text) }.getOrNull()
            if (code !in 200..299) {
                val msg = parsed?.optString("error").orEmpty().ifBlank {
                    "Không thể kết nối tới máy chủ lúc này. Vui lòng thử lại sau."
                }
                throw IllegalStateException(msg)
            }
            return parsed ?: JSONObject()
        } finally {
            conn.disconnect()
        }
    }
}
