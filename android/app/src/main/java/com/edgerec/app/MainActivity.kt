package com.edgerec.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.edgerec.app.ui.EdgeRecRoot
import com.edgerec.app.ui.theme.EdgeRecTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val app = application as EdgeRecApp
        setContent {
            EdgeRecTheme {
                EdgeRecRoot(container = app.container)
            }
        }
    }
}
