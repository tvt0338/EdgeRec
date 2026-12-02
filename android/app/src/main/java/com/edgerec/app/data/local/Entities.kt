package com.edgerec.app.data.local

import androidx.room.Entity
import androidx.room.PrimaryKey

@Entity(tableName = "movies")
data class MovieEntity(
    @PrimaryKey val movieId: Int,
    val itemIndex: Int,
    val title: String,
    val year: Int?,
    val genres: String,
    val overview: String,
    val posterUrl: String,
    val voteAverage: Double,
    val localTitle: String = "",
    val overviewLang: String = "",
    val tmdbId: Int? = null,
    val trailerKey: String = "",
    val trailerUrl: String = "",
    val userContributed: Boolean = false,
)

@Entity(tableName = "events")
data class InteractionEntity(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val movieId: Int,
    val type: String,
    val rating: Float?,
    val createdAt: Long = System.currentTimeMillis(),
)

@Entity(tableName = "model_state")
data class ModelStateEntity(
    @PrimaryKey val id: Int = 1,
    val userEmbeddingCsv: String,
    val updateCount: Int,
    val lastLoss: Float,
    val lastUpdatedAt: Long,
    val status: String,
)
