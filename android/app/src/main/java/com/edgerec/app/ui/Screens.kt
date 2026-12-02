package com.edgerec.app.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.grid.rememberLazyGridState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.AddCircleOutline
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.BookmarkAdd
import androidx.compose.material.icons.rounded.BookmarkAdded
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Clear
import androidx.compose.material.icons.rounded.Favorite
import androidx.compose.material.icons.rounded.FavoriteBorder
import androidx.compose.material.icons.rounded.Movie
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.RestartAlt
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.Star
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.edgerec.app.R
import com.edgerec.app.ui.components.CircularSpotlightRail
import com.edgerec.app.ui.components.GENRE_FILTER_OPTIONS
import com.edgerec.app.ui.components.GenreChip
import com.edgerec.app.ui.components.HeroSpotlightCard
import com.edgerec.app.ui.components.MoviePoster
import com.edgerec.app.ui.components.SectionHeader
import com.edgerec.app.ui.components.StreamingMovieCard
import com.edgerec.app.ui.components.displayTitle
import com.edgerec.app.ui.components.formatRating
import com.edgerec.app.ui.components.formatScore
import com.edgerec.app.ui.components.openMovieOnYouTube
import com.edgerec.app.ui.components.openTrailerOnYouTube
import com.edgerec.app.ui.components.parseGenres
import com.edgerec.app.ui.components.translateGenre
import com.edgerec.app.ui.theme.BorderSubtle
import com.edgerec.app.ui.theme.CinemaCrimson
import com.edgerec.app.ui.theme.CinemaEmerald
import com.edgerec.app.ui.theme.CinemaGold
import com.edgerec.app.ui.theme.OledInk
import com.edgerec.app.ui.theme.SurfaceDark
import com.edgerec.app.ui.theme.SurfaceElevated
import com.edgerec.app.ui.theme.TextMuted
import com.edgerec.app.ui.theme.TextPrimary
import kotlinx.coroutines.delay
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

private enum class DiscoverSort(val label: String) {
    BPR("Đề xuất"),
    YEAR("Mới nhất"),
    TITLE("A–Z"),
}

@Composable
fun HomeScreen(
    state: AppUiState,
    onOpen: (MovieUi) -> Unit,
    onExplore: () -> Unit,
    onFav: (MovieUi) -> Unit,
    onWatch: (MovieUi) -> Unit,
) {
    val hero = state.recommended.firstOrNull()
    val railItems = remember(state.recommended) { state.recommended.drop(1).take(9) }
    val gridItems = remember(state.recommended, state.movies) {
        val rest = state.recommended.drop(10)
        if (rest.isNotEmpty()) rest else state.movies.take(12)
    }

    LazyVerticalGrid(
        columns = GridCells.Adaptive(minSize = 158.dp),
        modifier = Modifier
            .fillMaxSize()
            .background(OledInk),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item(span = { GridItemSpan(maxLineSpan) }, key = "home_topbar") {
            StreamingBrandHeader()
        }

        if (!state.ready) {
            item(span = { GridItemSpan(maxLineSpan) }, key = "home_loading") {
                LoadingHeroSkeleton()
            }
        } else if (hero != null) {
            item(span = { GridItemSpan(maxLineSpan) }, key = "home_hero") {
                HeroSpotlightCard(
                    item = hero,
                    onOpenDetail = { onOpen(hero) },
                    onToggleFavorite = { onFav(hero) },
                    onToggleWatchlist = { onWatch(hero) },
                )
            }
        }

        if (railItems.isNotEmpty()) {
            item(span = { GridItemSpan(maxLineSpan) }, key = "rail_header") {
                SectionHeader(
                    title = "Xu hướng theo gu của bạn",
                    actionLabel = "Khám phá",
                    onAction = onExplore,
                    modifier = Modifier.padding(top = 4.dp),
                )
            }

            item(span = { GridItemSpan(maxLineSpan) }, key = "home_rail") {
                CircularSpotlightRail(
                    items = railItems,
                    onOpen = onOpen,
                    onToggleFavorite = onFav,
                    onToggleWatchlist = onWatch,
                    rankStart = 2,
                )
            }
        }

        if (gridItems.isNotEmpty()) {
            item(span = { GridItemSpan(maxLineSpan) }, key = "grid_header") {
                SectionHeader(
                    title = if (state.recommended.size > 10) "Gợi ý tiếp theo" else "Phim nổi bật",
                    modifier = Modifier.padding(top = 4.dp),
                )
            }

            items(
                items = gridItems,
                key = { "home_grid_${it.movie.movieId}" },
            ) { item ->
                StreamingMovieCard(
                    item = item,
                    onClick = { onOpen(item) },
                    onToggleFavorite = { onFav(item) },
                    onToggleWatchlist = { onWatch(item) },
                )
            }
        }
    }
}

@Composable
private fun StreamingBrandHeader() {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Image(
            painter = painterResource(id = R.drawable.ic_launcher_art),
            contentDescription = "EdgeRec",
            contentScale = ContentScale.Crop,
            modifier = Modifier
                .size(40.dp)
                .clip(RoundedCornerShape(12.dp)),
        )
        Text(
            text = "EdgeRec",
            style = MaterialTheme.typography.headlineMedium,
        )
    }
}

@Composable
private fun LoadingHeroSkeleton() {
    val transition = rememberInfiniteTransition(label = "skeleton_pulse")
    val alpha by transition.animateFloat(
        initialValue = 0.35f,
        targetValue = 0.75f,
        animationSpec = infiniteRepeatable(tween(900), RepeatMode.Reverse),
        label = "skeleton_alpha",
    )
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .height(340.dp)
            .clip(RoundedCornerShape(22.dp))
            .background(SurfaceElevated.copy(alpha = alpha)),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = "Đang tải danh mục phim...",
            style = MaterialTheme.typography.bodyMedium,
            color = TextMuted,
        )
    }
}

@Composable
fun DiscoverScreen(
    state: AppUiState,
    onOpen: (MovieUi) -> Unit,
    onFav: (MovieUi) -> Unit,
    onWatch: (MovieUi) -> Unit,
) {
    var query by rememberSaveable { mutableStateOf("") }
    var selectedGenre by rememberSaveable { mutableStateOf("") }
    var sortBy by rememberSaveable { mutableStateOf(DiscoverSort.BPR) }
    val gridState = rememberLazyGridState()
    var lastFilterKey by rememberSaveable { mutableStateOf("$query|$selectedGenre|${sortBy.name}") }
    var pendingScrollTop by rememberSaveable { mutableStateOf(false) }

    val filtered = remember(state.movies, query, selectedGenre, sortBy) {
        val q = query.trim().lowercase(Locale.getDefault())
        val base = state.movies.filter { item ->
            val matchQuery = q.isEmpty() ||
                item.movie.title.lowercase(Locale.getDefault()).contains(q) ||
                item.localTitle.lowercase(Locale.getDefault()).contains(q) ||
                item.movie.genres.lowercase(Locale.getDefault()).contains(q)
            val matchGenre = selectedGenre.isEmpty() ||
                parseGenres(item.movie.genres).any { it.equals(selectedGenre, ignoreCase = true) }
            matchQuery && matchGenre
        }
        when (sortBy) {
            DiscoverSort.BPR -> base.sortedByDescending { it.score }
            DiscoverSort.YEAR -> base.sortedByDescending { it.movie.year ?: 0 }
            DiscoverSort.TITLE -> base.sortedBy { displayTitle(it) }
        }
    }

    val currentFilterKey = "$query|$selectedGenre|${sortBy.name}"
    LaunchedEffect(currentFilterKey, filtered.isNotEmpty()) {
        if (currentFilterKey != lastFilterKey) {
            lastFilterKey = currentFilterKey
            pendingScrollTop = true
        }
        if (pendingScrollTop && filtered.isNotEmpty()) {
            gridState.scrollToItem(0)
            pendingScrollTop = false
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(OledInk),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .background(SurfaceDark)
                .padding(horizontal = 16.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text(
                text = "Khám phá kho phim",
                style = MaterialTheme.typography.headlineMedium,
            )

            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                singleLine = true,
                placeholder = {
                    Text(
                        text = "Tìm tên phim, thể loại...",
                        style = MaterialTheme.typography.bodyMedium,
                        color = TextMuted,
                    )
                },
                leadingIcon = {
                    Icon(
                        imageVector = Icons.Rounded.Search,
                        contentDescription = null,
                        tint = CinemaGold,
                    )
                },
                trailingIcon = {
                    if (query.isNotEmpty()) {
                        IconButton(onClick = { query = "" }) {
                            Icon(
                                imageVector = Icons.Rounded.Clear,
                                contentDescription = "Xóa từ khóa",
                                tint = TextMuted,
                            )
                        }
                    }
                },
                shape = RoundedCornerShape(14.dp),
                colors = OutlinedTextFieldDefaults.colors(
                    focusedContainerColor = SurfaceElevated,
                    unfocusedContainerColor = SurfaceElevated,
                    focusedBorderColor = CinemaGold,
                    unfocusedBorderColor = BorderSubtle,
                    focusedTextColor = TextPrimary,
                    unfocusedTextColor = TextPrimary,
                ),
                modifier = Modifier.fillMaxWidth(),
            )

            LazyRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(GENRE_FILTER_OPTIONS, key = { it.first }) { (rawKey, viLabel) ->
                    val selected = selectedGenre == rawKey
                    FilterChip(
                        selected = selected,
                        onClick = { selectedGenre = if (selected && rawKey.isNotEmpty()) "" else rawKey },
                        label = { Text(viLabel, maxLines = 1) },
                        colors = FilterChipDefaults.filterChipColors(
                            selectedContainerColor = CinemaGold.copy(alpha = 0.2f),
                            selectedLabelColor = CinemaGold,
                            containerColor = SurfaceElevated,
                            labelColor = TextMuted,
                        ),
                        border = FilterChipDefaults.filterChipBorder(
                            enabled = true,
                            selected = selected,
                            borderColor = BorderSubtle,
                            selectedBorderColor = CinemaGold.copy(alpha = 0.6f),
                        ),
                    )
                }
            }

            LazyRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(DiscoverSort.entries, key = { it.name }) { mode ->
                    val selected = sortBy == mode
                    FilterChip(
                        selected = selected,
                        onClick = { sortBy = mode },
                        label = { Text(mode.label, maxLines = 1) },
                        colors = FilterChipDefaults.filterChipColors(
                            selectedContainerColor = CinemaCrimson.copy(alpha = 0.2f),
                            selectedLabelColor = TextPrimary,
                            containerColor = Color.Transparent,
                            labelColor = TextMuted,
                        ),
                        border = FilterChipDefaults.filterChipBorder(
                            enabled = true,
                            selected = selected,
                            borderColor = BorderSubtle,
                            selectedBorderColor = CinemaCrimson.copy(alpha = 0.7f),
                        ),
                    )
                }
            }
        }

        if (filtered.isEmpty()) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(24.dp),
                contentAlignment = Alignment.Center,
            ) {
                Column(
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Text(
                        text = "Không tìm thấy phim phù hợp",
                        style = MaterialTheme.typography.titleLarge,
                    )
                    Text(
                        text = "Thử đổi thể loại hoặc từ khóa tìm kiếm khác.",
                        style = MaterialTheme.typography.bodySmall,
                    )
                    if (query.isNotEmpty() || selectedGenre.isNotEmpty()) {
                        OutlinedButton(
                            onClick = {
                                query = ""
                                selectedGenre = ""
                            },
                            border = BorderStroke(1.dp, CinemaGold),
                        ) {
                            Text("Xóa bộ lọc", color = CinemaGold)
                        }
                    }
                }
            }
        } else {
            LazyVerticalGrid(
                state = gridState,
                columns = GridCells.Adaptive(minSize = 158.dp),
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(16.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                items(
                    items = filtered,
                    key = { "disc_${it.movie.movieId}" },
                ) { item ->
                    StreamingMovieCard(
                        item = item,
                        onClick = { onOpen(item) },
                        onToggleFavorite = { onFav(item) },
                        onToggleWatchlist = { onWatch(item) },
                    )
                }
            }
        }
    }
}

@Composable
fun FavoritesScreen(
    state: AppUiState,
    onOpen: (MovieUi) -> Unit,
    onExplore: () -> Unit,
    onFav: (MovieUi) -> Unit,
    onWatch: (MovieUi) -> Unit,
) {
    CollectionGridScreen(
        title = "Phim Yêu thích",
        emptyTitle = "Chưa có phim yêu thích",
        emptyHint = "Chạm biểu tượng trái tim ở bất kỳ thẻ phim nào để lưu vào danh sách yêu thích.",
        items = state.favorites,
        onOpen = onOpen,
        onExplore = onExplore,
        onFav = onFav,
        onWatch = onWatch,
    )
}

@Composable
fun WatchlistScreen(
    state: AppUiState,
    onOpen: (MovieUi) -> Unit,
    onExplore: () -> Unit,
    onFav: (MovieUi) -> Unit,
    onWatch: (MovieUi) -> Unit,
) {
    CollectionGridScreen(
        title = "Danh sách Xem sau",
        emptyTitle = "Watchlist đang trống",
        emptyHint = "Nhấn Watchlist trên thẻ phim để lưu vào danh sách cá nhân trên máy.",
        items = state.watchlist,
        onOpen = onOpen,
        onExplore = onExplore,
        onFav = onFav,
        onWatch = onWatch,
    )
}

@Composable
private fun CollectionGridScreen(
    title: String,
    emptyTitle: String,
    emptyHint: String,
    items: List<MovieUi>,
    onOpen: (MovieUi) -> Unit,
    onExplore: () -> Unit,
    onFav: (MovieUi) -> Unit,
    onWatch: (MovieUi) -> Unit,
) {
    LazyVerticalGrid(
        columns = GridCells.Adaptive(minSize = 158.dp),
        modifier = Modifier
            .fillMaxSize()
            .background(OledInk),
        contentPadding = PaddingValues(16.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item(span = { GridItemSpan(maxLineSpan) }, key = "col_header") {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(text = title, style = MaterialTheme.typography.headlineMedium)
                Surface(
                    shape = RoundedCornerShape(99.dp),
                    color = SurfaceElevated,
                    border = BorderStroke(1.dp, BorderSubtle),
                ) {
                    Text(
                        text = "${items.size} đã lưu",
                        style = MaterialTheme.typography.labelSmall,
                        color = CinemaGold,
                        modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
                    )
                }
            }
        }

        if (items.isEmpty()) {
            item(span = { GridItemSpan(maxLineSpan) }, key = "col_empty") {
                Surface(
                    shape = RoundedCornerShape(18.dp),
                    color = SurfaceElevated,
                    border = BorderStroke(1.dp, BorderSubtle),
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(top = 12.dp),
                ) {
                    Column(
                        modifier = Modifier.padding(24.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Text(text = emptyTitle, style = MaterialTheme.typography.titleLarge)
                        Text(text = emptyHint, style = MaterialTheme.typography.bodySmall)
                        Spacer(Modifier.height(4.dp))
                        Button(
                            onClick = onExplore,
                            colors = ButtonDefaults.buttonColors(
                                containerColor = CinemaGold,
                                contentColor = Color(0xFF14110B),
                            ),
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.heightIn(min = 48.dp),
                        ) {
                            Text("Khám phá phim ngay", fontWeight = FontWeight.Bold)
                        }
                    }
                }
            }
        } else {
            items(
                items = items,
                key = { "col_${it.movie.movieId}" },
            ) { item ->
                StreamingMovieCard(
                    item = item,
                    onClick = { onOpen(item) },
                    onToggleFavorite = { onFav(item) },
                    onToggleWatchlist = { onWatch(item) },
                )
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun MovieDetailScreen(
    movie: MovieUi?,
    similar: List<MovieUi>,
    onBack: () -> Unit,
    onOpen: (MovieUi) -> Unit,
    onFav: (MovieUi) -> Unit,
    onWatch: (MovieUi) -> Unit,
    onRate: (MovieUi, Float) -> Unit,
    onResolveTrailer: (MovieUi, (String) -> Unit) -> Unit = { m, cb -> cb(m.movie.trailerUrl) },
    onReport: (MovieUi, String, String, (String) -> Unit) -> Unit = { _, _, _, cb -> cb("Đã gửi báo cáo.") },
) {
    if (movie == null) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(OledInk),
            contentAlignment = Alignment.Center,
        ) {
            Column(
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text("Không tìm thấy thông tin phim", style = MaterialTheme.typography.titleLarge)
                OutlinedButton(onClick = onBack) {
                    Text("Quay lại", color = CinemaGold)
                }
            }
        }
        return
    }

    val context = LocalContext.current
    val haptic = LocalHapticFeedback.current
    val genres = remember(movie.movie.genres) { parseGenres(movie.movie.genres) }
    var feedbackBanner by remember(movie.movie.movieId) { mutableStateOf<String?>(null) }
    var showReportDialog by remember(movie.movie.movieId) { mutableStateOf(false) }
    var reportType by remember(movie.movie.movieId) { mutableStateOf("wrong_info") }
    var reportNote by remember(movie.movie.movieId) { mutableStateOf("") }

    LaunchedEffect(feedbackBanner) {
        if (feedbackBanner != null) {
            delay(2_200L)
            feedbackBanner = null
        }
    }

    val favContainerColor by animateColorAsState(
        targetValue = if (movie.favorite) CinemaCrimson else SurfaceElevated,
        label = "detail_fav_bg",
    )
    val favContentColor by animateColorAsState(
        targetValue = Color.White,
        label = "detail_fav_fg",
    )
    val watchBgColor by animateColorAsState(
        targetValue = if (movie.watchlist) CinemaEmerald.copy(alpha = 0.22f) else SurfaceElevated,
        label = "detail_watch_bg",
    )
    val watchTextColor by animateColorAsState(
        targetValue = if (movie.watchlist) CinemaEmerald else TextPrimary,
        label = "detail_watch_fg",
    )

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(OledInk)
            .verticalScroll(rememberScrollState()),
    ) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(310.dp),
        ) {
            MoviePoster(
                posterUrl = movie.movie.posterUrl,
                contentDescription = displayTitle(movie),
                modifier = Modifier.fillMaxSize(),
            )
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(
                        Brush.verticalGradient(
                            0.0f to OledInk.copy(alpha = 0.45f),
                            0.55f to OledInk.copy(alpha = 0.82f),
                            1.0f to OledInk,
                        ),
                    ),
            )

            IconButton(
                onClick = onBack,
                modifier = Modifier
                    .align(Alignment.TopStart)
                    .padding(14.dp)
                    .size(48.dp)
                    .clip(CircleShape)
                    .background(OledInk.copy(alpha = 0.72f)),
            ) {
                Icon(
                    imageVector = Icons.AutoMirrored.Rounded.ArrowBack,
                    contentDescription = "Quay lại",
                    tint = TextPrimary,
                )
            }

            Row(
                modifier = Modifier
                    .align(Alignment.BottomStart)
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 12.dp),
                horizontalArrangement = Arrangement.spacedBy(14.dp),
                verticalAlignment = Alignment.Bottom,
            ) {
                Surface(
                    shape = RoundedCornerShape(14.dp),
                    border = BorderStroke(1.5.dp, CinemaGold.copy(alpha = 0.55f)),
                    modifier = Modifier
                        .width(104.dp)
                        .aspectRatio(0.68f),
                ) {
                    MoviePoster(
                        posterUrl = movie.movie.posterUrl,
                        contentDescription = displayTitle(movie),
                        modifier = Modifier.fillMaxSize(),
                    )
                }

                Column(
                    modifier = Modifier.weight(1f),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Text(
                        text = displayTitle(movie),
                        style = MaterialTheme.typography.headlineMedium,
                        maxLines = 3,
                        overflow = TextOverflow.Ellipsis,
                    )
                    if (movie.localTitle.isNotBlank() && movie.localTitle != movie.movie.title) {
                        Text(
                            text = movie.movie.title,
                            style = MaterialTheme.typography.bodySmall,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        val movieYear = movie.movie.year
                        if (movieYear != null && movieYear > 0) {
                            Text(
                                text = movieYear.toString(),
                                style = MaterialTheme.typography.labelMedium,
                                color = TextMuted,
                            )
                        }
                        if (movie.movie.voteAverage > 0.0) {
                            Surface(
                                shape = RoundedCornerShape(8.dp),
                                color = SurfaceElevated,
                                border = BorderStroke(1.dp, CinemaGold.copy(alpha = 0.45f)),
                            ) {
                                Row(
                                    modifier = Modifier.padding(horizontal = 7.dp, vertical = 3.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(3.dp),
                                ) {
                                    Icon(
                                        imageVector = Icons.Rounded.Star,
                                        contentDescription = null,
                                        tint = CinemaGold,
                                        modifier = Modifier.size(13.dp),
                                    )
                                    Text(
                                        text = formatRating(movie.movie.voteAverage),
                                        style = MaterialTheme.typography.labelSmall,
                                        color = CinemaGold,
                                        fontWeight = FontWeight.Bold,
                                    )
                                }
                            }
                        }
                        Surface(
                            shape = RoundedCornerShape(8.dp),
                            color = SurfaceElevated,
                            border = BorderStroke(1.dp, BorderSubtle),
                        ) {
                            Text(
                                text = "BPR ${formatScore(movie.score)}",
                                style = MaterialTheme.typography.labelSmall,
                                color = CinemaGold,
                                modifier = Modifier.padding(horizontal = 7.dp, vertical = 3.dp),
                            )
                        }
                    }
                }
            }
        }

        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            if (genres.isNotEmpty()) {
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    genres.forEach { g ->
                        GenreChip(label = translateGenre(g), highlighted = true)
                    }
                }
            }

            // Primary Watch & Trailer CTAs on YouTube (streaming only, never downloaded)
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Button(
                    onClick = {
                        haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                        openMovieOnYouTube(context, movie.movie.title, movie.movie.year)
                    },
                    colors = ButtonDefaults.buttonColors(
                        containerColor = CinemaGold,
                        contentColor = Color(0xFF14110B),
                    ),
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier
                        .weight(1f)
                        .heightIn(min = 50.dp),
                ) {
                    Icon(
                        imageVector = Icons.Rounded.PlayArrow,
                        contentDescription = null,
                        modifier = Modifier.size(20.dp),
                    )
                    Spacer(Modifier.width(5.dp))
                    Text(
                        text = "Xem phim",
                        style = MaterialTheme.typography.titleMedium,
                        color = Color(0xFF14110B),
                        fontWeight = FontWeight.Bold,
                    )
                }

                OutlinedButton(
                    onClick = {
                        haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                        onResolveTrailer(movie) { resolvedUrl ->
                            openTrailerOnYouTube(
                                context = context,
                                title = movie.movie.title,
                                year = movie.movie.year,
                                trailerUrl = resolvedUrl.ifBlank { movie.movie.trailerUrl },
                                trailerKey = movie.movie.trailerKey,
                            )
                        }
                    },
                    border = BorderStroke(1.2.dp, CinemaGold.copy(alpha = 0.7f)),
                    colors = ButtonDefaults.outlinedButtonColors(
                        contentColor = CinemaGold,
                    ),
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier
                        .weight(1f)
                        .heightIn(min = 50.dp),
                ) {
                    Icon(
                        imageVector = Icons.Rounded.Movie,
                        contentDescription = null,
                        modifier = Modifier.size(18.dp),
                    )
                    Spacer(Modifier.width(5.dp))
                    Text(
                        text = "Xem Trailer",
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                    )
                }
            }

            // Favorite & Watchlist Actions
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                OutlinedButton(
                    onClick = {
                        haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                        val adding = !movie.favorite
                        onFav(movie)
                        feedbackBanner = if (adding) {
                            "Đã thêm vào Yêu thích"
                        } else {
                            "Đã bỏ khỏi Yêu thích"
                        }
                    },
                    border = BorderStroke(
                        1.2.dp,
                        if (movie.favorite) CinemaCrimson else BorderSubtle,
                    ),
                    colors = ButtonDefaults.outlinedButtonColors(
                        containerColor = favContainerColor,
                        contentColor = favContentColor,
                    ),
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier
                        .weight(1f)
                        .heightIn(min = 48.dp),
                ) {
                    Icon(
                        imageVector = if (movie.favorite) Icons.Rounded.Favorite else Icons.Rounded.FavoriteBorder,
                        contentDescription = null,
                        tint = if (movie.favorite) Color.White else CinemaCrimson,
                        modifier = Modifier.size(18.dp),
                    )
                    Spacer(Modifier.width(6.dp))
                    Text(
                        text = if (movie.favorite) "Đã thích" else "Yêu thích",
                        fontWeight = FontWeight.Bold,
                    )
                }

                OutlinedButton(
                    onClick = {
                        haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                        val adding = !movie.watchlist
                        onWatch(movie)
                        feedbackBanner = if (adding) {
                            "Đã lưu vào Watchlist"
                        } else {
                            "Đã bỏ khỏi Watchlist"
                        }
                    },
                    border = BorderStroke(
                        1.2.dp,
                        if (movie.watchlist) CinemaEmerald else BorderSubtle,
                    ),
                    colors = ButtonDefaults.outlinedButtonColors(
                        containerColor = watchBgColor,
                        contentColor = watchTextColor,
                    ),
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier
                        .weight(1f)
                        .heightIn(min = 48.dp),
                ) {
                    Icon(
                        imageVector = if (movie.watchlist) Icons.Rounded.BookmarkAdded else Icons.Rounded.BookmarkAdd,
                        contentDescription = null,
                        modifier = Modifier.size(18.dp),
                    )
                    Spacer(Modifier.width(6.dp))
                    Text(
                        text = if (movie.watchlist) "Đã lưu" else "Watchlist",
                        fontWeight = FontWeight.SemiBold,
                    )
                }
            }

            AnimatedVisibility(visible = feedbackBanner != null, enter = fadeIn(), exit = fadeOut()) {
                feedbackBanner?.let { msg ->
                    Surface(
                        shape = RoundedCornerShape(12.dp),
                        color = CinemaGold.copy(alpha = 0.14f),
                        border = BorderStroke(1.dp, CinemaGold.copy(alpha = 0.45f)),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(
                            text = msg,
                            style = MaterialTheme.typography.labelMedium,
                            color = CinemaGold,
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                        )
                    }
                }
            }

            // Interactive 1-5 star rating card
            Surface(
                shape = RoundedCornerShape(18.dp),
                color = SurfaceElevated,
                border = BorderStroke(1.dp, BorderSubtle),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(
                    modifier = Modifier.padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = "Đánh giá phim",
                            style = MaterialTheme.typography.titleMedium,
                        )
                        if (movie.rating != null) {
                            Text(
                                text = "Bạn chấm ${movie.rating.toInt()}★",
                                style = MaterialTheme.typography.labelMedium,
                                color = CinemaGold,
                            )
                        }
                    }

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        for (star in 1..5) {
                            val active = movie.rating?.toInt() == star
                            val chipBg by animateColorAsState(
                                targetValue = if (active) CinemaGold else SurfaceDark,
                                label = "star_bg_$star",
                            )
                            Surface(
                                shape = RoundedCornerShape(12.dp),
                                color = chipBg,
                                border = BorderStroke(
                                    1.2.dp,
                                    if (active) CinemaGold else BorderSubtle,
                                ),
                                modifier = Modifier
                                    .weight(1f)
                                    .heightIn(min = 48.dp)
                                    .clip(RoundedCornerShape(12.dp))
                                    .clickable {
                                        haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                                        onRate(movie, star.toFloat())
                                        feedbackBanner = "Đã chấm ${star}★ cho phim này"
                                    },
                            ) {
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.Center,
                                    modifier = Modifier.padding(vertical = 10.dp),
                                ) {
                                    Text(
                                        text = "$star",
                                        style = MaterialTheme.typography.labelMedium,
                                        color = if (active) Color(0xFF14110B) else TextPrimary,
                                        fontWeight = FontWeight.Bold,
                                    )
                                    Spacer(Modifier.width(2.dp))
                                    Icon(
                                        imageVector = Icons.Rounded.Star,
                                        contentDescription = "$star sao",
                                        tint = if (active) Color(0xFF14110B) else CinemaGold,
                                        modifier = Modifier.size(14.dp),
                                    )
                                }
                            }
                        }
                    }
                }
            }

            // Synopsis Card
            Surface(
                shape = RoundedCornerShape(18.dp),
                color = SurfaceElevated,
                border = BorderStroke(1.dp, BorderSubtle),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(
                    modifier = Modifier.padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = "Nội dung phim",
                            style = MaterialTheme.typography.titleMedium,
                        )
                        if (movie.overviewLang.isNotBlank()) {
                            Surface(
                                shape = RoundedCornerShape(6.dp),
                                color = CinemaGold.copy(alpha = 0.14f),
                            ) {
                                Text(
                                    text = movie.overviewLang.uppercase(Locale.US),
                                    style = MaterialTheme.typography.labelSmall,
                                    color = CinemaGold,
                                    modifier = Modifier.padding(horizontal = 7.dp, vertical = 2.dp),
                                )
                            }
                        }
                    }
                    Text(
                        text = movie.movie.overview.ifBlank {
                            "Chưa có mô tả chi tiết cho phim này."
                        },
                        style = MaterialTheme.typography.bodyMedium,
                        color = Color(0xFFE2E8F0),
                    )
                }
            }

            if (similar.isNotEmpty()) {
                SectionHeader(title = "Phim tương tự")
                LazyRow(
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    items(
                        items = similar,
                        key = { "sim_${it.movie.movieId}" },
                    ) { sim ->
                        StreamingMovieCard(
                            item = sim,
                            onClick = { onOpen(sim) },
                            onToggleFavorite = { onFav(sim) },
                            onToggleWatchlist = { onWatch(sim) },
                            modifier = Modifier.width(156.dp),
                        )
                    }
                }
            }

            TextButton(
                onClick = { showReportDialog = true },
                modifier = Modifier.align(Alignment.CenterHorizontally),
            ) {
                Text(
                    text = "Báo cáo sai thông tin hoặc phim trùng lặp",
                    style = MaterialTheme.typography.labelMedium,
                    color = TextMuted,
                )
            }

            Spacer(Modifier.height(20.dp))
        }
    }

    if (showReportDialog) {
        AlertDialog(
            onDismissRequest = { showReportDialog = false },
            containerColor = SurfaceElevated,
            titleContentColor = TextPrimary,
            textContentColor = TextMuted,
            title = { Text("Báo cáo thông tin phim") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("Chọn vấn đề bạn gặp phải với phim này:")
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        FilterChip(
                            selected = reportType == "wrong_info",
                            onClick = { reportType = "wrong_info" },
                            label = { Text("Sai thông tin") },
                        )
                        FilterChip(
                            selected = reportType == "duplicate",
                            onClick = { reportType = "duplicate" },
                            label = { Text("Trùng phim") },
                        )
                    }
                    OutlinedTextField(
                        value = reportNote,
                        onValueChange = { reportNote = it },
                        label = { Text("Mô tả thêm (tùy chọn)") },
                        placeholder = { Text("Ví dụ: sai năm phát hành, hỏng poster...") },
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = CinemaGold,
                            unfocusedBorderColor = BorderSubtle,
                            focusedTextColor = TextPrimary,
                            unfocusedTextColor = TextPrimary,
                        ),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        showReportDialog = false
                        onReport(
                            movie,
                            reportType,
                            reportNote.ifBlank { if (reportType == "duplicate") "Phim bị trùng lặp" else "Sai thông tin phim" },
                        ) { msg ->
                            feedbackBanner = msg
                        }
                    },
                ) {
                    Text("Gửi báo cáo", color = CinemaGold, fontWeight = FontWeight.Bold)
                }
            },
            dismissButton = {
                TextButton(onClick = { showReportDialog = false }) {
                    Text("Hủy", color = TextPrimary)
                }
            },
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ContributeScreen(
    state: AppUiState,
    onSearch: (String) -> Unit,
    onPreview: (Int) -> Unit,
    onConfirm: () -> Unit,
    onConnectServer: (String) -> Unit = {},
) {
    val contrib = state.contribution
    var queryInput by rememberSaveable { mutableStateOf(contrib.query) }
    var serverInput by rememberSaveable(contrib.suggestedServerUrl) {
        mutableStateOf(contrib.suggestedServerUrl)
    }

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .background(OledInk),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item(key = "contrib_header") {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(
                    text = "Đóng góp phim mới",
                    style = MaterialTheme.typography.headlineMedium,
                )
                Text(
                    text = "Nhập tên phim bạn muốn bổ sung để gửi về hệ thống xét duyệt.",
                    style = MaterialTheme.typography.bodySmall,
                    color = TextMuted,
                )
            }
        }

        item(key = "contrib_input_card") {
            Surface(
                shape = RoundedCornerShape(18.dp),
                color = SurfaceElevated,
                border = BorderStroke(1.dp, BorderSubtle),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(
                    modifier = Modifier.padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    OutlinedTextField(
                        value = queryInput,
                        onValueChange = { queryInput = it },
                        label = { Text("Tên phim cần đóng góp") },
                        placeholder = { Text("Ví dụ: Interstellar, Parasite, Mai...") },
                        singleLine = true,
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = CinemaGold,
                            unfocusedBorderColor = BorderSubtle,
                            focusedTextColor = TextPrimary,
                            unfocusedTextColor = TextPrimary,
                            focusedLabelColor = CinemaGold,
                            unfocusedLabelColor = TextMuted,
                        ),
                        modifier = Modifier.fillMaxWidth(),
                    )

                    Button(
                        onClick = { onSearch(queryInput) },
                        enabled = !contrib.loading,
                        colors = ButtonDefaults.buttonColors(
                            containerColor = CinemaGold,
                            contentColor = Color(0xFF14110B),
                        ),
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier
                            .fillMaxWidth()
                            .heightIn(min = 48.dp),
                    ) {
                        if (contrib.loading) {
                            CircularProgressIndicator(
                                modifier = Modifier.size(18.dp),
                                strokeWidth = 2.dp,
                                color = Color(0xFF14110B),
                            )
                            Spacer(Modifier.width(8.dp))
                        } else {
                            Icon(
                                imageVector = Icons.Rounded.Search,
                                contentDescription = null,
                                modifier = Modifier.size(18.dp),
                            )
                            Spacer(Modifier.width(6.dp))
                        }
                        Text(
                            text = if (contrib.loading) "Đang tìm kiếm..." else "Tìm phim",
                            fontWeight = FontWeight.Bold,
                        )
                    }

                    if (contrib.message.isNotBlank()) {
                        Text(
                            text = contrib.message,
                            style = MaterialTheme.typography.bodySmall,
                            color = CinemaGold,
                        )
                    }

                    if (contrib.needsServerSetup && contrib.previewMovie == null) {
                        OutlinedTextField(
                            value = serverInput,
                            onValueChange = { serverInput = it },
                            label = { Text("Địa chỉ máy chủ (ngrok / IP Wi-Fi)") },
                            placeholder = { Text("Ví dụ: https://xxxx.ngrok-free.app") },
                            singleLine = true,
                            colors = OutlinedTextFieldDefaults.colors(
                                focusedBorderColor = CinemaGold,
                                unfocusedBorderColor = BorderSubtle,
                                focusedTextColor = TextPrimary,
                                unfocusedTextColor = TextPrimary,
                            ),
                            modifier = Modifier.fillMaxWidth(),
                        )
                        OutlinedButton(
                            onClick = { onConnectServer(serverInput) },
                            enabled = !contrib.loading,
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Text("Kết nối máy chủ", color = CinemaGold, fontWeight = FontWeight.SemiBold)
                        }
                    }
                }
            }
        }

        val preview = contrib.previewMovie
        if (preview != null) {
            item(key = "contrib_preview") {
                val approved = contrib.previewApproved
                Surface(
                    shape = RoundedCornerShape(18.dp),
                    color = SurfaceElevated,
                    border = BorderStroke(
                        1.4.dp,
                        if (approved) CinemaEmerald.copy(alpha = 0.7f) else CinemaCrimson.copy(alpha = 0.75f),
                    ),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column(
                        modifier = Modifier.padding(16.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Text(
                            text = "Xác nhận thông tin phim",
                            style = MaterialTheme.typography.titleMedium,
                            color = if (approved) CinemaEmerald else CinemaCrimson,
                        )
                        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            Surface(
                                shape = RoundedCornerShape(10.dp),
                                border = BorderStroke(1.dp, BorderSubtle),
                                modifier = Modifier
                                    .width(92.dp)
                                    .aspectRatio(0.68f),
                            ) {
                                MoviePoster(
                                    posterUrl = preview.posterUrl,
                                    contentDescription = preview.localTitle.ifBlank { preview.datasetTitle },
                                    modifier = Modifier.fillMaxSize(),
                                )
                            }
                            Column(
                                modifier = Modifier.weight(1f),
                                verticalArrangement = Arrangement.spacedBy(5.dp),
                            ) {
                                Text(
                                    text = preview.localTitle.ifBlank { preview.datasetTitle },
                                    style = MaterialTheme.typography.titleMedium,
                                )
                                Text(
                                    text = "${preview.datasetTitle} · ★ ${formatRating(preview.voteAverage)}",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = TextMuted,
                                )
                                FlowRow(
                                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                                    verticalArrangement = Arrangement.spacedBy(5.dp),
                                ) {
                                    parseGenres(preview.genres).forEach { g ->
                                        GenreChip(label = translateGenre(g), highlighted = true)
                                    }
                                }
                            }
                        }

                        if (preview.overview.isNotBlank()) {
                            Text(
                                text = preview.overview,
                                style = MaterialTheme.typography.bodySmall,
                                color = TextPrimary,
                                maxLines = 4,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }

                        Surface(
                            shape = RoundedCornerShape(10.dp),
                            color = if (approved) CinemaEmerald.copy(alpha = 0.14f) else CinemaCrimson.copy(alpha = 0.14f),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Text(
                                text = contrib.previewReason,
                                style = MaterialTheme.typography.labelMedium,
                                color = if (approved) CinemaEmerald else CinemaCrimson,
                                modifier = Modifier.padding(10.dp),
                            )
                        }

                        Button(
                            onClick = onConfirm,
                            enabled = approved && !contrib.loading,
                            colors = ButtonDefaults.buttonColors(
                                containerColor = if (approved) CinemaEmerald else SurfaceDark,
                                contentColor = Color(0xFF041D0D),
                            ),
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .heightIn(min = 48.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Rounded.CheckCircle,
                                contentDescription = null,
                                modifier = Modifier.size(18.dp),
                            )
                            Spacer(Modifier.width(6.dp))
                            Text(
                                text = if (approved) "Gửi đóng góp chờ duyệt" else "Phim đã có trong kho",
                                fontWeight = FontWeight.Bold,
                            )
                        }

                        if (contrib.message.isNotBlank()) {
                            Text(
                                text = contrib.message,
                                style = MaterialTheme.typography.bodySmall,
                                color = if (contrib.needsServerSetup) CinemaCrimson else CinemaGold,
                            )
                        }

                        if (contrib.needsServerSetup) {
                            OutlinedTextField(
                                value = serverInput,
                                onValueChange = { serverInput = it },
                                label = { Text("Địa chỉ máy chủ (IP trên Wi-Fi)") },
                                placeholder = { Text("Ví dụ: 192.168.1.15:7860") },
                                singleLine = true,
                                colors = OutlinedTextFieldDefaults.colors(
                                    focusedBorderColor = CinemaGold,
                                    unfocusedBorderColor = BorderSubtle,
                                    focusedTextColor = TextPrimary,
                                    unfocusedTextColor = TextPrimary,
                                ),
                                modifier = Modifier.fillMaxWidth(),
                            )
                            OutlinedButton(
                                onClick = { onConnectServer(serverInput) },
                                enabled = !contrib.loading,
                                shape = RoundedCornerShape(12.dp),
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Text("Kết nối lại máy chủ", color = CinemaGold, fontWeight = FontWeight.SemiBold)
                            }
                        }
                    }
                }
            }
        }

        if (contrib.results.isNotEmpty()) {
            item(key = "contrib_res_header") {
                SectionHeader(title = "Chọn đúng phim bạn muốn đóng góp")
            }
            items(
                items = contrib.results,
                key = { "cand_${it.tmdbId}" },
            ) { cand ->
                Surface(
                    shape = RoundedCornerShape(16.dp),
                    color = SurfaceElevated,
                    border = BorderStroke(
                        1.dp,
                        if (cand.isDuplicate) CinemaCrimson.copy(alpha = 0.45f) else BorderSubtle,
                    ),
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(16.dp))
                        .clickable(enabled = !contrib.loading) { onPreview(cand.tmdbId) },
                ) {
                    Row(
                        modifier = Modifier.padding(12.dp),
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Surface(
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier
                                .width(64.dp)
                                .aspectRatio(0.68f),
                        ) {
                            MoviePoster(
                                posterUrl = cand.posterUrl,
                                contentDescription = cand.localTitle.ifBlank { cand.originalTitle },
                                modifier = Modifier.fillMaxSize(),
                            )
                        }
                        Column(
                            modifier = Modifier.weight(1f),
                            verticalArrangement = Arrangement.spacedBy(4.dp),
                        ) {
                            Text(
                                text = cand.localTitle.ifBlank { cand.originalTitle },
                                style = MaterialTheme.typography.titleMedium,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Text(
                                text = "${cand.originalTitle}${cand.year?.let { " ($it)" } ?: ""} · ★ ${formatRating(cand.voteAverage)}",
                                style = MaterialTheme.typography.bodySmall,
                                color = TextMuted,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Text(
                                text = if (cand.isDuplicate) "Đã có trong kho phim" else "Có thể đóng góp · Nhấn để chọn",
                                style = MaterialTheme.typography.labelSmall,
                                color = if (cand.isDuplicate) CinemaCrimson else CinemaEmerald,
                            )
                        }
                        Icon(
                            imageVector = Icons.Rounded.AddCircleOutline,
                            contentDescription = "Chọn phim",
                            tint = if (cand.isDuplicate) TextMuted else CinemaGold,
                        )
                    }
                }
            }
        }
    }
}

@Composable
fun AiStatusScreen(
    state: AppUiState,
    onRetrain: () -> Unit,
    onReset: () -> Unit,
    onOpen: (MovieUi) -> Unit,
) {
    var showResetDialog by remember { mutableStateOf(false) }

    val tasteProfile = remember(state.favorites, state.recommended) {
        val source = if (state.favorites.isNotEmpty()) state.favorites else state.recommended.take(15)
        val counts = linkedMapOf<String, Int>()
        for (item in source) {
            for (g in parseGenres(item.movie.genres)) {
                val label = translateGenre(g)
                counts[label] = (counts[label] ?: 0) + 1
            }
        }
        val maxVal = (counts.values.maxOrNull() ?: 1).coerceAtLeast(1)
        counts.entries
            .sortedByDescending { it.value }
            .take(6)
            .map { Triple(it.key, it.value, it.value.toFloat() / maxVal.toFloat()) }
    }

    val updatedText = remember(state.lastUpdatedAt) {
        if (state.lastUpdatedAt <= 0L) {
            "Chưa cập nhật"
        } else {
            SimpleDateFormat("HH:mm:ss dd/MM", Locale.getDefault()).format(Date(state.lastUpdatedAt))
        }
    }

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .background(OledInk),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item(key = "ai_banner") {
            Surface(
                shape = RoundedCornerShape(20.dp),
                color = SurfaceElevated,
                border = BorderStroke(1.dp, CinemaGold.copy(alpha = 0.4f)),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(
                    modifier = Modifier.padding(18.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.AutoAwesome,
                            contentDescription = null,
                            tint = CinemaGold,
                        )
                        Text(
                            text = "EdgeRec Engine",
                            style = MaterialTheme.typography.titleLarge,
                        )
                    }
                    Text(
                        text = state.status,
                        style = MaterialTheme.typography.bodyMedium,
                        color = CinemaGold,
                    )
                    Text(
                        text = "Cập nhật gần nhất: $updatedText",
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
            }
        }

        item(key = "ai_kpis") {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                MetricBox(
                    label = "Bước cập nhật",
                    value = state.updateCount.toString(),
                    accent = CinemaGold,
                    modifier = Modifier.weight(1f),
                )
                MetricBox(
                    label = "Loss",
                    value = String.format(Locale.US, "%.4f", state.lastLoss),
                    accent = CinemaCrimson,
                    modifier = Modifier.weight(1f),
                )
            }
        }

        item(key = "ai_controls") {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Button(
                    onClick = onRetrain,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = CinemaGold,
                        contentColor = Color(0xFF14110B),
                    ),
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier
                        .weight(1f)
                        .heightIn(min = 48.dp),
                ) {
                    Icon(
                        imageVector = Icons.Rounded.Refresh,
                        contentDescription = null,
                        modifier = Modifier.size(18.dp),
                    )
                    Spacer(Modifier.width(6.dp))
                    Text("Cập nhật lại", fontWeight = FontWeight.Bold)
                }

                OutlinedButton(
                    onClick = { showResetDialog = true },
                    border = BorderStroke(1.dp, CinemaCrimson.copy(alpha = 0.7f)),
                    colors = ButtonDefaults.outlinedButtonColors(
                        contentColor = CinemaCrimson,
                    ),
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier
                        .weight(1f)
                        .heightIn(min = 48.dp),
                ) {
                    Icon(
                        imageVector = Icons.Rounded.RestartAlt,
                        contentDescription = null,
                        modifier = Modifier.size(18.dp),
                    )
                    Spacer(Modifier.width(6.dp))
                    Text("Đặt lại", fontWeight = FontWeight.SemiBold)
                }
            }
        }

        if (tasteProfile.isNotEmpty()) {
            item(key = "ai_taste") {
                Surface(
                    shape = RoundedCornerShape(18.dp),
                    color = SurfaceElevated,
                    border = BorderStroke(1.dp, BorderSubtle),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column(
                        modifier = Modifier.padding(16.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Text(
                            text = "Hồ sơ thể loại nổi bật",
                            style = MaterialTheme.typography.titleMedium,
                        )
                        tasteProfile.forEach { (genreName, count, ratio) ->
                            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                ) {
                                    Text(
                                        text = genreName,
                                        style = MaterialTheme.typography.bodySmall,
                                        color = TextPrimary,
                                    )
                                    Text(
                                        text = "$count phim",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = CinemaGold,
                                    )
                                }
                                LinearProgressIndicator(
                                    progress = { ratio },
                                    color = CinemaGold,
                                    trackColor = SurfaceDark,
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .height(6.dp)
                                        .clip(RoundedCornerShape(99.dp)),
                                )
                            }
                        }
                    }
                }
            }
        }

        if (state.recommended.isNotEmpty()) {
            item(key = "ai_top_header") {
                SectionHeader(title = "Top 5 đề xuất")
            }

            itemsIndexed(
                items = state.recommended.take(5),
                key = { _, it -> "ai_top_${it.movie.movieId}" },
            ) { idx, item ->
                Surface(
                    shape = RoundedCornerShape(14.dp),
                    color = SurfaceElevated,
                    border = BorderStroke(1.dp, BorderSubtle),
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(14.dp))
                        .clickable { onOpen(item) },
                ) {
                    Row(
                        modifier = Modifier.padding(12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        Text(
                            text = "#${idx + 1}",
                            style = MaterialTheme.typography.titleLarge,
                            color = CinemaGold,
                            modifier = Modifier.width(32.dp),
                        )
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = displayTitle(item),
                                style = MaterialTheme.typography.titleMedium,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Text(
                                text = parseGenres(item.movie.genres).joinToString(" · ") { translateGenre(it) },
                                style = MaterialTheme.typography.bodySmall,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                        Surface(
                            shape = RoundedCornerShape(8.dp),
                            color = CinemaGold.copy(alpha = 0.16f),
                        ) {
                            Text(
                                text = formatScore(item.score),
                                style = MaterialTheme.typography.labelMedium,
                                color = CinemaGold,
                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                            )
                        }
                    }
                }
            }
        }
    }

    AnimatedVisibility(visible = showResetDialog, enter = fadeIn(), exit = fadeOut()) {
        AlertDialog(
            onDismissRequest = { showResetDialog = false },
            containerColor = SurfaceElevated,
            titleContentColor = TextPrimary,
            textContentColor = TextMuted,
            title = { Text("Đặt lại về mặc định?") },
            text = {
                Text("Hành động này sẽ xóa lịch sử Yêu thích và Đánh giá sao trên thiết bị để đặt lại gợi ý về trạng thái ban đầu (Watchlist vẫn được giữ lại).")
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        showResetDialog = false
                        onReset()
                    },
                ) {
                    Text("Đặt lại", color = CinemaCrimson, fontWeight = FontWeight.Bold)
                }
            },
            dismissButton = {
                TextButton(onClick = { showResetDialog = false }) {
                    Text("Hủy", color = TextPrimary)
                }
            },
        )
    }
}

@Composable
private fun MetricBox(
    label: String,
    value: String,
    accent: Color,
    modifier: Modifier = Modifier,
) {
    Surface(
        modifier = modifier,
        shape = RoundedCornerShape(16.dp),
        color = SurfaceElevated,
        border = BorderStroke(1.dp, BorderSubtle),
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            Text(
                text = label,
                style = MaterialTheme.typography.labelSmall,
                color = TextMuted,
            )
            Text(
                text = value,
                style = MaterialTheme.typography.headlineMedium,
                color = accent,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}
