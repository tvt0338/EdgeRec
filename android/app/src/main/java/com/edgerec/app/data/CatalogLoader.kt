package com.edgerec.app.data

import android.content.Context
import com.edgerec.app.ai.BprEngine
import com.edgerec.app.data.local.MovieEntity
import org.json.JSONObject

data class LoadedModel(
    val engine: BprEngine,
    val movies: List<MovieEntity>,
    val isDemoCatalog: Boolean,
    val localTitles: Map<Int, String> = emptyMap(),
    val overviewLangs: Map<Int, String> = emptyMap(),
)

object CatalogLoader {
    fun load(context: Context): LoadedModel {
        val movieJson = context.assets.open("movies.json").bufferedReader().use { it.readText() }
        val modelJson = context.assets.open("model/bpr_mf.json").bufferedReader().use { it.readText() }

        val movieRoot = JSONObject(movieJson)
        val movieArr = movieRoot.getJSONArray("movies")
        val localTitles = mutableMapOf<Int, String>()
        val overviewLangs = mutableMapOf<Int, String>()
        val movies = buildList {
            for (i in 0 until movieArr.length()) {
                val o = movieArr.getJSONObject(i)
                val movieId = o.getInt("movieId")
                val localTitle = if (o.isNull("localTitle")) "" else o.optString("localTitle", "")
                val overviewLang = if (o.isNull("overviewLang")) "" else o.optString("overviewLang", "")
                val tmdbId = if (o.isNull("tmdbId")) null else o.optInt("tmdbId").takeIf { it > 0 }
                val trailerKey = if (o.isNull("trailerKey")) "" else o.optString("trailerKey", "")
                val trailerUrl = if (o.isNull("trailerUrl")) "" else o.optString("trailerUrl", "")
                val userContributed = o.optBoolean("userContributed", false)
                if (localTitle.isNotBlank()) localTitles[movieId] = localTitle
                if (overviewLang.isNotBlank()) overviewLangs[movieId] = overviewLang
                val genresArr = o.optJSONArray("genres")
                val genres = buildList {
                    if (genresArr != null) {
                        for (g in 0 until genresArr.length()) add(genresArr.getString(g))
                    }
                }.joinToString("|")
                add(
                    MovieEntity(
                        movieId = movieId,
                        itemIndex = o.getInt("itemIndex"),
                        title = o.getString("title"),
                        year = if (o.isNull("year")) null else o.optInt("year"),
                        genres = genres,
                        overview = if (o.isNull("overview")) "" else o.optString("overview", ""),
                        posterUrl = if (o.isNull("posterUrl")) "" else o.optString("posterUrl", ""),
                        voteAverage = o.optDouble("voteAverage", 0.0),
                        localTitle = localTitle,
                        overviewLang = overviewLang,
                        tmdbId = tmdbId,
                        trailerKey = trailerKey,
                        trailerUrl = trailerUrl,
                        userContributed = userContributed,
                    ),
                )
            }
        }

        val model = JSONObject(modelJson)
        val dim = model.getInt("embeddingDim")
        val nItems = model.getInt("nItems")
        val embArr = model.getJSONArray("itemEmbeddings")
        val biasArr = model.getJSONArray("itemBiases")
        val cold = model.getJSONArray("coldStartUserEmbedding")
        val embeddings = Array(nItems) { idx ->
            val row = embArr.getJSONArray(idx)
            FloatArray(dim) { d -> row.getDouble(d).toFloat() }
        }
        val biases = FloatArray(nItems) { biasArr.getDouble(it).toFloat() }
        val user = FloatArray(dim) { cold.getDouble(it).toFloat() }
        val engine = BprEngine(
            itemEmbeddings = embeddings,
            itemBiases = biases,
            userEmbedding = user,
            lr = model.optDouble("learningRate", 0.05).toFloat(),
            weightDecay = model.optDouble("weightDecay", 1e-4).toFloat(),
        )
        val demo = movies.all { it.title.startsWith("Demo:") } || movies.size < 50
        return LoadedModel(engine, movies, demo, localTitles, overviewLangs)
    }
}
