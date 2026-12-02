package com.edgerec.app

import android.app.Application
import com.edgerec.app.data.AppContainer

class EdgeRecApp : Application() {
    lateinit var container: AppContainer
        private set

    override fun onCreate() {
        super.onCreate()
        container = AppContainer(this)
    }
}
