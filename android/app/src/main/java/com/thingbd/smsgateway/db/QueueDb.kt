package com.thingbd.smsgateway.db

import android.content.Context
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase

@Entity(tableName = "queued_sms")
data class QueuedSms(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val clientMsgId: String,
    val sender: String,
    val body: String,
    val simSlot: Int,
    val receivedAt: Long,   // unix seconds
    val sent: Boolean = false,
    val attempts: Int = 0
)

@Dao
interface QueueDao {
    @Insert
    suspend fun insert(sms: QueuedSms): Long

    @Query("SELECT * FROM queued_sms WHERE sent = 0 ORDER BY receivedAt ASC LIMIT 100")
    suspend fun pending(): List<QueuedSms>

    @Query("UPDATE queued_sms SET sent = 1 WHERE id IN (:ids)")
    suspend fun markSent(ids: List<Long>)

    @Query("UPDATE queued_sms SET attempts = attempts + 1 WHERE id IN (:ids)")
    suspend fun bumpAttempts(ids: List<Long>)

    @Query("SELECT COUNT(*) FROM queued_sms WHERE sent = 0")
    suspend fun pendingCount(): Int

    @Query("DELETE FROM queued_sms WHERE sent = 1")
    suspend fun purgeSent()
}

@Database(entities = [QueuedSms::class], version = 1, exportSchema = false)
abstract class QueueDb : RoomDatabase() {
    abstract fun dao(): QueueDao

    companion object {
        @Volatile private var instance: QueueDb? = null
        fun get(ctx: Context): QueueDb = instance ?: synchronized(this) {
            instance ?: Room.databaseBuilder(ctx.applicationContext, QueueDb::class.java, "sms_queue.db")
                .build().also { instance = it }
        }
    }
}
