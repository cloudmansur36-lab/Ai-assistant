# RobinX AI — Android app

Kotlin + Jetpack Compose, 9 Gradle modules:

```
app                  entry point, navigation, CallScreeningService, FCM, WorkManager
core                 theme, shared UI components, device capability checks
domain               models, CallRulesEngine (pure Kotlin, unit-tested)
data                 Room, Retrofit API, repositories, DataStore, sync worker
feature-onboarding   splash, onboarding, auth, permissions, profile
feature-dashboard    home, analytics, notifications, subscription
feature-calls        history, detail, transcript, summary, live session, contacts
feature-ai           AI settings, voice, languages, knowledge base, business assistant
feature-settings     screening/forwarding, rules, privacy, account, support
```

## Build

Requires JDK 17 and Android SDK 35 (`ANDROID_HOME` set, `local.properties` optional).

```bash
cd android
gradle wrapper --gradle-version 8.7   # once: the wrapper jar is a generated binary
./gradlew :domain:test                 # rules engine unit tests
./gradlew :app:testDebugUnitTest       # app-level unit tests
./gradlew :app:assembleDebug           # debug APK
./gradlew :app:bundleRelease           # signed AAB (needs the four ROBINX_KEY* env vars)
```

**Compile status:** `:app:assembleDebug` and `:app:testDebugUnitTest` (8 tests) were run
successfully with JDK 17, Android SDK 35 and Gradle 8.9. The debug APK is at
`app/build/outputs/apk/debug/app-debug.apk`. Release signing still needs your keystore.

## Backend endpoint

`BuildConfig.ROBINX_API_BASE_URL` comes from `ROBINX_API_BASE_URL` in `gradle.properties` or the
environment; default `http://10.0.2.2:8000/` for the emulator. Cleartext is disabled in release,
so use an `https://` host.

## Permissions the app asks for, and why

| Permission / role | Why | When |
| --- | --- | --- |
| `ROLE_CALL_SCREENING` | allow / reject / forward-to-cloud per rules | onboarding, with explanation + system settings link |
| `READ_CALL_LOG` | match calls to history entries | optional, after screening role |
| `READ_CONTACTS` | VIP bypass, contact names | optional, skippable |
| `POST_NOTIFICATIONS` | unknown-caller and summary notifications | Android 13+, on first use |

No Accessibility service, no SMS interception, no overlay, no USSD dialling. The app cannot and
does not answer calls on the device — see `docs/TELEPHONY.md`.

## Offline behaviour

Room caches rules, contacts, calls and transcripts. `SyncWorker` refreshes on network and on a
periodic schedule; screening falls back to `CallRulesEngine` locally when the server is
unreachable, and the UI shows an offline banner instead of stale success states.
