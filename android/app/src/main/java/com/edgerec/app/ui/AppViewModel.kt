package com.edgerec.app.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.edgerec.app.ai.BprEngine
import com.edgerec.app.data.AppContainer
import com.edgerec.app.data.BackendClient
import com.edgerec.app.data.FlGlobalResponse
import com.edgerec.app.data.FlUploadItem
import com.edgerec.app.data.TmdbCandidate
import com.edgerec.app.data.TmdbClient
import com.edgerec.app.data.TmdbFullMovie
import com.edgerec.app.data.local.InteractionEntity
import com.edgerec.app.data.local.ModelStateEntity
import com.edgerec.app.data.local.MovieEntity
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException

data class ContributionUiState(
    val query: String = "",
    val results: List<TmdbCandidate> = emptyList(),
    val previewMovie: TmdbFullMovie? = null,
    val previewApproved: Boolean = false,
    val previewReason: String = "",
    val loading: Boolean = false,
    val message: String = "",
    val needsServerSetup: Boolean = false,
    val suggestedServerUrl: String = "",
)

data class MovieUi(
    val movie: MovieEntity,
    val score: Float,
    val favorite: Boolean,
    val watchlist: Boolean,
    val rating: Float?,
    val localTitle: String = "",
    val overviewLang: String = "",
)

data class AppUiState(
    val ready: Boolean = false,
    val demoCatalog: Boolean = true,
    val movies: List<MovieUi> = emptyList(),
    val recommended: List<MovieUi> = emptyList(),
    val favorites: List<MovieUi> = emptyList(),
    val watchlist: List<MovieUi> = emptyList(),
    val updateCount: Int = 0,
    val lastLoss: Float = 0f,
    val status: String = "Sẵn sàng",
    val lastUpdatedAt: Long = 0L,
    val contributedCount: Int = 0,
    val contribution: ContributionUiState = ContributionUiState(),
)

class AppViewModel(private val container: AppContainer) : ViewModel() {
    private val engine: BprEngine = container.loaded.engine
    private val seed = MutableStateFlow(0)
    private val contributionState = MutableStateFlow(ContributionUiState())
    private val hiddenMovieIds = MutableStateFlow<Set<Int>>(emptySet())

    @Volatile
    private var appliedFlVersion: Long = 0L

    val state: StateFlow<AppUiState> = combine(
        container.db.movies().observeAll(),
        container.db.events().observeAll(),
        container.db.model().observe(),
        contributionState,
        hiddenMovieIds,
        seed,
    ) { values ->
        @Suppress("UNCHECKED_CAST")
        val allMovies = values[0] as List<MovieEntity>
        @Suppress("UNCHECKED_CAST")
        val events = values[1] as List<InteractionEntity>
        val model = values[2] as ModelStateEntity?
        val contrib = values[3] as ContributionUiState
        @Suppress("UNCHECKED_CAST")
        val hiddenIds = values[4] as Set<Int>

        val movies = allMovies.filter { it.movieId !in hiddenIds }
        val fav = events.filter { it.type == "favorite" }.map { it.movieId }.toSet()
        val watch = events.filter { it.type == "watchlist" }.map { it.movieId }.toSet()
        val ratings = events.filter { it.type == "rating" }.associate { it.movieId to (it.rating ?: 0f) }
        val localTitles = container.loaded.localTitles
        val overviewLangs = container.loaded.overviewLangs
        val scored = movies.map { m ->
            MovieUi(
                movie = m,
                score = engine.score(m.itemIndex),
                favorite = m.movieId in fav,
                watchlist = m.movieId in watch,
                rating = ratings[m.movieId],
                localTitle = m.localTitle.ifBlank { localTitles[m.movieId].orEmpty() },
                overviewLang = m.overviewLang.ifBlank { overviewLangs[m.movieId].orEmpty() },
            )
        }
        val excludedFromRec = fav + ratings.filterValues { it >= 4f || it <= 2f }.keys
        val ranked = scored.filter { it.movie.movieId !in excludedFromRec }.sortedByDescending { it.score }
        AppUiState(
            ready = movies.isNotEmpty(),
            demoCatalog = container.loaded.isDemoCatalog,
            movies = scored.sortedBy { it.movie.title },
            recommended = ranked.take(20),
            favorites = scored.filter { it.favorite },
            watchlist = scored.filter { it.watchlist },
            updateCount = model?.updateCount ?: engine.updateCount,
            lastLoss = model?.lastLoss ?: engine.lastLoss,
            status = model?.status ?: "Đang gợi ý phim cho bạn",
            lastUpdatedAt = model?.lastUpdatedAt ?: 0L,
            contributedCount = movies.count { it.userContributed },
            contribution = contrib,
        )
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), AppUiState())

    init {
        viewModelScope.launch(Dispatchers.IO) { bootstrap() }
    }

    private suspend fun bootstrap() {
        val existingContributed = container.db.movies().getAll().filter { it.userContributed }
        container.db.movies().upsertAll(container.loaded.movies)

        if (existingContributed.isNotEmpty()) {
            val allBase = container.db.movies().getAll()
            val genresByIdx = allBase.associate { it.itemIndex to it.genres }.toMutableMap()
            val updatedContributed = existingContributed.sortedBy { it.itemIndex }.map { cm ->
                val idx = if (cm.itemIndex >= engine.nItems) {
                    engine.appendWarmStartItem(cm.genres, cm.voteAverage, genresByIdx)
                } else {
                    cm.itemIndex
                }
                genresByIdx[idx] = cm.genres
                cm.copy(itemIndex = idx)
            }
            container.db.movies().upsertAll(updatedContributed)
        }

        val existing = container.db.model().get()
        if (existing != null) {
            val parsed = BprEngine.parseCsv(existing.userEmbeddingCsv)
            if (parsed.size == engine.dim) {
                engine.userEmbedding = parsed
            } else {
                retrainFromDb("Đã cập nhật gợi ý phim theo sở thích của bạn")
            }
        } else {
            persistModel("Đã sẵn sàng gợi ý phim")
        }
        seed.value++

        // Sync approved/hidden movies & register device silently in background
        syncWithBackendSilently()
        // Always run Federated Learning silently in background without user interaction
        pullGlobalFederatedUpdates()
        runSilentFederatedRound(allowEmpty = false)

        viewModelScope.launch(Dispatchers.IO) {
            while (isActive) {
                delay(15_000)
                pullGlobalFederatedUpdates()
            }
        }
    }

    private suspend fun applyGlobalFlResponse(resp: FlGlobalResponse?) {
        if (resp == null) return
        var applied = 0
        if (resp.updates.isNotEmpty()) {
            val movieIdToItemIndex = container.db.movies().getAll().associate { it.movieId to it.itemIndex }
            applied = engine.applyGlobalItemUpdates(movieIdToItemIndex, resp.updates)
        }
        if (resp.version > appliedFlVersion) {
            appliedFlVersion = resp.version
        }
        if (applied > 0) {
            seed.value++
        }
    }

    private suspend fun pullGlobalFederatedUpdates() {
        runCatching {
            val resp = BackendClient.fetchGlobalFederatedUpdates(container.appContext, appliedFlVersion)
            applyGlobalFlResponse(resp)
        }
    }

    private suspend fun syncWithBackendSilently() {
        runCatching {
            val allMovies = container.db.movies().getAll()
            val maxId = allMovies.maxOfOrNull { it.movieId } ?: 0
            val sync = BackendClient.syncCatalog(container.appContext, maxId)
            if (sync != null) {
                hiddenMovieIds.value = sync.hiddenMovieIds
                if (sync.addedMovies.isNotEmpty()) {
                    val existingIds = allMovies.map { it.movieId }.toSet()
                    val genresByIdx = allMovies.associate { it.itemIndex to it.genres }.toMutableMap()
                    val toInsert = sync.addedMovies
                        .filter { it.movieId !in existingIds }
                        .map { m ->
                            val idx = engine.appendWarmStartItem(m.genres, m.voteAverage, genresByIdx)
                            genresByIdx[idx] = m.genres
                            m.copy(itemIndex = idx)
                        }
                    if (toInsert.isNotEmpty()) {
                        container.db.movies().upsertAll(toInsert)
                    }
                }
                val eventCount = container.db.events().getAll().size
                BackendClient.sendHeartbeat(container.appContext, eventCount, engine.flRoundCount)
                contributionState.value = contributionState.value.copy(
                    needsServerSetup = false,
                )
            } else {
                contributionState.value = contributionState.value.copy(
                    needsServerSetup = true,
                    suggestedServerUrl = BackendClient.getCurrentUrl(container.appContext),
                )
            }
            seed.value++
        }
    }

    private suspend fun runSilentFederatedRound(allowEmpty: Boolean = false) {
        runCatching {
            val events = container.db.events().getAll()
            val allMovies = container.db.movies().getAll()
            val movieById = allMovies.associateBy { it.movieId }
            val movieByItemIdx = allMovies.associateBy { it.itemIndex }
            val favIds = events.filter { it.type == "favorite" }.map { it.movieId }.toSet()
            val ratings = events.filter { it.type == "rating" }.associate { it.movieId to (it.rating ?: 0f) }

            val positives = buildList {
                for ((mid, movie) in movieById) {
                    val r = ratings[mid]
                    if (mid in favIds || (r != null && r >= 4f)) {
                        add(movie.itemIndex)
                    }
                }
            }
            val negatives = movieById.values
                .filter { m -> m.movieId !in favIds && (ratings[m.movieId]?.let { it <= 2f } == true) }
                .map { it.itemIndex }

            if (!allowEmpty && positives.isEmpty() && negatives.isEmpty()) {
                return@runCatching
            }

            val (_, sparseDeltas) = engine.runFederatedRoundAndExportDeltas(positives, negatives)
            val uploadItems = sparseDeltas.mapNotNull { d ->
                val movie = movieByItemIdx[d.itemIndex] ?: return@mapNotNull null
                FlUploadItem(
                    movieId = movie.movieId,
                    deltaEmb = d.deltaEmb,
                    deltaBias = d.deltaBias,
                )
            }
            val resp = BackendClient.submitFederatedUpdates(
                context = container.appContext,
                deltas = uploadItems,
                interactionsCount = events.size,
                flRounds = engine.flRoundCount,
                sinceVersion = appliedFlVersion,
            )
            if (resp != null) {
                applyGlobalFlResponse(resp)
            } else {
                BackendClient.sendHeartbeat(container.appContext, events.size, engine.flRoundCount)
            }
            seed.value++
        }
    }

    private fun friendlyErrorMessage(err: Throwable, fallback: String): String {
        return when (err) {
            is UnknownHostException -> "Không có kết nối mạng. Vui lòng kiểm tra Wi-Fi hoặc 4G rồi thử lại."
            is SocketTimeoutException -> "Kết nối hơi chậm nên chưa thể hoàn tất. Vui lòng thử lại sau."
            is ConnectException -> "Hiện chưa thể kết nối tới máy chủ. Vui lòng thử lại sau."
            else -> {
                val raw = err.message.orEmpty().trim()
                val looksTechnical = raw.isEmpty() ||
                    raw.contains("HTTP", ignoreCase = true) ||
                    raw.contains("Exception", ignoreCase = true) ||
                    raw.contains("tmdb", ignoreCase = true) ||
                    raw.contains("json", ignoreCase = true) ||
                    raw.contains("failed to connect", ignoreCase = true)
                if (looksTechnical) fallback else raw
            }
        }
    }

    fun movie(id: Int): MovieUi? = state.value.movies.find { it.movie.movieId == id }
        ?: state.value.recommended.find { it.movie.movieId == id }

    fun similarMovieIndices(itemIndex: Int, limit: Int = 8): List<Int> =
        engine.similarIndices(itemIndex, limit).map { it.first }

    fun similarMovies(movieId: Int, limit: Int = 8): List<MovieUi> {
        val anchor = movie(movieId) ?: return emptyList()
        val byItemIdx = state.value.movies.associateBy { it.movie.itemIndex }
        return engine.similarIndices(anchor.movie.itemIndex, limit)
            .mapNotNull { (idx, _) -> byItemIdx[idx] }
    }

    fun retrain() {
        viewModelScope.launch(Dispatchers.IO) {
            retrainFromDb("Đã cập nhật lại gợi ý phim")
            runSilentFederatedRound(allowEmpty = true)
            seed.value++
        }
    }

    fun searchContribution(query: String) {
        val clean = query.trim()
        if (clean.isEmpty()) {
            contributionState.value = contributionState.value.copy(
                query = query,
                message = "Vui lòng nhập tên phim bạn muốn tìm.",
            )
            return
        }
        viewModelScope.launch(Dispatchers.IO) {
            contributionState.value = contributionState.value.copy(
                query = clean,
                loading = true,
                previewMovie = null,
                previewReason = "",
                message = "Đang tìm kiếm phim phù hợp...",
            )
            try {
                val existing = container.db.movies().getAll()
                val hits = TmdbClient.searchMovies(clean, existingMovies = existing)
                contributionState.value = contributionState.value.copy(
                    results = hits,
                    loading = false,
                    message = if (hits.isEmpty()) {
                        "Không tìm thấy phim phù hợp. Bạn thử nhập tên tiếng Anh hoặc tên đầy đủ hơn nhé."
                    } else {
                        "Tìm thấy ${hits.size} phim phù hợp. Hãy chọn đúng phim bạn muốn đóng góp."
                    },
                )
            } catch (e: Exception) {
                contributionState.value = contributionState.value.copy(
                    results = emptyList(),
                    loading = false,
                    message = friendlyErrorMessage(
                        e,
                        "Không thể tìm kiếm phim lúc này. Vui lòng kiểm tra kết nối mạng và thử lại.",
                    ),
                )
            }
        }
    }

    fun previewContribution(tmdbId: Int) {
        viewModelScope.launch(Dispatchers.IO) {
            contributionState.value = contributionState.value.copy(
                loading = true,
                message = "Đang kiểm tra thông tin phim...",
            )
            try {
                val full = TmdbClient.fetchFullMovie(tmdbId)
                    ?: throw IllegalStateException("Không tìm thấy thông tin chi tiết của phim này.")
                val existing = container.db.movies().getAll()
                val dup = TmdbClient.checkDuplicate(
                    tmdbId = full.tmdbId,
                    title = full.originalTitle,
                    localTitle = full.localTitle,
                    year = full.year,
                    existingMovies = existing,
                )
                val friendlyReason = if (dup.isDuplicate) {
                    "Phim này đã có sẵn trong kho phim của ứng dụng rồi."
                } else {
                    "Phim hợp lệ, bạn có thể gửi để quản trị viên xét duyệt."
                }
                contributionState.value = contributionState.value.copy(
                    previewMovie = full,
                    previewApproved = !dup.isDuplicate,
                    previewReason = friendlyReason,
                    loading = false,
                    message = friendlyReason,
                )
            } catch (e: Exception) {
                contributionState.value = contributionState.value.copy(
                    loading = false,
                    message = friendlyErrorMessage(
                        e,
                        "Không thể tải thông tin phim lúc này. Vui lòng thử lại.",
                    ),
                )
            }
        }
    }

    fun confirmContribution() {
        val full = contributionState.value.previewMovie ?: return
        if (!contributionState.value.previewApproved) return

        viewModelScope.launch(Dispatchers.IO) {
            contributionState.value = contributionState.value.copy(
                loading = true,
                message = "Đang gửi phim đóng góp...",
            )
            try {
                val existing = container.db.movies().getAll()
                val dup = TmdbClient.checkDuplicate(
                    tmdbId = full.tmdbId,
                    title = full.originalTitle,
                    localTitle = full.localTitle,
                    year = full.year,
                    existingMovies = existing,
                )
                if (dup.isDuplicate) {
                    contributionState.value = contributionState.value.copy(
                        previewApproved = false,
                        previewReason = "Phim này đã có sẵn trong kho phim của ứng dụng rồi.",
                        loading = false,
                        message = "Phim này đã có sẵn trong kho phim của ứng dụng rồi.",
                    )
                    return@launch
                }

                val submit = BackendClient.submitPendingContribution(container.appContext, full)
                if (submit.submitted) {
                    contributionState.value = ContributionUiState(
                        message = submit.message,
                        needsServerSetup = false,
                    )
                } else {
                    val offline = submit.status == "offline"
                    contributionState.value = contributionState.value.copy(
                        loading = false,
                        message = submit.message,
                        needsServerSetup = offline,
                        suggestedServerUrl = if (offline) BackendClient.getCurrentUrl(container.appContext) else "",
                    )
                }
            } catch (e: Exception) {
                contributionState.value = contributionState.value.copy(
                    loading = false,
                    needsServerSetup = true,
                    suggestedServerUrl = BackendClient.getCurrentUrl(container.appContext),
                    message = friendlyErrorMessage(
                        e,
                        "Hiện chưa thể kết nối tới máy chủ duyệt phim. Vui lòng kiểm tra mạng và thử lại sau.",
                    ),
                )
            }
        }
    }

    fun connectBackendServer(rawUrl: String) {
        viewModelScope.launch(Dispatchers.IO) {
            contributionState.value = contributionState.value.copy(
                loading = true,
                message = "Đang kiểm tra kết nối tới máy chủ...",
            )
            val ok = BackendClient.setCustomServerUrl(container.appContext, rawUrl)
            if (ok) {
                syncWithBackendSilently()
                pullGlobalFederatedUpdates()
                runSilentFederatedRound(allowEmpty = false)
                contributionState.value = contributionState.value.copy(
                    loading = false,
                    needsServerSetup = false,
                    message = "Đã kết nối tới máy chủ duyệt phim thành công! Bạn có thể bấm gửi lại ngay.",
                )
            } else {
                contributionState.value = contributionState.value.copy(
                    loading = false,
                    needsServerSetup = true,
                    message = "Chưa kết nối được tới địa chỉ này. Hãy kiểm tra máy chủ đang chạy và cùng Wi-Fi.",
                )
            }
        }
    }

    fun reportMovie(
        movie: MovieEntity,
        reportType: String,
        description: String,
        onResult: (String) -> Unit,
    ) {
        viewModelScope.launch(Dispatchers.IO) {
            val msg = try {
                BackendClient.submitReport(
                    context = container.appContext,
                    movieId = movie.movieId,
                    movieTitle = movie.localTitle.ifBlank { movie.title },
                    reportType = reportType,
                    description = description,
                )
            } catch (e: Exception) {
                friendlyErrorMessage(
                    e,
                    "Hiện chưa thể gửi báo cáo tới máy chủ. Vui lòng kiểm tra mạng và thử lại sau.",
                )
            }
            withContext(Dispatchers.Main) {
                onResult(msg)
            }
        }
    }

    fun resolveTrailerUrl(movie: MovieEntity, onResolved: (String) -> Unit) {
        if (movie.trailerUrl.isNotBlank()) {
            onResolved(movie.trailerUrl)
            return
        }
        val tmdbId = movie.tmdbId
        if (tmdbId == null || TmdbClient.defaultApiKey().isBlank()) {
            onResolved("")
            return
        }
        viewModelScope.launch(Dispatchers.IO) {
            val (tKey, tUrl) = runCatching { TmdbClient.fetchTrailer(tmdbId) }.getOrDefault("" to "")
            if (tUrl.isNotBlank()) {
                container.db.movies().upsertAll(
                    listOf(movie.copy(trailerKey = tKey, trailerUrl = tUrl)),
                )
                seed.value++
            }
            withContext(Dispatchers.Main) {
                onResolved(tUrl)
            }
        }
    }

    fun resetColdStart() {
        viewModelScope.launch(Dispatchers.IO) {
            val events = container.db.events().getAll()
            for (ev in events) {
                if (ev.type == "favorite" || ev.type == "rating") {
                    container.db.events().delete(ev.movieId, ev.type)
                }
            }
            engine.resetToColdStart()
            persistModel("Đã đặt lại về Cold-start: vector user = trung bình toàn cục")
            runSilentFederatedRound(allowEmpty = true)
            seed.value++
        }
    }

    fun toggleFavorite(movie: MovieEntity) {
        viewModelScope.launch(Dispatchers.IO) {
            val isFav = container.db.events().getAll()
                .any { it.movieId == movie.movieId && it.type == "favorite" }
            if (isFav) {
                container.db.events().delete(movie.movieId, "favorite")
                retrainFromDb("Đã bỏ khỏi Yêu thích")
                runSilentFederatedRound(allowEmpty = true)
            } else {
                container.db.events().insert(
                    InteractionEntity(movieId = movie.movieId, type = "favorite", rating = null),
                )
                retrainFromDb("Đã thêm vào Yêu thích")
                runSilentFederatedRound(allowEmpty = true)
            }
            seed.value++
        }
    }

    fun toggleWatchlist(movie: MovieEntity) {
        viewModelScope.launch(Dispatchers.IO) {
            val on = container.db.events().getAll()
                .any { it.movieId == movie.movieId && it.type == "watchlist" }
            if (on) {
                container.db.events().delete(movie.movieId, "watchlist")
            } else {
                container.db.events().insert(
                    InteractionEntity(movieId = movie.movieId, type = "watchlist", rating = null),
                )
            }
            seed.value++
        }
    }

    fun rate(movie: MovieEntity, stars: Float) {
        viewModelScope.launch(Dispatchers.IO) {
            container.db.events().delete(movie.movieId, "rating")
            container.db.events().insert(
                InteractionEntity(movieId = movie.movieId, type = "rating", rating = stars),
            )
            retrainFromDb("Đã lưu đánh giá ${stars.toInt()}★")
            runSilentFederatedRound(allowEmpty = true)
            seed.value++
        }
    }

    private suspend fun retrainFromDb(status: String) {
        val events = container.db.events().getAll()
        val movieById = container.db.movies().getAll().associateBy { it.movieId }
        val favIds = events.filter { it.type == "favorite" }.map { it.movieId }.toSet()
        val ratings = events.filter { it.type == "rating" }.associate { it.movieId to (it.rating ?: 0f) }

        val positiveIndices = buildList {
            for ((mid, movie) in movieById) {
                val r = ratings[mid]
                if (mid in favIds || (r != null && r >= 4f)) {
                    add(movie.itemIndex)
                    if (r != null && r >= 5f) add(movie.itemIndex)
                }
            }
        }
        val negativeIndices = movieById.values
            .filter { m -> m.movieId !in favIds && (ratings[m.movieId]?.let { it <= 2f } == true) }
            .map { it.itemIndex }

        engine.retrainFromHistory(positiveIndices, negativeIndices)
        persistModel(
            if (positiveIndices.isEmpty()) "Cold-start: vector user = trung bình toàn cục" else status,
        )
    }

    private suspend fun persistModel(status: String) {
        container.db.model().upsert(
            ModelStateEntity(
                userEmbeddingCsv = engine.embeddingCsv(),
                updateCount = engine.updateCount,
                lastLoss = engine.lastLoss,
                lastUpdatedAt = System.currentTimeMillis(),
                status = status,
            ),
        )
    }

    companion object {
        fun factory(container: AppContainer): ViewModelProvider.Factory =
            object : ViewModelProvider.Factory {
                @Suppress("UNCHECKED_CAST")
                override fun <T : ViewModel> create(modelClass: Class<T>): T {
                    return AppViewModel(container) as T
                }
            }
    }
}
