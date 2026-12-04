package ai.robinx.data.local

import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.RoomDatabase
import kotlinx.coroutines.flow.Flow

/**
 * Local store: cached rules, contacts, calls, transcripts and notification
 * inbox. Everything the app shows must work offline, and the screening service
 * reads rules/contacts straight from here so it never waits on the network.
 */
@Entity(tableName = "rules")
data class RuleEntity(
    @PrimaryKey val id: String,
    val name: String,
    val mode: String,
    val enabled: Boolean,
    val priority: Int,
    val appliesTo: String,
    val phoneNumber: String?,
    val vipBypass: Boolean,
    val blocklistBypass: Boolean,
    val scheduleDays: String,
    val scheduleStart: String?,
    val scheduleEnd: String?,
    val languages: String,
    val updatedAt: Long,
)

@Entity(tableName = "contacts")
data class ContactEntity(
    @PrimaryKey val id: String,
    val name: String,
    val phone: String,
    val company: String?,
    val isVip: Boolean,
    val isBlocked: Boolean,
    val updatedAt: Long,
)

@Entity(tableName = "calls")
data class CallEntity(
    @PrimaryKey val id: String,
    val direction: String,
    val fromNumber: String,
    val toNumber: String,
    val callerName: String?,
    val status: String,
    val screeningDecision: String?,
    val provider: String,
    val startedAt: String?,
    val endedAt: String?,
    val durationSeconds: Int,
    val aiSeconds: Int,
    val language: String?,
    val intent: String?,
    val summary: String?,
    val importantPoints: String,
    val urgency: String?,
    val requiresCallback: Boolean,
    val confidence: Double,
    val summarySource: String?,
    val takeoverState: String,
    val spamScore: Double,
    val recordingUrl: String?,
    val cachedAt: Long,
)

@Entity(tableName = "transcript")
data class TranscriptEntity(
    @PrimaryKey(autoGenerate = true) val rowId: Long = 0,
    val callId: String,
    val seq: Int,
    val speaker: String,
    val text: String,
    val language: String?,
    val startMs: Int,
    val endMs: Int,
)

@Entity(tableName = "notifications")
data class NotificationEntity(
    @PrimaryKey val id: String,
    val kind: String,
    val title: String,
    val body: String,
    val callId: String?,
    val read: Boolean,
    val createdAt: String,
)

@Dao
interface RulesDao {
    @Query("SELECT * FROM rules WHERE enabled = 1 ORDER BY priority ASC")
    suspend fun activeRules(): List<RuleEntity>

    @Query("SELECT * FROM rules ORDER BY priority ASC")
    fun observeRules(): Flow<List<RuleEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertAll(rules: List<RuleEntity>)

    @Query("DELETE FROM rules")
    suspend fun clear()
}

@Dao
interface ContactsDao {
    @Query("SELECT * FROM contacts WHERE phone = :phone LIMIT 1")
    suspend fun find(phone: String): ContactEntity?

    @Query("SELECT * FROM contacts WHERE isVip = 1 OR isBlocked = 1")
    suspend fun flagged(): List<ContactEntity>

    @Query("SELECT * FROM contacts ORDER BY name")
    fun observeAll(): Flow<List<ContactEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertAll(contacts: List<ContactEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(contact: ContactEntity)

    @Query("DELETE FROM contacts WHERE id = :id")
    suspend fun delete(id: String)
}

@Dao
interface CallsDao {
    @Query("SELECT * FROM calls ORDER BY COALESCE(startedAt, '') DESC LIMIT 300")
    fun observeCalls(): Flow<List<CallEntity>>

    @Query("SELECT * FROM calls WHERE id = :id")
    suspend fun find(id: String): CallEntity?

    @Query("SELECT * FROM calls WHERE id = :id")
    fun observeCall(id: String): Flow<CallEntity?>

    @Query(
        "SELECT * FROM calls WHERE fromNumber LIKE '%' || :query || '%' " +
            "OR callerName LIKE '%' || :query || '%' OR summary LIKE '%' || :query || '%' " +
            "ORDER BY COALESCE(startedAt, '') DESC"
    )
    fun search(query: String): Flow<List<CallEntity>>

    @Query("SELECT * FROM calls WHERE requiresCallback = 1 ORDER BY COALESCE(startedAt,'') DESC")
    fun callbacks(): Flow<List<CallEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertAll(calls: List<CallEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(call: CallEntity)

    @Query("DELETE FROM calls WHERE id = :id")
    suspend fun delete(id: String)
}

@Dao
interface TranscriptDao {
    @Query("SELECT * FROM transcript WHERE callId = :callId ORDER BY seq ASC")
    fun observe(callId: String): Flow<List<TranscriptEntity>>

    @Query("SELECT * FROM transcript WHERE callId = :callId ORDER BY seq ASC")
    suspend fun all(callId: String): List<TranscriptEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertAll(lines: List<TranscriptEntity>)

    @Query("DELETE FROM transcript WHERE callId = :callId")
    suspend fun clear(callId: String)
}

@Dao
interface NotificationsDao {
    @Query("SELECT * FROM notifications ORDER BY createdAt DESC LIMIT 200")
    fun observeAll(): Flow<List<NotificationEntity>>

    @Query("SELECT COUNT(*) FROM notifications WHERE read = 0")
    fun unreadCount(): Flow<Int>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertAll(items: List<NotificationEntity>)

    @Query("UPDATE notifications SET read = 1")
    suspend fun markAllRead()
}

@Database(
    entities = [
        RuleEntity::class,
        ContactEntity::class,
        CallEntity::class,
        TranscriptEntity::class,
        NotificationEntity::class,
    ],
    version = 1,
    exportSchema = false,
)
abstract class RobinXDatabase : RoomDatabase() {
    abstract fun rulesDao(): RulesDao
    abstract fun contactsDao(): ContactsDao
    abstract fun callsDao(): CallsDao
    abstract fun transcriptDao(): TranscriptDao
    abstract fun notificationsDao(): NotificationsDao

    companion object {
        const val NAME = "robinx.db"
    }
}
