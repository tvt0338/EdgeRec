package com.edgerec.app.ui.components

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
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
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.PageSize
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.BookmarkAdd
import androidx.compose.material.icons.rounded.BookmarkAdded
import androidx.compose.material.icons.rounded.ChevronLeft
import androidx.compose.material.icons.rounded.ChevronRight
import androidx.compose.material.icons.rounded.Favorite
import androidx.compose.material.icons.rounded.FavoriteBorder
import androidx.compose.material.icons.rounded.Movie
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Star
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil.compose.SubcomposeAsyncImage
import coil.request.ImageRequest
import com.edgerec.app.ui.MovieUi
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
import kotlinx.coroutines.launch
import java.util.Locale
import kotlin.math.absoluteValue

private val GENRE_VI = mapOf(
    "Action" to "Hành động",
    "Adventure" to "Phiêu lưu",
    "Animation" to "Hoạt hình",
    "Children's" to "Thiếu nhi",
    "Comedy" to "Hài",
    "Crime" to "Hình sự",
    "Documentary" to "Tài liệu",
    "Drama" to "Tâm lý",
    "Fantasy" to "Giả tưởng",
    "Film-Noir" to "Phim Đen",
    "Horror" to "Kinh dị",
    "Musical" to "Âm nhạc",
    "Mystery" to "Bí ẩn",
    "Romance" to "Tình cảm",
    "Sci-Fi" to "Viễn tưởng",
    "Thriller" to "Giật gân",
    "War" to "Chiến tranh",
    "Western" to "Viễn Tây",
)

val GENRE_FILTER_OPTIONS: List<Pair<String, String>> = listOf(
    "" to "Tất cả",
    "Action" to "Hành động",
    "Adventure" to "Phiêu lưu",
    "Animation" to "Hoạt hình",
    "Comedy" to "Hài",
    "Crime" to "Hình sự",
    "Drama" to "Tâm lý",
    "Sci-Fi" to "Viễn tưởng",
    "Thriller" to "Giật gân",
    "Romance" to "Tình cảm",
    "Horror" to "Kinh dị",
    "Fantasy" to "Giả tưởng",
    "Mystery" to "Bí ẩn",
    "War" to "Chiến tranh",
    "Documentary" to "Tài liệu",
)

fun translateGenre(raw: String): String = GENRE_VI[raw.trim()] ?: raw.trim()

fun parseGenres(raw: String): List<String> =
    raw.split("|", ",")
        .map { it.trim() }
        .filter { it.isNotEmpty() }

fun displayTitle(item: MovieUi): String =
    item.localTitle.ifBlank { item.movie.title }

fun datasetMovieName(title: String): String {
    val noYear = title.trim().replace(Regex("\\s*\\(\\d{4}\\)\\s*$"), "").trim()
    val articleMatch = Regex("^(.+),\\s*(The|A|An)$", RegexOption.IGNORE_CASE).matchEntire(noYear)
    return if (articleMatch != null) {
        "${articleMatch.groupValues[2]} ${articleMatch.groupValues[1]}".trim()
    } else {
        noYear
    }
}

fun buildYouTubeWatchQuery(title: String, year: Int?): String {
    val name = datasetMovieName(title)
    val parsedYear = year ?: Regex("\\((\\d{4})\\)\\s*$").find(title.trim())?.groupValues?.getOrNull(1)?.toIntOrNull()
    return if (parsedYear != null && parsedYear > 0) {
        "Phim $name $parsedYear"
    } else {
        "Phim $name"
    }
}

fun openMovieOnYouTube(context: Context, title: String, year: Int? = null) {
    val query = buildYouTubeWatchQuery(title, year)
    openYouTubeSearch(context, query)
}

fun openTrailerOnYouTube(
    context: Context,
    title: String,
    year: Int? = null,
    trailerUrl: String = "",
    trailerKey: String = "",
) {
    val directUrl = when {
        trailerUrl.isNotBlank() -> trailerUrl.trim()
        trailerKey.isNotBlank() -> "https://www.youtube.com/watch?v=${Uri.encode(trailerKey.trim())}"
        else -> ""
    }
    if (directUrl.isNotEmpty()) {
        val directUri = Uri.parse(directUrl)
        val ytApp = Intent(Intent.ACTION_VIEW, directUri).apply {
            setPackage("com.google.android.youtube")
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        val browser = Intent(Intent.ACTION_VIEW, directUri).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        for (candidate in listOf(ytApp, browser)) {
            try {
                context.startActivity(candidate)
                return
            } catch (_: Exception) {
            }
        }
    }
    val name = datasetMovieName(title)
    val parsedYear = year ?: Regex("\\((\\d{4})\\)\\s*$").find(title.trim())?.groupValues?.getOrNull(1)?.toIntOrNull()
    val query = if (parsedYear != null && parsedYear > 0) "Trailer $name $parsedYear" else "Trailer $name"
    openYouTubeSearch(context, query)
}

private fun openYouTubeSearch(context: Context, query: String) {
    val encoded = Uri.encode(query)
    val searchUri = Uri.parse("https://www.youtube.com/results?search_query=$encoded")

    val youtubeViewIntent = Intent(Intent.ACTION_VIEW, searchUri).apply {
        setPackage("com.google.android.youtube")
        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }
    val youtubeSearchIntent = Intent(Intent.ACTION_SEARCH).apply {
        setPackage("com.google.android.youtube")
        putExtra("query", query)
        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }
    val browserFallbackIntent = Intent(Intent.ACTION_VIEW, searchUri).apply {
        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }

    for (candidate in listOf(youtubeViewIntent, youtubeSearchIntent, browserFallbackIntent)) {
        try {
            context.startActivity(candidate)
            return
        } catch (_: Exception) {
        }
    }
}

fun formatScore(score: Float): String = String.format(Locale.US, "%.2f", score)

fun formatRating(rating: Double): String = String.format(Locale.US, "%.1f", rating)

private fun lerpFloat(start: Float, stop: Float, fraction: Float): Float =
    start + (stop - start) * fraction

@Composable
fun MoviePoster(
    posterUrl: String?,
    contentDescription: String,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    if (posterUrl.isNullOrBlank()) {
        PosterPlaceholder(modifier = modifier)
    } else {
        SubcomposeAsyncImage(
            model = ImageRequest.Builder(context)
                .data(posterUrl)
                .crossfade(true)
                .build(),
            contentDescription = contentDescription,
            contentScale = ContentScale.Crop,
            modifier = modifier,
            loading = { PosterPlaceholder(modifier = Modifier.fillMaxSize()) },
            error = { PosterPlaceholder(modifier = Modifier.fillMaxSize()) },
        )
    }
}

@Composable
private fun PosterPlaceholder(modifier: Modifier = Modifier) {
    Box(
        modifier = modifier.background(
            Brush.linearGradient(
                listOf(SurfaceElevated, Color(0xFF1E2235), Color(0xFF131520)),
            ),
        ),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            imageVector = Icons.Rounded.Movie,
            contentDescription = null,
            tint = TextMuted.copy(alpha = 0.45f),
            modifier = Modifier.size(34.dp),
        )
    }
}

@Composable
fun SectionHeader(
    title: String,
    subtitle: String? = null,
    actionLabel: String? = null,
    onAction: (() -> Unit)? = null,
    modifier: Modifier = Modifier,
) {
    Row(
        modifier = modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                style = MaterialTheme.typography.titleLarge,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            if (!subtitle.isNullOrBlank()) {
                Spacer(Modifier.height(2.dp))
                Text(
                    text = subtitle,
                    style = MaterialTheme.typography.bodySmall,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
        if (actionLabel != null && onAction != null) {
            TextButton(onClick = onAction) {
                Text(
                    text = actionLabel,
                    style = MaterialTheme.typography.labelMedium,
                    color = CinemaGold,
                )
                Spacer(Modifier.width(2.dp))
                Icon(
                    imageVector = Icons.Rounded.ChevronRight,
                    contentDescription = null,
                    tint = CinemaGold,
                    modifier = Modifier.size(18.dp),
                )
            }
        }
    }
}

@Composable
fun GenreChip(
    label: String,
    highlighted: Boolean = false,
    modifier: Modifier = Modifier,
) {
    Surface(
        modifier = modifier,
        shape = RoundedCornerShape(6.dp),
        color = if (highlighted) CinemaGold.copy(alpha = 0.16f) else Color(0xFF1C2133),
        border = BorderStroke(
            width = 1.dp,
            color = if (highlighted) CinemaGold.copy(alpha = 0.45f) else BorderSubtle,
        ),
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall,
            color = if (highlighted) CinemaGold else TextMuted,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.padding(horizontal = 7.dp, vertical = 3.dp),
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun HeroSpotlightCard(
    item: MovieUi,
    onOpenDetail: () -> Unit,
    onToggleFavorite: () -> Unit,
    onToggleWatchlist: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val haptic = LocalHapticFeedback.current
    val genres = remember(item.movie.genres) { parseGenres(item.movie.genres).take(3) }

    Surface(
        modifier = modifier
            .fillMaxWidth()
            .heightIn(min = 340.dp)
            .clip(RoundedCornerShape(22.dp))
            .clickable(onClick = onOpenDetail),
        shape = RoundedCornerShape(22.dp),
        color = SurfaceElevated,
        border = BorderStroke(1.dp, BorderSubtle),
    ) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .heightIn(min = 340.dp),
        ) {
            MoviePoster(
                posterUrl = item.movie.posterUrl,
                contentDescription = displayTitle(item),
                modifier = Modifier.matchParentSize(),
            )

            Box(
                modifier = Modifier
                    .matchParentSize()
                    .background(
                        Brush.verticalGradient(
                            0.0f to OledInk.copy(alpha = 0.25f),
                            0.42f to OledInk.copy(alpha = 0.72f),
                            1.0f to OledInk.copy(alpha = 0.98f),
                        ),
                    ),
            )
            Box(
                modifier = Modifier
                    .matchParentSize()
                    .background(
                        Brush.horizontalGradient(
                            0.0f to OledInk.copy(alpha = 0.85f),
                            0.65f to OledInk.copy(alpha = 0.35f),
                            1.0f to Color.Transparent,
                        ),
                    ),
            )

            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .align(Alignment.BottomStart)
                    .padding(18.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Row(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Surface(
                        shape = RoundedCornerShape(99.dp),
                        color = CinemaCrimson.copy(alpha = 0.22f),
                        border = BorderStroke(1.dp, CinemaCrimson.copy(alpha = 0.55f)),
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Rounded.AutoAwesome,
                                contentDescription = null,
                                tint = CinemaGold,
                                modifier = Modifier.size(14.dp),
                            )
                            Text(
                                text = "ĐỀ XUẤT HÀNG ĐẦU",
                                style = MaterialTheme.typography.labelSmall,
                                color = TextPrimary,
                                fontWeight = FontWeight.Bold,
                            )
                        }
                    }

                    Surface(
                        shape = RoundedCornerShape(99.dp),
                        color = SurfaceDark.copy(alpha = 0.85f),
                        border = BorderStroke(1.dp, CinemaGold.copy(alpha = 0.45f)),
                    ) {
                        Text(
                            text = "BPR ${formatScore(item.score)}",
                            style = MaterialTheme.typography.labelSmall,
                            color = CinemaGold,
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp),
                        )
                    }
                }

                Text(
                    text = displayTitle(item),
                    style = MaterialTheme.typography.headlineLarge,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )

                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    val movieYear = item.movie.year
                    if (movieYear != null && movieYear > 0) {
                        Text(
                            text = movieYear.toString(),
                            style = MaterialTheme.typography.labelMedium,
                            color = TextMuted,
                        )
                    }
                    if (item.movie.voteAverage > 0.0) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(3.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Rounded.Star,
                                contentDescription = null,
                                tint = CinemaGold,
                                modifier = Modifier.size(15.dp),
                            )
                            Text(
                                text = "${formatRating(item.movie.voteAverage)} TMDB",
                                style = MaterialTheme.typography.labelMedium,
                                color = CinemaGold,
                            )
                        }
                    }
                }

                if (genres.isNotEmpty()) {
                    FlowRow(
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        genres.forEach { g ->
                            GenreChip(label = translateGenre(g), highlighted = false)
                        }
                    }
                }

                Text(
                    text = item.movie.overview.ifBlank {
                        "Khám phá bộ phim được xếp hạng cao dựa trên sở thích của bạn."
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = Color(0xFFCBD5E1),
                    maxLines = 3,
                    overflow = TextOverflow.Ellipsis,
                )

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Button(
                        onClick = onOpenDetail,
                        colors = ButtonDefaults.buttonColors(
                            containerColor = CinemaGold,
                            contentColor = Color(0xFF14110B),
                        ),
                        shape = RoundedCornerShape(12.dp),
                        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
                        modifier = Modifier.heightIn(min = 48.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.PlayArrow,
                            contentDescription = null,
                            modifier = Modifier.size(20.dp),
                        )
                        Spacer(Modifier.width(6.dp))
                        Text(
                            text = "Chi tiết",
                            style = MaterialTheme.typography.labelMedium,
                            color = Color(0xFF14110B),
                            fontWeight = FontWeight.Bold,
                        )
                    }

                    OutlinedButton(
                        onClick = {
                            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                            onToggleFavorite()
                        },
                        shape = RoundedCornerShape(12.dp),
                        border = BorderStroke(
                            1.dp,
                            if (item.favorite) CinemaCrimson else BorderSubtle,
                        ),
                        colors = ButtonDefaults.outlinedButtonColors(
                            containerColor = if (item.favorite) {
                                CinemaCrimson.copy(alpha = 0.18f)
                            } else {
                                SurfaceDark.copy(alpha = 0.72f)
                            },
                            contentColor = if (item.favorite) CinemaCrimson else TextPrimary,
                        ),
                        contentPadding = PaddingValues(horizontal = 12.dp),
                        modifier = Modifier.heightIn(min = 48.dp),
                    ) {
                        Icon(
                            imageVector = if (item.favorite) Icons.Rounded.Favorite else Icons.Rounded.FavoriteBorder,
                            contentDescription = "Yêu thích",
                            modifier = Modifier.size(18.dp),
                        )
                    }

                    OutlinedButton(
                        onClick = {
                            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                            onToggleWatchlist()
                        },
                        shape = RoundedCornerShape(12.dp),
                        border = BorderStroke(
                            1.dp,
                            if (item.watchlist) CinemaEmerald else BorderSubtle,
                        ),
                        colors = ButtonDefaults.outlinedButtonColors(
                            containerColor = if (item.watchlist) {
                                CinemaEmerald.copy(alpha = 0.16f)
                            } else {
                                SurfaceDark.copy(alpha = 0.72f)
                            },
                            contentColor = if (item.watchlist) CinemaEmerald else TextPrimary,
                        ),
                        contentPadding = PaddingValues(horizontal = 12.dp),
                        modifier = Modifier.heightIn(min = 48.dp),
                    ) {
                        Icon(
                            imageVector = if (item.watchlist) Icons.Rounded.BookmarkAdded else Icons.Rounded.BookmarkAdd,
                            contentDescription = "Watchlist",
                            modifier = Modifier.size(18.dp),
                        )
                    }
                }
            }
        }
    }
}

/**
 * Circular spotlight carousel that keeps the centered active movie bright
 * while dimming neighbor movies, automatically sliding right-to-left every 5 seconds.
 */
@Composable
fun CircularSpotlightRail(
    items: List<MovieUi>,
    onOpen: (MovieUi) -> Unit,
    onToggleFavorite: (MovieUi) -> Unit,
    onToggleWatchlist: (MovieUi) -> Unit,
    modifier: Modifier = Modifier,
    rankStart: Int = 2,
) {
    if (items.isEmpty()) return
    val count = items.size
    val virtualCycles = 1000
    val totalPages = if (count <= 1) count else count * virtualCycles
    val startPage = if (count <= 1) 0 else count * (virtualCycles / 2)
    val pagerState = rememberPagerState(initialPage = startPage, pageCount = { totalPages })
    val scope = rememberCoroutineScope()

    LaunchedEffect(pagerState.settledPage, count) {
        if (count <= 1) return@LaunchedEffect
        delay(5_000L)
        val nextPage = if (pagerState.currentPage + 1 < totalPages) {
            pagerState.currentPage + 1
        } else {
            startPage
        }
        pagerState.animateScrollToPage(
            page = nextPage,
            animationSpec = tween(durationMillis = 680, easing = FastOutSlowInEasing),
        )
    }

    Column(
        modifier = modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        BoxWithConstraints(modifier = Modifier.fillMaxWidth()) {
            val cardWidth = if (maxWidth > 540.dp) 198.dp else 174.dp
            val sidePadding = ((maxWidth - cardWidth) / 2f).coerceAtLeast(16.dp)

            HorizontalPager(
                state = pagerState,
                pageSize = PageSize.Fixed(cardWidth),
                contentPadding = PaddingValues(horizontal = sidePadding),
                pageSpacing = 12.dp,
                beyondViewportPageCount = 2,
                modifier = Modifier.fillMaxWidth(),
            ) { page ->
                val actualIdx = ((page % count) + count) % count
                val item = items[actualIdx]
                val dist = ((pagerState.currentPage - page) + pagerState.currentPageOffsetFraction)
                    .absoluteValue
                    .coerceIn(0f, 1f)
                val focus = 1f - dist
                val cardScale = lerpFloat(0.88f, 1.0f, focus)
                val cardAlpha = lerpFloat(0.58f, 1.0f, focus)
                val dimOverlayAlpha = (1f - focus) * 0.40f

                Box(
                    modifier = Modifier
                        .width(cardWidth)
                        .graphicsLayer {
                            scaleX = cardScale
                            scaleY = cardScale
                            alpha = cardAlpha
                        },
                ) {
                    StreamingMovieCard(
                        item = item,
                        rankBadge = "#${rankStart + actualIdx}",
                        highlighted = focus > 0.72f,
                        onClick = { onOpen(item) },
                        onToggleFavorite = { onToggleFavorite(item) },
                        onToggleWatchlist = { onToggleWatchlist(item) },
                        modifier = Modifier.fillMaxWidth(),
                    )
                    if (dimOverlayAlpha > 0.02f) {
                        Box(
                            modifier = Modifier
                                .matchParentSize()
                                .clip(RoundedCornerShape(16.dp))
                                .background(OledInk.copy(alpha = dimOverlayAlpha)),
                        )
                    }
                }
            }
        }

        if (count > 1) {
            val activeReal = ((pagerState.currentPage % count) + count) % count
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.Center,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconButton(
                    onClick = {
                        scope.launch {
                            val prev = (pagerState.currentPage - 1).coerceAtLeast(0)
                            pagerState.animateScrollToPage(
                                page = prev,
                                animationSpec = tween(durationMillis = 480, easing = FastOutSlowInEasing),
                            )
                        }
                    },
                    modifier = Modifier.size(36.dp),
                ) {
                    Icon(
                        imageVector = Icons.Rounded.ChevronLeft,
                        contentDescription = "Phim trước",
                        tint = TextMuted,
                    )
                }

                Spacer(Modifier.width(6.dp))
                Row(
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    repeat(count) { idx ->
                        val active = idx == activeReal
                        val dotWidth by animateDpAsState(
                            targetValue = if (active) 20.dp else 6.dp,
                            label = "carousel_dot_w",
                        )
                        val dotColor by animateColorAsState(
                            targetValue = if (active) CinemaGold else BorderSubtle,
                            label = "carousel_dot_c",
                        )
                        Box(
                            modifier = Modifier
                                .height(6.dp)
                                .width(dotWidth)
                                .clip(CircleShape)
                                .background(dotColor)
                                .clickable {
                                    val delta = idx - activeReal
                                    scope.launch {
                                        pagerState.animateScrollToPage(
                                            page = pagerState.currentPage + delta,
                                            animationSpec = tween(durationMillis = 480, easing = FastOutSlowInEasing),
                                        )
                                    }
                                },
                        )
                    }
                }
                Spacer(Modifier.width(6.dp))

                IconButton(
                    onClick = {
                        scope.launch {
                            val next = if (pagerState.currentPage + 1 < totalPages) {
                                pagerState.currentPage + 1
                            } else {
                                startPage
                            }
                            pagerState.animateScrollToPage(
                                page = next,
                                animationSpec = tween(durationMillis = 480, easing = FastOutSlowInEasing),
                            )
                        }
                    },
                    modifier = Modifier.size(36.dp),
                ) {
                    Icon(
                        imageVector = Icons.Rounded.ChevronRight,
                        contentDescription = "Phim tiếp theo",
                        tint = TextMuted,
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun StreamingMovieCard(
    item: MovieUi,
    onClick: () -> Unit,
    onToggleFavorite: () -> Unit,
    onToggleWatchlist: () -> Unit,
    modifier: Modifier = Modifier,
    rankBadge: String? = null,
    highlighted: Boolean = false,
) {
    val haptic = LocalHapticFeedback.current
    val interactionSource = remember { MutableInteractionSource() }
    val pressed by interactionSource.collectIsPressedAsState()
    val scale by animateFloatAsState(
        targetValue = if (pressed) 0.96f else 1f,
        animationSpec = spring(stiffness = Spring.StiffnessMediumLow),
        label = "card_press_scale",
    )
    val favBg by animateColorAsState(
        targetValue = if (item.favorite) CinemaCrimson.copy(alpha = 0.9f) else OledInk.copy(alpha = 0.72f),
        label = "fav_chip_bg",
    )
    val borderColor by animateColorAsState(
        targetValue = if (highlighted) CinemaGold.copy(alpha = 0.85f) else BorderSubtle,
        label = "card_border",
    )
    val genres = remember(item.movie.genres) { parseGenres(item.movie.genres).take(2) }

    Surface(
        modifier = modifier
            .graphicsLayer {
                scaleX = scale
                scaleY = scale
            }
            .clip(RoundedCornerShape(16.dp))
            .clickable(
                interactionSource = interactionSource,
                indication = null,
                onClick = onClick,
            ),
        shape = RoundedCornerShape(16.dp),
        color = SurfaceElevated,
        border = BorderStroke(if (highlighted) 1.5.dp else 1.dp, borderColor),
    ) {
        Column(modifier = Modifier.fillMaxWidth()) {
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .aspectRatio(0.68f),
            ) {
                MoviePoster(
                    posterUrl = item.movie.posterUrl,
                    contentDescription = displayTitle(item),
                    modifier = Modifier.fillMaxSize(),
                )

                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .background(
                            Brush.verticalGradient(
                                0.0f to OledInk.copy(alpha = 0.52f),
                                0.35f to Color.Transparent,
                                0.68f to Color.Transparent,
                                1.0f to OledInk.copy(alpha = 0.92f),
                            ),
                        ),
                )

                if (rankBadge != null) {
                    Surface(
                        shape = RoundedCornerShape(8.dp),
                        color = CinemaCrimson.copy(alpha = 0.9f),
                        modifier = Modifier
                            .align(Alignment.TopStart)
                            .padding(8.dp),
                    ) {
                        Text(
                            text = rankBadge,
                            style = MaterialTheme.typography.labelSmall,
                            color = Color.White,
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier.padding(horizontal = 7.dp, vertical = 3.dp),
                        )
                    }
                } else if (item.rating != null) {
                    Surface(
                        shape = RoundedCornerShape(8.dp),
                        color = CinemaGold,
                        modifier = Modifier
                            .align(Alignment.TopStart)
                            .padding(8.dp),
                    ) {
                        Text(
                            text = "Bạn: ${item.rating.toInt()}★",
                            style = MaterialTheme.typography.labelSmall,
                            color = Color(0xFF14110B),
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier.padding(horizontal = 7.dp, vertical = 3.dp),
                        )
                    }
                }

                if (item.movie.voteAverage > 0.0) {
                    Surface(
                        shape = RoundedCornerShape(8.dp),
                        color = OledInk.copy(alpha = 0.82f),
                        border = BorderStroke(1.dp, CinemaGold.copy(alpha = 0.45f)),
                        modifier = Modifier
                            .align(Alignment.TopEnd)
                            .padding(8.dp),
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 6.dp, vertical = 3.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(3.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Rounded.Star,
                                contentDescription = null,
                                tint = CinemaGold,
                                modifier = Modifier.size(12.dp),
                            )
                            Text(
                                text = formatRating(item.movie.voteAverage),
                                style = MaterialTheme.typography.labelSmall,
                                color = CinemaGold,
                                fontWeight = FontWeight.Bold,
                            )
                        }
                    }
                }

                Surface(
                    shape = RoundedCornerShape(8.dp),
                    color = OledInk.copy(alpha = 0.82f),
                    border = BorderStroke(1.dp, BorderSubtle),
                    modifier = Modifier
                        .align(Alignment.BottomStart)
                        .padding(8.dp),
                ) {
                    Text(
                        text = "BPR ${formatScore(item.score)}",
                        style = MaterialTheme.typography.labelSmall,
                        color = CinemaGold,
                        fontWeight = FontWeight.SemiBold,
                        modifier = Modifier.padding(horizontal = 7.dp, vertical = 3.dp),
                    )
                }

                Box(
                    modifier = Modifier
                        .align(Alignment.BottomEnd)
                        .size(48.dp)
                        .clickable {
                            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                            onToggleFavorite()
                        },
                    contentAlignment = Alignment.Center,
                ) {
                    Box(
                        modifier = Modifier
                            .size(34.dp)
                            .clip(CircleShape)
                            .background(favBg)
                            .border(
                                1.dp,
                                if (item.favorite) CinemaCrimson else BorderSubtle,
                                CircleShape,
                            ),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(
                            imageVector = if (item.favorite) Icons.Rounded.Favorite else Icons.Rounded.FavoriteBorder,
                            contentDescription = "Yêu thích",
                            tint = Color.White,
                            modifier = Modifier.size(17.dp),
                        )
                    }
                }
            }

            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 10.dp, vertical = 10.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Text(
                    text = displayTitle(item),
                    style = MaterialTheme.typography.titleMedium,
                    minLines = 2,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )

                val movieYear = item.movie.year
                Text(
                    text = if (movieYear != null && movieYear > 0) "$movieYear" else "EdgeRec",
                    style = MaterialTheme.typography.labelSmall,
                    color = TextMuted,
                )

                if (genres.isNotEmpty()) {
                    FlowRow(
                        horizontalArrangement = Arrangement.spacedBy(5.dp),
                        verticalArrangement = Arrangement.spacedBy(5.dp),
                    ) {
                        genres.forEach { g ->
                            GenreChip(label = translateGenre(g))
                        }
                    }
                }

                Surface(
                    modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(min = 40.dp)
                        .clip(RoundedCornerShape(10.dp))
                        .clickable {
                            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                            onToggleWatchlist()
                        },
                    shape = RoundedCornerShape(10.dp),
                    color = if (item.watchlist) CinemaEmerald.copy(alpha = 0.14f) else SurfaceDark,
                    border = BorderStroke(
                        1.dp,
                        if (item.watchlist) CinemaEmerald.copy(alpha = 0.55f) else BorderSubtle,
                    ),
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.Center,
                    ) {
                        Icon(
                            imageVector = if (item.watchlist) Icons.Rounded.BookmarkAdded else Icons.Rounded.BookmarkAdd,
                            contentDescription = null,
                            tint = if (item.watchlist) CinemaEmerald else TextMuted,
                            modifier = Modifier.size(16.dp),
                        )
                        Spacer(Modifier.width(5.dp))
                        Text(
                            text = if (item.watchlist) "Đã lưu" else "Watchlist",
                            style = MaterialTheme.typography.labelSmall,
                            color = if (item.watchlist) CinemaEmerald else TextPrimary,
                            maxLines = 1,
                        )
                    }
                }
            }
        }
    }
}
