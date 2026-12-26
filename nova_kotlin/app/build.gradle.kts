import java.io.File
import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

// Reads local configuration from ../nova_ui/livekit.env or ../.env for DEBUG builds only.
// Public RELEASE builds deliberately strip LiveKit API key/secret so credentials never ship in an APK.
fun loadDotEnvMap(): Map<String, String> {
    val result = mutableMapOf<String, String>()
    val candidates = listOf(
        rootProject.file("../nova_ui/livekit.env"),
        rootProject.file("../.env"),
    )
    for (file: File in candidates) {
        if (!file.exists()) continue
        file.readLines(Charsets.UTF_8).forEach { rawLine ->
            val line = rawLine.trim()
            if (line.isEmpty() || line.startsWith("#") || !line.contains("=")) return@forEach
            val idx = line.indexOf('=')
            val key = line.substring(0, idx).trim()
            var value = line.substring(idx + 1).trim()
            if ((value.startsWith("\"") && value.endsWith("\"")) ||
                (value.startsWith("'") && value.endsWith("'"))
            ) {
                value = value.substring(1, value.length - 1)
            }
            if (key.isNotEmpty() && value.isNotEmpty() && !result.containsKey(key)) {
                result[key] = value
            }
        }
    }
    return result
}

fun escapeBuildConfig(raw: String): String =
    raw.replace("\\", "\\\\").replace("\"", "\\\"")

val dotEnv = loadDotEnvMap()
val lkUrl = escapeBuildConfig(dotEnv["LIVEKIT_URL"] ?: "")
val lkKey = escapeBuildConfig(dotEnv["LIVEKIT_API_KEY"] ?: "")
val lkSecret = escapeBuildConfig(dotEnv["LIVEKIT_API_SECRET"] ?: "")
val defaultName = escapeBuildConfig(dotEnv["NOVA_NAME"] ?: "Nova AI")
val defaultCity = escapeBuildConfig(dotEnv["NOVA_HOME_CITY"] ?: "Pune")
val defaultOwner = escapeBuildConfig(dotEnv["NOVA_OWNER"] ?: "Sachin K")
val googleWebClientId = escapeBuildConfig(
    dotEnv["GOOGLE_WEB_CLIENT_ID"]
        ?: "177862673361-hdtl4i2ehcu69img8fei5iqostn7c6ei.apps.googleusercontent.com",
)
val novaBackendUrl = escapeBuildConfig(dotEnv["NOVA_BACKEND_URL"] ?: "")

val keyPropsFile = rootProject.file("key.properties")
val keyProps = Properties().apply {
    if (keyPropsFile.exists()) {
        keyPropsFile.inputStream().use { load(it) }
    }
}

android {
    namespace = "com.nova.assistant"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.nova.assistant"
        minSdk = 30
        targetSdk = 35
        versionCode = 6
        versionName = "2.2.2"

        buildConfigField("String", "DEFAULT_ASSISTANT_NAME", "\"$defaultName\"")
        buildConfigField("String", "DEFAULT_OWNER_NAME", "\"$defaultOwner\"")
        buildConfigField("String", "DEFAULT_HOME_CITY", "\"$defaultCity\"")
        buildConfigField("String", "GOOGLE_WEB_CLIENT_ID", "\"$googleWebClientId\"")
        buildConfigField("String", "NOVA_BACKEND_URL", "\"$novaBackendUrl\"")

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    signingConfigs {
        if (keyProps.isNotEmpty()) {
            create("release") {
                storeFile = rootProject.file(keyProps.getProperty("storeFile"))
                storePassword = keyProps.getProperty("storePassword")
                keyAlias = keyProps.getProperty("keyAlias")
                keyPassword = keyProps.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        debug {
            buildConfigField("String", "LIVEKIT_URL", "\"$lkUrl\"")
            buildConfigField("String", "LIVEKIT_API_KEY", "\"$lkKey\"")
            buildConfigField("String", "LIVEKIT_API_SECRET", "\"$lkSecret\"")
        }
        release {
            // Never embed private LiveKit API credentials in distributable release APKs.
            buildConfigField("String", "LIVEKIT_URL", "\"\"")
            buildConfigField("String", "LIVEKIT_API_KEY", "\"\"")
            buildConfigField("String", "LIVEKIT_API_SECRET", "\"\"")

            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro",
            )
            if (signingConfigs.findByName("release") != null) {
                signingConfig = signingConfigs.getByName("release")
            }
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

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2025.02.00")
    implementation(composeBom)
    androidTestImplementation(composeBom)

    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.activity:activity-compose:1.10.0")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.savedstate:savedstate-ktx:1.2.1")

    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")

    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")

    // LiveKit Android SDK (bidirectional audio + JSON tool Data Channels)
    implementation("io.livekit:livekit-android:2.32.0")

    // Offline on-device "Hey Nova" wake-word recognition (Vosk + JNA)
    implementation("com.alphacephei:vosk-android:0.3.75@aar")
    implementation("net.java.dev.jna:jna:5.18.1@aar")

    // Sign in with Google via Android Credential Manager
    implementation("androidx.credentials:credentials:1.5.0")
    implementation("androidx.credentials:credentials-play-services-auth:1.5.0")
    implementation("com.google.android.libraries.identity.googleid:googleid:1.1.1")

    debugImplementation("androidx.compose.ui:ui-tooling")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}
