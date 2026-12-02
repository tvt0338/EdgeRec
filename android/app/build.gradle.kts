import java.net.Inet4Address
import java.net.NetworkInterface

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.google.devtools.ksp")
}

android {
    namespace = "com.edgerec.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.edgerec.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro",
            )
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
}

val tmdbKeyFile = rootProject.layout.projectDirectory.file("../ml/data/raw/tmdb_api_key.txt").asFile
val tmdbApiKeyValue: String = if (tmdbKeyFile.exists()) {
    tmdbKeyFile.readLines()
        .map { it.trim() }
        .firstOrNull { it.isNotEmpty() && !it.startsWith("#") }
        ?.let { line ->
            if ("=" in line && !line.startsWith("eyJ")) line.substringAfter("=").trim() else line
        }
        ?.trim('"', '\'', ' ')
        ?: ""
} else {
    ""
}
val escapedTmdbKey = tmdbApiKeyValue.replace("\\", "\\\\").replace("\"", "\\\"")

val backendUrlFile = rootProject.layout.projectDirectory.file("../ml/data/raw/backend_url.txt").asFile
val backendUrlValue: String = if (backendUrlFile.exists()) {
    backendUrlFile.readLines()
        .map { it.trim() }
        .firstOrNull { it.isNotEmpty() && !it.startsWith("#") }
        ?.trim('"', '\'', ' ')
        ?.trimEnd('/')
        ?: "http://10.0.2.2:7860"
} else {
    "http://10.0.2.2:7860"
}
val escapedBackendUrl = backendUrlValue.replace("\\", "\\\\").replace("\"", "\\\"")

val detectedLanUrls: String = runCatching {
    val urls = mutableListOf<String>()
    val ifaces = NetworkInterface.getNetworkInterfaces()
    while (ifaces.hasMoreElements()) {
        val ni = ifaces.nextElement()
        if (!ni.isUp || ni.isLoopback || ni.isVirtual) continue
        val nameLower = (ni.displayName ?: ni.name ?: "").lowercase()
        if ("vmware" in nameLower || "virtualbox" in nameLower || "hyper-v" in nameLower || "vethernet" in nameLower || "wsl" in nameLower) {
            continue
        }
        val addrs = ni.inetAddresses
        while (addrs.hasMoreElements()) {
            val addr = addrs.nextElement()
            if (addr is Inet4Address && !addr.isLoopbackAddress) {
                val ip = addr.hostAddress
                if (ip != null) {
                    val u = "http://$ip:7860"
                    if (u !in urls) urls.add(u)
                }
            }
        }
    }
    urls.joinToString(",")
}.getOrDefault("")
val escapedLanUrls = detectedLanUrls.replace("\\", "\\\\").replace("\"", "\\\"")

android {
    defaultConfig {
        buildConfigField("String", "TMDB_API_KEY", "\"$escapedTmdbKey\"")
        buildConfigField("String", "BACKEND_URL", "\"$escapedBackendUrl\"")
        buildConfigField("String", "LAN_BACKEND_URLS", "\"$escapedLanUrls\"")
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.10.01")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    debugImplementation("androidx.compose.ui:ui-tooling")

    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.navigation:navigation-compose:2.8.3")

    val room = "2.6.1"
    implementation("androidx.room:room-runtime:$room")
    implementation("androidx.room:room-ktx:$room")
    ksp("androidx.room:room-compiler:$room")

    implementation("io.coil-kt:coil-compose:2.7.0")
}

val edgeRecIconFile = rootProject.layout.projectDirectory.file("../icon_app/icon_app.png")
val appResIconFile = layout.projectDirectory.file("src/main/res/drawable-nodpi/ic_launcher_art.png").asFile
if (edgeRecIconFile.asFile.exists() &&
    (!appResIconFile.exists() || appResIconFile.length() != edgeRecIconFile.asFile.length())
) {
    appResIconFile.parentFile.mkdirs()
    edgeRecIconFile.asFile.copyTo(appResIconFile, overwrite = true)
}

val syncEdgeRecAppIcon by tasks.registering(Copy::class) {
    onlyIf { edgeRecIconFile.asFile.exists() }
    from(edgeRecIconFile)
    into(layout.projectDirectory.dir("src/main/res/drawable-nodpi"))
    rename { "ic_launcher_art.png" }
}

tasks.named("preBuild").configure {
    dependsOn(syncEdgeRecAppIcon)
}

tasks.matching {
    (it.name.startsWith("merge") && it.name.endsWith("Resources")) ||
        (it.name.startsWith("package") && it.name.endsWith("Resources")) ||
        (it.name.startsWith("parse") && it.name.endsWith("LocalResources")) ||
        (it.name.startsWith("map") && it.name.endsWith("SourceSetPaths"))
}.configureEach {
    dependsOn(syncEdgeRecAppIcon)
}
