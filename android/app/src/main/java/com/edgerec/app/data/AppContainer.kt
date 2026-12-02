package com.edgerec.app.data

import android.content.Context
import androidx.room.Room
import com.edgerec.app.data.local.AppDatabase

class AppContainer(context: Context) {
    val appContext: Context = context.applicationContext

    val db: AppDatabase = Room.databaseBuilder(
        appContext,
        AppDatabase::class.java,
        "edgerec.db",
    )
        .addMigrations(AppDatabase.MIGRATION_1_2)
        .fallbackToDestructiveMigration()
        .build()

    val loaded: LoadedModel = CatalogLoader.load(appContext)
}
