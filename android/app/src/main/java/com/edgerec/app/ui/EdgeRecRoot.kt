package com.edgerec.app.ui

import androidx.compose.animation.AnimatedContentTransitionScope
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AddCircleOutline
import androidx.compose.material.icons.rounded.Bookmark
import androidx.compose.material.icons.rounded.Explore
import androidx.compose.material.icons.rounded.Favorite
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.edgerec.app.data.AppContainer
import com.edgerec.app.ui.theme.BorderSubtle
import com.edgerec.app.ui.theme.CinemaCrimson
import com.edgerec.app.ui.theme.CinemaGold
import com.edgerec.app.ui.theme.OledInk
import com.edgerec.app.ui.theme.SurfaceDark
import com.edgerec.app.ui.theme.TextMuted

private data class NavTab(
    val route: String,
    val label: String,
    val icon: ImageVector,
)

private val NAV_TABS = listOf(
    NavTab("home", "Trang chủ", Icons.Rounded.Home),
    NavTab("discover", "Khám phá", Icons.Rounded.Explore),
    NavTab("contribute", "Đóng góp", Icons.Rounded.AddCircleOutline),
    NavTab("favorites", "Yêu thích", Icons.Rounded.Favorite),
    NavTab("watchlist", "Xem sau", Icons.Rounded.Bookmark),
)

@Composable
fun EdgeRecRoot(container: AppContainer) {
    val vm: AppViewModel = viewModel(factory = AppViewModel.factory(container))
    val state by vm.state.collectAsState()
    val nav = rememberNavController()
    val backStack by nav.currentBackStackEntryAsState()
    val route = backStack?.destination?.route ?: "home"
    val showBottomBar = !route.startsWith("movie/")

    fun openMovie(id: Int) {
        nav.navigate("movie/$id")
    }

    fun switchTab(target: String) {
        nav.navigate(target) {
            popUpTo(nav.graph.findStartDestination().id) {
                saveState = true
            }
            launchSingleTop = true
            restoreState = true
        }
    }

    Scaffold(
        containerColor = OledInk,
        bottomBar = {
            if (showBottomBar) {
                Column(modifier = Modifier.background(SurfaceDark.copy(alpha = 0.96f))) {
                    HorizontalDivider(thickness = 1.dp, color = BorderSubtle)
                    NavigationBar(
                        containerColor = Color.Transparent,
                        tonalElevation = 0.dp,
                    ) {
                        NAV_TABS.forEach { tab ->
                            val selected = route == tab.route
                            val badgeCount = when (tab.route) {
                                "favorites" -> state.favorites.size
                                "watchlist" -> state.watchlist.size
                                else -> 0
                            }
                            NavigationBarItem(
                                selected = selected,
                                onClick = { switchTab(tab.route) },
                                colors = NavigationBarItemDefaults.colors(
                                    selectedIconColor = CinemaGold,
                                    selectedTextColor = CinemaGold,
                                    unselectedIconColor = TextMuted,
                                    unselectedTextColor = TextMuted,
                                    indicatorColor = CinemaGold.copy(alpha = 0.14f),
                                ),
                                icon = {
                                    if (badgeCount > 0) {
                                        BadgedBox(
                                            badge = {
                                                Badge(
                                                    containerColor = CinemaCrimson,
                                                    contentColor = Color.White,
                                                ) {
                                                    Text(
                                                        text = if (badgeCount > 99) "99+" else badgeCount.toString(),
                                                        style = MaterialTheme.typography.labelSmall,
                                                    )
                                                }
                                            },
                                        ) {
                                            Icon(
                                                imageVector = tab.icon,
                                                contentDescription = tab.label,
                                            )
                                        }
                                    } else {
                                        Icon(
                                            imageVector = tab.icon,
                                            contentDescription = tab.label,
                                        )
                                    }
                                },
                                label = {
                                    Text(
                                        text = tab.label,
                                        style = MaterialTheme.typography.labelSmall,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                },
                            )
                        }
                    }
                }
            }
        },
    ) { innerPadding ->
        NavHost(
            navController = nav,
            startDestination = "home",
            modifier = Modifier.padding(innerPadding),
            enterTransition = {
                fadeIn(animationSpec = tween(220)) +
                    slideIntoContainer(AnimatedContentTransitionScope.SlideDirection.Start, tween(220)) { it / 16 }
            },
            exitTransition = {
                fadeOut(animationSpec = tween(180))
            },
            popEnterTransition = {
                fadeIn(animationSpec = tween(220))
            },
            popExitTransition = {
                fadeOut(animationSpec = tween(180)) +
                    slideOutOfContainer(AnimatedContentTransitionScope.SlideDirection.End, tween(180)) { it / 16 }
            },
        ) {
            composable("home") {
                HomeScreen(
                    state = state,
                    onOpen = { openMovie(it.movie.movieId) },
                    onExplore = { switchTab("discover") },
                    onFav = { vm.toggleFavorite(it.movie) },
                    onWatch = { vm.toggleWatchlist(it.movie) },
                )
            }
            composable("discover") {
                DiscoverScreen(
                    state = state,
                    onOpen = { openMovie(it.movie.movieId) },
                    onFav = { vm.toggleFavorite(it.movie) },
                    onWatch = { vm.toggleWatchlist(it.movie) },
                )
            }
            composable("favorites") {
                FavoritesScreen(
                    state = state,
                    onOpen = { openMovie(it.movie.movieId) },
                    onExplore = { switchTab("discover") },
                    onFav = { vm.toggleFavorite(it.movie) },
                    onWatch = { vm.toggleWatchlist(it.movie) },
                )
            }
            composable("watchlist") {
                WatchlistScreen(
                    state = state,
                    onOpen = { openMovie(it.movie.movieId) },
                    onExplore = { switchTab("discover") },
                    onFav = { vm.toggleFavorite(it.movie) },
                    onWatch = { vm.toggleWatchlist(it.movie) },
                )
            }
            composable("contribute") {
                ContributeScreen(
                    state = state,
                    onSearch = { vm.searchContribution(it) },
                    onPreview = { vm.previewContribution(it) },
                    onConfirm = { vm.confirmContribution() },
                    onConnectServer = { vm.connectBackendServer(it) },
                )
            }
            composable(
                route = "movie/{id}",
                arguments = listOf(navArgument("id") { type = NavType.IntType }),
            ) { entry ->
                val id = entry.arguments?.getInt("id") ?: -1
                // Derive directly from collected Compose `state` so detail UI updates instantaneously on tap.
                val currentMovie = state.movies.find { it.movie.movieId == id }
                    ?: state.recommended.find { it.movie.movieId == id }
                val byItemIndex = remember(state.movies) {
                    state.movies.associateBy { it.movie.itemIndex }
                }
                val similarIndices = remember(currentMovie?.movie?.movieId) {
                    currentMovie?.let { vm.similarMovieIndices(it.movie.itemIndex) } ?: emptyList()
                }
                val similarMovies = remember(similarIndices, byItemIndex) {
                    similarIndices.mapNotNull { byItemIndex[it] }
                }
                MovieDetailScreen(
                    movie = currentMovie,
                    similar = similarMovies,
                    onBack = { nav.popBackStack() },
                    onOpen = { openMovie(it.movie.movieId) },
                    onFav = { vm.toggleFavorite(it.movie) },
                    onWatch = { vm.toggleWatchlist(it.movie) },
                    onRate = { target, stars -> vm.rate(target.movie, stars) },
                    onResolveTrailer = { target, cb -> vm.resolveTrailerUrl(target.movie, cb) },
                    onReport = { target, type, desc, cb -> vm.reportMovie(target.movie, type, desc, cb) },
                )
            }
        }
    }
}
