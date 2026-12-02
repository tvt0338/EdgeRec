package com.edgerec.app.data.local

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import kotlinx.coroutines.flow.Flow

@Dao
interface MovieDao {
    @Query("SELECT * FROM movies ORDER BY title")
    fun observeAll(): Flow<List<MovieEntity>>

    @Query("SELECT * FROM movies ORDER BY title")
    suspend fun getAll(): List<MovieEntity>

    @Query("SELECT * FROM movies WHERE movieId = :id")
    suspend fun get(id: Int): MovieEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertAll(movies: List<MovieEntity>)

    @Query("SELECT COUNT(*) FROM movies")
    suspend fun count(): Int
}

@Dao
interface InteractionDao {
    @Insert
    suspend fun insert(event: InteractionEntity): Long

    @Query("SELECT * FROM events ORDER BY createdAt DESC")
    fun observeAll(): Flow<List<InteractionEntity>>

    @Query("SELECT * FROM events")
    suspend fun getAll(): List<InteractionEntity>

    @Query("SELECT * FROM events WHERE type = :type ORDER BY createdAt DESC")
    fun observeType(type: String): Flow<List<InteractionEntity>>

    @Query("SELECT * FROM events WHERE movieId = :movieId ORDER BY createdAt DESC LIMIT 1")
    suspend fun latestForMovie(movieId: Int): InteractionEntity?

    @Query("DELETE FROM events WHERE movieId = :movieId AND type = :type")
    suspend fun delete(movieId: Int, type: String)

    @Query("SELECT movieId FROM events WHERE type = 'favorite' OR (type = 'rating' AND rating >= 4)")
    suspend fun positiveMovieIds(): List<Int>
}

@Dao
interface ModelStateDao {
    @Query("SELECT * FROM model_state WHERE id = 1")
    fun observe(): Flow<ModelStateEntity?>

    @Query("SELECT * FROM model_state WHERE id = 1")
    suspend fun get(): ModelStateEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(state: ModelStateEntity)
}
