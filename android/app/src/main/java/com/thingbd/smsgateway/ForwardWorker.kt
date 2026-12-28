package com.thingbd.smsgateway

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.thingbd.smsgateway.Prefs.isPaired
import com.thingbd.smsgateway.db.QueueDb
import java.util.concurrent.TimeUnit

/**
 * Flushes the offline queue to the server. WorkManager retries with backoff
 * while there is no network, so nothing is lost if the phone is offline.
 */
class ForwardWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {

    override suspend fun doWork(): Result {
        val ctx = applicationContext
        if (!ctx.isPaired()) return Result.success()

        val dao = QueueDb.get(ctx).dao()
        val pending = dao.pending()
        if (pending.isEmpty()) {
            dao.purgeSent()
            return Result.success()
        }

        val api = ApiClient(ctx)
        val acceptedIds = api.forward(pending)
        return if (acceptedIds != null) {
            dao.markSent(acceptedIds)
            dao.purgeSent()
            // More may have arrived while sending.
            if (dao.pendingCount() > 0) Result.retry() else Result.success()
        } else {
            dao.bumpAttempts(pending.map { it.id })
            Result.retry()
        }
    }

    companion object {
        const val NAME = "forward_sms"

        fun enqueue(ctx: Context) {
            val req = OneTimeWorkRequestBuilder<ForwardWorker>()
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 15, TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(ctx).enqueueUniqueWork(NAME, ExistingWorkPolicy.APPEND_OR_REPLACE, req)
        }
    }
}
