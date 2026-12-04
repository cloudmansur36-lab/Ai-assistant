pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}

rootProject.name = "RobinXAI"

include(
    ":app",
    ":core",
    ":domain",
    ":data",
    ":feature-onboarding",
    ":feature-dashboard",
    ":feature-calls",
    ":feature-ai",
    ":feature-settings",
)
