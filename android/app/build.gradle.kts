import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.hilt)
    alias(libs.plugins.ksp)
}

// Release keystore is read from ~/.gradle/gradle.properties or CI secrets.
// Never commit a keystore or its password.
val signingProps = Properties().apply {
    val file = rootProject.file("keystore.properties")
    if (file.exists()) file.inputStream().use { load(it) }
    listOf("ROBINX_KEYSTORE_PATH", "ROBINX_KEYSTORE_PASSWORD", "ROBINX_KEY_ALIAS", "ROBINX_KEY_PASSWORD")
        .forEach { key -> System.getenv(key)?.let { setProperty(key, it) } }
}

val keystorePath: String? = signingProps.getProperty("ROBINX_KEYSTORE_PATH") ?: signingProps.getProperty("storeFile")

android {
    namespace = "ai.robinx.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "ai.robinx.app"
        minSdk = 29
        targetSdk = 35
        versionCode = 1
        versionName = "1.0.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"

        // Base URL is injected per build type; never hardcode a production secret.
        buildConfigField("String", "API_BASE_URL", "\"${project.findProperty("robinx.apiBaseUrl") ?: "http://10.0.2.2:8000/"}\"")
        manifestPlaceholders["appLabel"] = "RobinX AI"
    }

    signingConfigs {
        if (keystorePath != null) {
            create("release") {
                storeFile = file(keystorePath)
                storePassword = signingProps.getProperty("ROBINX_KEYSTORE_PASSWORD")
                keyAlias = signingProps.getProperty("ROBINX_KEY_ALIAS")
                keyPassword = signingProps.getProperty("ROBINX_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        debug {
            applicationIdSuffix = ".debug"
            isMinifyEnabled = false
        }
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            if (keystorePath != null) signingConfig = signingConfigs.getByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    packaging {
        resources.excludes += setOf("/META-INF/{AL2.0,LGPL2.1}")
    }
}

dependencies {
    implementation(project(":core"))
    implementation(project(":domain"))
    implementation(project(":data"))
    implementation(project(":feature-onboarding"))
    implementation(project(":feature-dashboard"))
    implementation(project(":feature-calls"))
    implementation(project(":feature-ai"))
    implementation(project(":feature-settings"))

    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.runtime)
    implementation(libs.androidx.navigation.compose)
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.material.icons)
    implementation(libs.hilt.android)
    implementation(libs.hilt.navigation.compose)
    implementation(libs.hilt.work)
    implementation(libs.work.runtime)
    implementation(platform(libs.firebase.bom))
    implementation(libs.firebase.messaging)
    implementation(libs.firebase.auth)

    ksp(libs.hilt.compiler)
    ksp(libs.hilt.work.compiler)

    debugImplementation(libs.androidx.compose.ui.tooling)
    testImplementation(libs.junit)
    androidTestImplementation(libs.androidx.junit)
}
