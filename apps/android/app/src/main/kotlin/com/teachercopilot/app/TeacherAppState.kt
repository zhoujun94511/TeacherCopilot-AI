package com.teachercopilot.app

import android.graphics.Bitmap
import android.net.Uri
import androidx.activity.result.PickVisualMediaRequest
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.teachercopilot.sync.AttendanceStatus
import com.teachercopilot.sync.SyncState
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import java.net.HttpURLConnection
import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.atomic.AtomicReference

internal enum class PhotoTarget { AI_CHAT, GRADING_STUDIO }

@Stable
internal class TeacherAppState(
    val api: LiveBackendClient,
    val db: LocalTeacherDatabase,
    val scope: CoroutineScope,
    val snackbarHostState: SnackbarHostState,
    val initialClasses: List<CachedClass>,
    val initialPendingOps: List<PersistedOutboxOp>,
    initialActiveClassId: String? = initialClasses.firstOrNull()?.id,
) {
    var appLocale: AppLocale by mutableStateOf(AppLocale.ZH)
    var themePref: ThemePreference by mutableStateOf(ThemePreference.SYSTEM)
    var currentSession: AuthSession? by mutableStateOf(null)
    var workspaces by mutableStateOf<List<WorkspaceOption>>(emptyList())
    var unreadNotificationCount by mutableIntStateOf(0)
    var todayShort: String by mutableStateOf("")

    var selectedTab by mutableIntStateOf(0)
    var classes by mutableStateOf(initialClasses)
    var activeClassId by mutableStateOf(initialActiveClassId)
    var students by mutableStateOf<List<CachedStudent>>(emptyList())
    var pendingOps by mutableStateOf(initialPendingOps)
    var rejectedOps by mutableStateOf<List<PersistedOutboxOp>>(emptyList())
    var syncState by mutableStateOf(
        when {
            OutboxBackoffPolicy.hasExhaustedFailed(initialPendingOps) -> SyncState.FAILED
            initialPendingOps.isNotEmpty() -> SyncState.PENDING
            else -> SyncState.SYNCED
        },
    )
    var isSyncing by mutableStateOf(false)
    var isSubmittingRollCall by mutableStateOf(false)
    var rollCallPeriodLabel by mutableStateOf("")
    val rollCallDrafts = mutableMapOf<String, MutableMap<String, AttendanceStatus>>()
    val rollCallRemarks = mutableMapOf<String, MutableMap<String, String>>()
    val rollCallDirtyStudents = mutableMapOf<String, MutableSet<String>>()
    val rollCallHydratedSessions = mutableMapOf<String, AttendanceSessionSummaryDto>()
    val rollCallHydratedRecordVersions = mutableMapOf<String, MutableMap<String, Int>>()
    val rollCallHydratedRecordIds = mutableMapOf<String, MutableMap<String, String>>()
    var rollCallHydrationRevision by mutableIntStateOf(0)
    val rollCallHydrationSeqRef = AtomicLong(0L)

    var dashboardOverview by mutableStateOf<DashboardOverviewDto?>(null)
    var syncConflicts by mutableStateOf<List<SyncConflictDto>>(emptyList())
    var homeworkList by mutableStateOf<List<HomeworkItemDto>>(emptyList())
    var studentProfile by mutableStateOf<StudentProfileDto?>(null)
    var profileLoading by mutableStateOf(false)
    var reviewingTask by mutableStateOf<AiGradingTaskSummary?>(null)
    var reviewQuestions by mutableStateOf<List<GradingQuestionDto>>(emptyList())
    var reviewQuestionsLoading by mutableStateOf(false)
    var leavesList by mutableStateOf<List<LeaveSummary>>(emptyList())
    var examsList by mutableStateOf<List<ExamSummary>>(emptyList())
    var examsLoadedClassId by mutableStateOf<String?>(null)
    var gradingTasks by mutableStateOf<List<AiGradingTaskSummary>>(emptyList())
    var selectedGradingExamId by mutableStateOf<String?>(null)
    var selectedGradingStudentId by mutableStateOf<String?>(null)
    var gradingAnswerKey by mutableStateOf("")
    var gradingUploading by mutableStateOf(false)
    var gradingImageToken by mutableIntStateOf(0)
    var gradingPreUploadedImageToken by mutableIntStateOf(-1)
    var gradingPreUploadedFileId by mutableStateOf<String?>(null)
    var gradingPreUploadedFilename by mutableStateOf<String?>(null)
    var gradingQcChecking by mutableStateOf(false)
    var gradingQcResult by mutableStateOf<GradingQualityCheckDto?>(null)
    var selectedPointStudentId by mutableStateOf<String?>(null)
    var selectedPointDelta by mutableIntStateOf(2)
    var selectedPointReasonIdx by mutableIntStateOf(0)

    var activePhotoTarget by mutableStateOf(PhotoTarget.AI_CHAT)
    var aiSelectedPhotoUri by mutableStateOf<Uri?>(null)
    var aiSelectedPhotoBitmap by mutableStateOf<Bitmap?>(null)
    var aiSelectedImagePayload by mutableStateOf<TcImageCompressor.CompressedImagePayload?>(null)
    var gradingSelectedPhotoUri by mutableStateOf<Uri?>(null)
    var gradingSelectedPhotoBitmap by mutableStateOf<Bitmap?>(null)
    var gradingSelectedImagePayload by mutableStateOf<TcImageCompressor.CompressedImagePayload?>(null)
    var aiInput by mutableStateOf("")
    var aiConversationId by mutableStateOf<String?>(null)
    var selectedAiStudentId by mutableStateOf<String?>(null)
    var aiSending by mutableStateOf(false)
    var aiChatEpoch by mutableIntStateOf(0)
    var activeAiJob: Job? = null
    var aiHistorySwitchJob: Job? = null
    val activeAiConnRef = AtomicReference<HttpURLConnection?>(null)
    val activeAiDraftIdRef = AtomicReference<String?>(null)
    val activeAiPartialRef = AtomicReference("")
    val chatMessages = mutableStateListOf(ChatBubble(isUser = false, text = "", isWelcome = true))

    var isFallbackRecording by mutableStateOf(false)
    var isTranscribing by mutableStateOf(false)
    var recordingSeconds by mutableIntStateOf(0)
    var voiceInputMode by mutableStateOf(false)

    // Action callbacks wired by TeacherCopilotRoot
    lateinit var withAutoRefreshFn: suspend (suspend (AuthSession) -> Any?) -> Any?
    lateinit var updateSessionAfterPasswordChangeFn: suspend (suspend (AuthSession) -> AuthSession) -> AuthSession
    lateinit var runSyncNowFn: suspend (Boolean) -> Unit
    lateinit var refreshFromServerFn: suspend () -> Unit
    lateinit var loadStudentsForClassFn: suspend (String) -> Unit
    lateinit var launchCameraFn: (PhotoTarget) -> Unit
    lateinit var launchVoiceFn: () -> Unit
    lateinit var cancelFallbackAudioFn: () -> Unit
    lateinit var stopAndUploadFallbackAudioFn: () -> Unit
    lateinit var launchPhotoPickerFn: (PhotoTarget, PickVisualMediaRequest) -> Unit
    lateinit var onThemeChangeFn: (ThemePreference) -> Unit
    lateinit var onLocaleChangeFn: (AppLocale) -> Unit
    lateinit var clearSessionFn: (Boolean) -> Unit
    lateinit var switchWorkspaceFn: (WorkspaceOption) -> Unit
    lateinit var persistSessionFn: suspend (AuthSession) -> Unit
    lateinit var navigateToFn: (String) -> Unit
    lateinit var navigateBackFn: () -> Unit
    lateinit var navigateBackIfCurrentFn: (String) -> Unit

    val activeClassName: String
        get() = classes.firstOrNull { it.id == activeClassId }?.name ?: AppI18n.s(R.string.main_my_classes)

    val syncShortLabel: String
        get() = when (syncState) {
            SyncState.SYNCED -> AppI18n.s(R.string.sync_synced)
            SyncState.PENDING -> AppI18n.s(R.string.sync_pending)
            SyncState.SYNCING -> AppI18n.s(R.string.sync_syncing)
            SyncState.CONFLICT -> AppI18n.s(R.string.sync_conflict)
            SyncState.FAILED -> AppI18n.s(R.string.sync_failed)
            SyncState.OFFLINE -> AppI18n.s(R.string.sync_offline)
        }


    @Suppress("UNCHECKED_CAST")
    suspend fun <T> withAutoRefresh(block: suspend (AuthSession) -> T): T {
        return withAutoRefreshFn { s -> block(s) } as T
    }

    suspend fun updateSessionAfterPasswordChange(block: suspend (AuthSession) -> AuthSession): AuthSession =
        updateSessionAfterPasswordChangeFn(block)

    fun clearClassScopedState() {
        dashboardOverview = null
        examsList = emptyList()
        examsLoadedClassId = null
        selectedGradingExamId = null
        selectedGradingStudentId = null
        homeworkList = emptyList()
    }

    fun clearRollCallState() {
        rollCallHydrationSeqRef.incrementAndGet()
        rollCallDrafts.clear()
        rollCallRemarks.clear()
        rollCallDirtyStudents.clear()
        rollCallHydratedSessions.clear()
        rollCallHydratedRecordVersions.clear()
        rollCallHydratedRecordIds.clear()
        rollCallHydrationRevision += 1
    }

    fun flushStoppedAiDraft(draftId: String?, partial: String) {
        if (draftId == null) return
        val idx = chatMessages.indexOfFirst { it.id == draftId }
        if (idx >= 0) {
            if (partial.isNotBlank()) chatMessages[idx] = chatMessages[idx].copy(text = partial)
            else chatMessages.removeAt(idx)
        }
    }

    fun cancelActiveAiStream(flushDraft: Boolean = true) {
        aiChatEpoch += 1
        aiHistorySwitchJob?.cancel()
        aiHistorySwitchJob = null
        val draftId = activeAiDraftIdRef.getAndSet(null)
        val partial = activeAiPartialRef.getAndSet("")
        if (flushDraft) {
            flushStoppedAiDraft(draftId, partial)
        }
        val conn = activeAiConnRef.getAndSet(null)
        activeAiJob?.cancel()
        activeAiJob = null
        aiSending = false
        disconnectAsync(conn)
    }

    suspend fun runSyncNow(forceRefresh: Boolean = false) = runSyncNowFn(forceRefresh)
    suspend fun refreshFromServer() = refreshFromServerFn()
    suspend fun loadStudentsForClass(cid: String) = loadStudentsForClassFn(cid)
    fun launchCameraWithPermission(target: PhotoTarget) = launchCameraFn(target)
    fun launchPhotoPicker(target: PhotoTarget, req: PickVisualMediaRequest) = launchPhotoPickerFn(target, req)
    fun launchVoiceInput() = launchVoiceFn()
    fun cancelFallbackAudioRecording() = cancelFallbackAudioFn()
    fun stopAndUploadFallbackAudio() = stopAndUploadFallbackAudioFn()
    fun onThemeChange(pref: ThemePreference) = onThemeChangeFn(pref)
    fun onLocaleChange(locale: AppLocale) = onLocaleChangeFn(locale)
    fun clearSession(revokeRemote: Boolean = false) = clearSessionFn(revokeRemote)
    fun switchWorkspace(ws: WorkspaceOption) = switchWorkspaceFn(ws)
    fun navigateTo(route: String) = navigateToFn(route)
    fun navigateBack() = navigateBackFn()
    fun navigateBackIfCurrent(expectedRoute: String) = navigateBackIfCurrentFn(expectedRoute)

    fun setAiSelectedImage(payload: TcImageCompressor.CompressedImagePayload?) {
        aiSelectedImagePayload = payload
        aiSelectedPhotoBitmap = payload?.preview
    }

    fun clearAiSelectedImage() {
        aiSelectedPhotoUri = null
        aiSelectedPhotoBitmap = null
        aiSelectedImagePayload = null
    }

    fun setGradingSelectedImage(payload: TcImageCompressor.CompressedImagePayload?) {
        if (payload !== gradingSelectedImagePayload) {
            gradingImageToken += 1
            gradingPreUploadedImageToken = -1
            gradingPreUploadedFileId = null
            gradingPreUploadedFilename = null
            gradingQcResult = null
            gradingQcChecking = false
        }
        gradingSelectedImagePayload = payload
        gradingSelectedPhotoBitmap = payload?.preview
    }

    fun clearGradingSelectedImage() {
        gradingImageToken += 1
        gradingPreUploadedImageToken = -1
        gradingPreUploadedFileId = null
        gradingPreUploadedFilename = null
        gradingQcResult = null
        gradingQcChecking = false
        gradingSelectedPhotoUri = null
        gradingSelectedPhotoBitmap = null
        gradingSelectedImagePayload = null
    }
}
