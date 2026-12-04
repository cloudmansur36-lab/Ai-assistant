package ai.robinx.data.di

import ai.robinx.data.BuildConfig
import ai.robinx.data.local.RobinXDatabase
import ai.robinx.data.remote.RobinXApi
import ai.robinx.data.repository.AuthRepository
import ai.robinx.data.repository.CallsRepository
import ai.robinx.data.repository.ContentRepository
import ai.robinx.data.repository.DeviceRepository
import ai.robinx.data.repository.PlanCatalog
import ai.robinx.data.repository.RulesRepository
import ai.robinx.data.repository.SessionStore
import ai.robinx.data.repository.SyncCoordinator
import ai.robinx.data.repository.TokenProvider
import ai.robinx.data.sync.WorkManagerSync
import ai.robinx.domain.screening.CallRulesEngine
import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.preferencesDataStoreFile
import com.jakewharton.retrofit2.converter.kotlinx.serialization.asConverterFactory
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.logging.HttpLoggingInterceptor
import retrofit2.Retrofit
import java.util.concurrent.TimeUnit
import javax.inject.Singleton

@Module
@InstallIn(SingletonComponent::class)
object DataModule {

    @Provides
    @Singleton
    fun provideJson(): Json = Json {
        ignoreUnknownKeys = true
        explicitNulls = false
        encodeDefaults = true
    }

    @Provides
    @Singleton
    fun provideDataStore(@ApplicationContext context: Context): DataStore<Preferences> =
        PreferenceDataStoreFactory.create(
            produceFile = { context.preferencesDataStoreFile("robinx_session") },
        )

    @Provides
    @Singleton
    fun provideTokenProvider(): TokenProvider = TokenProvider()

    @Provides
    @Singleton
    fun provideSessionStore(store: DataStore<Preferences>, tokens: TokenProvider) =
        SessionStore(store, tokens)

    @Provides
    @Singleton
    fun provideOkHttp(tokens: TokenProvider): OkHttpClient {
        val logging = HttpLoggingInterceptor().apply {
            // Never log bodies: they contain call content and tokens.
            level = if (BuildConfig.DEBUG) HttpLoggingInterceptor.Level.BASIC
            else HttpLoggingInterceptor.Level.NONE
        }
        return OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .addInterceptor { chain ->
                val token = tokens.accessToken
                val request = chain.request().newBuilder()
                    .apply { if (!token.isNullOrBlank()) header("Authorization", "Bearer $token") }
                    .header("X-Client", "robinx-android")
                    .build()
                chain.proceed(request)
            }
            .addInterceptor(logging)
            .build()
    }

    @Provides
    @Singleton
    fun provideRetrofit(client: OkHttpClient, json: Json): Retrofit =
        Retrofit.Builder()
            .baseUrl(BuildConfig.API_BASE_URL)
            .client(client)
            .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
            .build()

    @Provides
    @Singleton
    fun provideApi(retrofit: Retrofit): RobinXApi = retrofit.create(RobinXApi::class.java)

    @Provides
    @Singleton
    fun provideDatabase(@ApplicationContext context: Context): RobinXDatabase =
        androidx.room.Room.databaseBuilder(context, RobinXDatabase::class.java, RobinXDatabase.NAME)
            .fallbackToDestructiveMigration()
            .build()

    @Provides fun rulesDao(db: RobinXDatabase) = db.rulesDao()
    @Provides fun contactsDao(db: RobinXDatabase) = db.contactsDao()
    @Provides fun callsDao(db: RobinXDatabase) = db.callsDao()
    @Provides fun transcriptDao(db: RobinXDatabase) = db.transcriptDao()
    @Provides fun notificationsDao(db: RobinXDatabase) = db.notificationsDao()

    @Provides
    @Singleton
    fun provideRulesRepository(api: RobinXApi, db: RobinXDatabase) =
        RulesRepository(api, db.rulesDao(), db.contactsDao())

    @Provides
    @Singleton
    fun provideCallsRepository(api: RobinXApi, db: RobinXDatabase) =
        CallsRepository(api, db.callsDao(), db.transcriptDao())

    @Provides
    @Singleton
    fun provideContentRepository(api: RobinXApi, db: RobinXDatabase) =
        ContentRepository(api, db.notificationsDao())

    @Provides
    @Singleton
    fun provideDeviceRepository(api: RobinXApi) = DeviceRepository(api)

    @Provides
    @Singleton
    fun providePlanCatalog(content: ContentRepository) = PlanCatalog(content)

    @Provides
    @Singleton
    fun provideSyncCoordinator(@ApplicationContext context: Context): SyncCoordinator =
        WorkManagerSync(context)

    @Provides
    @Singleton
    fun provideAuthRepository(
        api: RobinXApi,
        session: SessionStore,
        sync: SyncCoordinator,
    ) = AuthRepository(api, session, sync)

    @Provides
    @Singleton
    fun provideRulesEngine(): CallRulesEngine = CallRulesEngine()
}
