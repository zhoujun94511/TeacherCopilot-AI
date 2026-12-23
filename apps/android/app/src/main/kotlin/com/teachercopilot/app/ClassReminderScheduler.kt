package com.teachercopilot.app

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import java.time.DayOfWeek
import java.time.Duration
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.temporal.TemporalAdjusters
import java.util.concurrent.TimeUnit

class ClassReminderWorker(
    appContext: Context,
    params: WorkerParameters,
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        AppI18n.ensureInitialized(applicationContext)
        val classId = inputData.getString("class_id").orEmpty()
        val subject = inputData.getString("subject").orEmpty()
        val room = inputData.getString("room").orEmpty()
        val period = inputData.getInt("period", 1)
        val weekDay = inputData.getInt("week_day", 1)
        val nm = applicationContext.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager
            ?: return Result.success()

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val ch = NotificationChannel(
                CHANNEL_ID,
                AppI18n.s(R.string.reminder_channel_name),
                NotificationManager.IMPORTANCE_HIGH,
            )
            nm.createNotificationChannel(ch)
        }
        val notifId = ClassReminderScheduler.notificationIdFor(classId, weekDay, period)
        val title = AppI18n.s(R.string.reminder_notif_title, subject)
        val body = AppI18n.s(R.string.reminder_notif_body, period, room.ifBlank { "-" })
        val launchIntent = Intent(applicationContext, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val contentIntent = PendingIntent.getActivity(
            applicationContext,
            notifId,
            launchIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val canNotify = Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
            ContextCompat.checkSelfPermission(applicationContext, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
        if (canNotify) {
            val notif = NotificationCompat.Builder(applicationContext, CHANNEL_ID)
                .setSmallIcon(android.R.drawable.ic_lock_idle_alarm)
                .setContentTitle(title)
                .setContentText(body)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setContentIntent(contentIntent)
                .setAutoCancel(true)
                .build()
            runCatching { nm.notify(notifId, notif) }
        }

        if (ClassReminderScheduler.isEnabled(applicationContext, classId)) {
            // Recompute exact wall-clock delay from (week_day, period) using now + 15 min
            // so Doze deferrals never cause cumulative weekly drift.
            val nextDelayMin = ClassReminderScheduler.computeNextWeeklyDelayMinutes(
                weekDay = weekDay,
                period = period,
                referenceNow = LocalDateTime.now().plusMinutes(15),
            ) ?: (7L * 24L * 60L)
            val nextReq = OneTimeWorkRequestBuilder<ClassReminderWorker>()
                .setInitialDelay(nextDelayMin, TimeUnit.MINUTES)
                .setInputData(
                    workDataOf(
                        "class_id" to classId,
                        "subject" to subject,
                        "room" to room,
                        "period" to period,
                        "week_day" to weekDay,
                    ),
                )
                .addTag(ClassReminderScheduler.WORK_TAG)
                .addTag(ClassReminderScheduler.classTag(classId))
                .build()
            // APPEND_OR_REPLACE queues the next-week run after this worker completes without self-cancelling.
            WorkManager.getInstance(applicationContext).enqueueUniqueWork(
                ClassReminderScheduler.uniqueWorkName(classId, weekDay, period),
                ExistingWorkPolicy.APPEND_OR_REPLACE,
                nextReq,
            )
        }
        return Result.success()
    }

    companion object {
        const val CHANNEL_ID = "tc_class_reminders"
    }
}

internal object ClassReminderScheduler {
    private const val PREFS_NAME = "tc_reminder_prefs"
    private const val KEY_ENABLED_PREFIX = "class_reminders_enabled_"
    private const val KEY_ENABLED_CLASSES = "class_reminders_enabled_ids"
    private const val LEGACY_KEY_ENABLED = "class_reminders_enabled"
    const val WORK_TAG = "tc_class_reminder"

    private val periodStartTimes = mapOf(
        1 to LocalTime.of(8, 0),
        2 to LocalTime.of(8, 55),
        3 to LocalTime.of(10, 0),
        4 to LocalTime.of(10, 55),
        5 to LocalTime.of(14, 0),
        6 to LocalTime.of(14, 55),
        7 to LocalTime.of(16, 0),
        8 to LocalTime.of(16, 55),
        9 to LocalTime.of(18, 30),
        10 to LocalTime.of(19, 25),
        11 to LocalTime.of(20, 20),
        12 to LocalTime.of(21, 15),
    )

    internal fun classTag(classId: String): String =
        "${WORK_TAG}_class_${classId.ifBlank { "default" }}"

    internal fun uniqueWorkName(classId: String, weekDay: Int, period: Int): String =
        "${WORK_TAG}_${classId.ifBlank { "default" }}_${weekDay}_${period}"

    internal fun notificationIdFor(classId: String, weekDay: Int, period: Int): Int {
        val classBucket = (classId.hashCode() and 0x0FFF)
        return 2000 + classBucket * 200 + weekDay * 20 + period
    }

    internal fun reminderTimeForPeriod(period: Int): LocalTime? =
        periodStartTimes[period]?.minusMinutes(10)

    internal fun computeNextWeeklyDelayMinutes(
        weekDay: Int,
        period: Int,
        referenceNow: LocalDateTime = LocalDateTime.now(),
    ): Long? {
        val remindTime = reminderTimeForPeriod(period) ?: return null
        val dow = DayOfWeek.of(weekDay.coerceIn(1, 7))
        var target = referenceNow.with(TemporalAdjusters.nextOrSame(dow))
            .withHour(remindTime.hour)
            .withMinute(remindTime.minute)
            .withSecond(0)
            .withNano(0)
        if (!target.isAfter(referenceNow)) {
            target = target.plusWeeks(1)
        }
        return Duration.between(LocalDateTime.now(), target).toMinutes().coerceAtLeast(1)
    }

    fun isEnabled(context: Context, classId: String = ""): Boolean {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        if (classId.isBlank()) {
            return prefs.getBoolean(LEGACY_KEY_ENABLED, false) ||
                !prefs.getStringSet(KEY_ENABLED_CLASSES, emptySet()).isNullOrEmpty()
        }
        return prefs.getBoolean("$KEY_ENABLED_PREFIX$classId", false)
    }

    fun scheduleForWeek(
        context: Context,
        classId: String,
        schedules: List<LiveBackendClient.ClassScheduleItemDto>,
    ): Int {
        val scopedClassId = classId.ifBlank { "default" }
        val wm = WorkManager.getInstance(context)
        // Only cancel existing reminders for THIS class so other classes remain intact.
        wm.cancelAllWorkByTag(classTag(scopedClassId))
        val now = LocalDateTime.now()
        var count = 0
        schedules.forEach { item ->
            val delayMin = computeNextWeeklyDelayMinutes(item.weekDay, item.period, now) ?: return@forEach
            val req = OneTimeWorkRequestBuilder<ClassReminderWorker>()
                .setInitialDelay(delayMin, TimeUnit.MINUTES)
                .setInputData(
                    workDataOf(
                        "class_id" to scopedClassId,
                        "subject" to item.subject,
                        "room" to item.room,
                        "period" to item.period,
                        "week_day" to item.weekDay,
                    ),
                )
                .addTag(WORK_TAG)
                .addTag(classTag(scopedClassId))
                .build()
            wm.enqueueUniqueWork(
                uniqueWorkName(scopedClassId, item.weekDay, item.period),
                ExistingWorkPolicy.REPLACE,
                req,
            )
            count++
        }
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val enabledSet = (prefs.getStringSet(KEY_ENABLED_CLASSES, emptySet()) ?: emptySet()).toMutableSet()
        if (count > 0) enabledSet.add(scopedClassId) else enabledSet.remove(scopedClassId)
        prefs.edit()
            .putBoolean("$KEY_ENABLED_PREFIX$scopedClassId", count > 0)
            .putStringSet(KEY_ENABLED_CLASSES, enabledSet)
            .apply()
        return count
    }

    fun cancelForClass(context: Context, classId: String) {
        val scopedClassId = classId.ifBlank { "default" }
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val enabledSet = (prefs.getStringSet(KEY_ENABLED_CLASSES, emptySet()) ?: emptySet()).toMutableSet()
        enabledSet.remove(scopedClassId)
        prefs.edit()
            .putBoolean("$KEY_ENABLED_PREFIX$scopedClassId", false)
            .putStringSet(KEY_ENABLED_CLASSES, enabledSet)
            .apply()
        WorkManager.getInstance(context).cancelAllWorkByTag(classTag(scopedClassId))
    }

    fun cancelAll(context: Context) {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val enabledSet = prefs.getStringSet(KEY_ENABLED_CLASSES, emptySet()) ?: emptySet()
        prefs.edit().apply {
            putBoolean(LEGACY_KEY_ENABLED, false)
            enabledSet.forEach { putBoolean("$KEY_ENABLED_PREFIX$it", false) }
            remove(KEY_ENABLED_CLASSES)
        }.apply()
        WorkManager.getInstance(context).cancelAllWorkByTag(WORK_TAG)
    }
}
