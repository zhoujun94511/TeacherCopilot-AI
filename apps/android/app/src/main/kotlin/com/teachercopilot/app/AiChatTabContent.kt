package com.teachercopilot.app

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowForwardIos
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.Keyboard
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.TeacherTheme
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.net.HttpURLConnection
import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.atomic.AtomicReference

@OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.AiChatTabContent() {
    val semantic = TeacherTheme.semantic
    val activeStudents = remember(students) { activeStudentsOf(students) }
    var showToolsTray by remember { mutableStateOf(false) }
    var showHistorySheet by remember { mutableStateOf(false) }
    var showContextStudentPicker by remember { mutableStateOf(false) }
    var noteTargetMsg by remember { mutableStateOf<Pair<String, String>?>(null) }
    var historyLoading by remember { mutableStateOf(false) }
    var loadingHistoryMessages by remember { mutableStateOf(false) }
    var savingHomeworkMsgId by remember { mutableStateOf<String?>(null) }
    var savingStudentNoteMsgId by remember { mutableStateOf<String?>(null) }
    var selectedSkill by remember { mutableStateOf("lesson-planning") }
    var remoteSkills by remember { mutableStateOf<List<AiSkillDto>>(emptyList()) }
    var cloudConversations by remember { mutableStateOf<List<LiveBackendClient.AiConversationSummaryDto>>(emptyList()) }
    val historyListSeqRef = remember { AtomicLong(0L) }
    val availableSkills = remember(remoteSkills, appLocale) {
        if (remoteSkills.isNotEmpty()) remoteSkills else defaultAiSkills()
    }
    LaunchedEffect(activeStudents) {
        if (selectedAiStudentId != null && activeStudents.none { it.id == selectedAiStudentId }) {
            selectedAiStudentId = null
        }
    }
    LaunchedEffect(Unit) {
        suspendRunCatching {
            withAutoRefresh { s -> withCancellableIo { api.listAiSkills(s) } }
        }.onSuccess { list ->
            if (list.isNotEmpty()) remoteSkills = list
        }
    }
    val localContext = androidx.compose.ui.platform.LocalContext.current
    val authPrefs = remember(localContext) {
        localContext.getSharedPreferences("tc_auth_prefs", android.content.Context.MODE_PRIVATE)
    }
    val focusManager = androidx.compose.ui.platform.LocalFocusManager.current
    val keyboardController = androidx.compose.ui.platform.LocalSoftwareKeyboardController.current
    val chatListState = androidx.compose.foundation.lazy.rememberLazyListState()
    LaunchedEffect(Unit) {
        if (chatMessages.count { !it.isWelcome } == 0) {
            val savedConv = authPrefs.getString("tc_ai_conv_id", null)
            if (!savedConv.isNullOrBlank()) aiConversationId = savedConv
            val cached = withContext(Dispatchers.IO) { runCatching { db.listAiMessages(40) }.getOrDefault(emptyList()) }
            cached.forEach { (isUser, txt) -> chatMessages.add(ChatBubble(isUser, txt)) }
        }
    }
    LaunchedEffect(chatMessages.size) {
        if (chatMessages.size > 1) {
            runCatching { chatListState.animateScrollToItem(chatMessages.size) }
        }
    }
    LaunchedEffect(chatListState.isScrollInProgress) {
        if (chatListState.isScrollInProgress) {
            focusManager.clearFocus()
            keyboardController?.hide()
            showToolsTray = false
        }
    }
    fun sendCurrentPrompt() {
        val q = aiInput.trim()
        val pendingPayload = aiSelectedImagePayload
        val pendingBitmap = pendingPayload?.preview ?: aiSelectedPhotoBitmap
        if ((q.isEmpty() && pendingBitmap == null) || aiSending) return
        focusManager.clearFocus()
        keyboardController?.hide()
        showToolsTray = false
        val displayBubble = when {
            pendingBitmap != null && q.isNotEmpty() -> "$q\n[${AppI18n.s(R.string.ai_image_attached)}]"
            pendingBitmap != null -> "[${AppI18n.s(R.string.ai_image_sent_for_analysis)}]"
            else -> q
        }
        chatMessages.add(ChatBubble(true, displayBubble))
        scope.launch(Dispatchers.IO) { runCatching { db.appendAiMessage(true, displayBubble) } }
        aiInput = ""
        clearAiSelectedImage()
        aiSending = true
        val reqEpoch = aiChatEpoch
        activeAiJob = scope.launch {
            val myConnRef = AtomicReference<HttpURLConnection?>(null)
            val cancelHandle = currentCoroutineContext()[Job]?.invokeOnCompletion { cause ->
                if (cause is CancellationException) {
                    val conn = myConnRef.getAndSet(null)
                    if (conn != null) {
                        activeAiConnRef.compareAndSet(conn, null)
                        disconnectAsync(conn)
                    }
                }
            }
            try {
                val uploadedFileId = if (pendingPayload != null || pendingBitmap != null) {
                    val jpegBytes = withContext(Dispatchers.IO) {
                        pendingPayload?.bytes ?: pendingBitmap?.let { bmp ->
                            TcImageCompressor.compressBitmapUnder2Mb(bmp, includePreview = false).bytes
                        }
                    }
                    if (jpegBytes != null) {
                        withAutoRefresh { s ->
                            withCancellableIo {
                                api.uploadExamPhoto(s, jpegBytes, "chat_${System.currentTimeMillis()}.jpg")
                            }
                        }
                    } else {
                        null
                    }
                } else {
                    null
                }
                val draftId = java.util.UUID.randomUUID().toString()
                chatMessages.add(ChatBubble(isUser = false, text = "…", id = draftId))
                val latestPartial = AtomicReference("")
                activeAiDraftIdRef.set(draftId)
                activeAiPartialRef.set("")
                val lastUiUpdateMs = AtomicLong(0L)
                val uiFlushScheduled = java.util.concurrent.atomic.AtomicBoolean(false)
                try {
                    val targetConvId = aiConversationId ?: withAutoRefresh { s ->
                        withCancellableIo { api.createAiConversation(s, q, activeClassId, selectedSkill) }
                    }.also { createdId ->
                        if (!currentCoroutineContext().isActive || reqEpoch != aiChatEpoch) {
                            throw CancellationException("AI chat cancelled after conversation creation")
                        }
                        aiConversationId = createdId
                        authPrefs.edit().putString("tc_ai_conv_id", createdId).apply()
                    }
                    if (!currentCoroutineContext().isActive || reqEpoch != aiChatEpoch) {
                        throw CancellationException("AI chat cancelled before stream")
                    }
                    val streamJob = currentCoroutineContext()[Job]
                    val (cid, reply) = withAutoRefresh { s ->
                        withContext(Dispatchers.IO) {
                            api.streamAiChat(
                                session = s,
                                conversationId = targetConvId,
                                prompt = q,
                                imageFileId = uploadedFileId,
                                classId = activeClassId,
                                studentId = selectedAiStudentId,
                                skillName = selectedSkill,
                                onConversationCreated = { createdId ->
                                    scope.launch(Dispatchers.Main) {
                                        if (reqEpoch == aiChatEpoch) {
                                            aiConversationId = createdId
                                            authPrefs.edit().putString("tc_ai_conv_id", createdId).apply()
                                        }
                                    }
                                },
                                onConnectionOpened = { conn ->
                                    myConnRef.set(conn)
                                    if (reqEpoch == aiChatEpoch && streamJob?.isActive != false) {
                                        activeAiConnRef.set(conn)
                                    } else {
                                        runCatching { conn.disconnect() }
                                    }
                                },
                                onRepetitionHalted = {
                                    scope.launch(Dispatchers.Main) {
                                        snackbarHostState.showSnackbar(AppI18n.s(R.string.ai_repetition_halted_notice))
                                    }
                                },
                                isCancelled = { reqEpoch != aiChatEpoch || streamJob?.isActive == false },
                            ) { partial ->
                                latestPartial.set(partial)
                                if (reqEpoch == aiChatEpoch) activeAiPartialRef.set(partial)
                                val now = System.currentTimeMillis()
                                if (now - lastUiUpdateMs.get() >= 50L && uiFlushScheduled.compareAndSet(false, true)) {
                                    lastUiUpdateMs.set(now)
                                    scope.launch(Dispatchers.Main) {
                                        try {
                                            if (reqEpoch != aiChatEpoch) return@launch
                                            val idx = chatMessages.indexOfFirst { it.id == draftId }
                                            if (idx >= 0) chatMessages[idx] = chatMessages[idx].copy(text = latestPartial.get())
                                            runCatching { chatListState.scrollToItem(chatMessages.size) }
                                        } finally {
                                            uiFlushScheduled.set(false)
                                        }
                                    }
                                }
                            }
                        }
                    }
                    if (reqEpoch != aiChatEpoch) return@launch
                    aiConversationId = cid
                    authPrefs.edit().putString("tc_ai_conv_id", cid).apply()
                    val finalIdx = chatMessages.indexOfFirst { it.id == draftId }
                    if (finalIdx >= 0) chatMessages[finalIdx] = chatMessages[finalIdx].copy(text = reply)
                    withContext(Dispatchers.IO) { runCatching { db.appendAiMessage(false, reply) } }
                } catch (ce: CancellationException) {
                    flushStoppedAiDraft(draftId, latestPartial.get())
                    throw ce
                } catch (ex: Exception) {
                    if (reqEpoch != aiChatEpoch || !currentCoroutineContext().isActive) {
                        flushStoppedAiDraft(draftId, latestPartial.get())
                        return@launch
                    }
                    chatMessages.removeAll { it.id == draftId && it.text == "…" }
                    throw ex
                }
            } catch (ce: CancellationException) {
                throw ce
            } catch (e: Exception) {
                if (reqEpoch != aiChatEpoch || !currentCoroutineContext().isActive) return@launch
                chatMessages.add(
                    ChatBubble(
                        isUser = false,
                        text = AppI18n.s(R.string.ai_ai_reply_unavailable) +
                            toTeacherErrorMessage(localContext, e, R.string.ai_check_network_or_model),
                        isError = true,
                    ),
                )
            } finally {
                cancelHandle?.dispose()
                myConnRef.getAndSet(null)?.let { activeAiConnRef.compareAndSet(it, null) }
                if (reqEpoch == aiChatEpoch) {
                    activeAiDraftIdRef.set(null)
                    activeAiPartialRef.set("")
                    aiSending = false
                    activeAiJob = null
                }
            }
        }
    }

                            Column(modifier = Modifier.fillMaxSize().imePadding()) {
                                Row(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .background(MaterialTheme.colorScheme.surface)
                                        .padding(horizontal = 12.dp, vertical = 6.dp),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    androidx.compose.material3.TextButton(
                                        enabled = !aiSending,
                                        onClick = {
                                            showHistorySheet = true
                                            val seq = historyListSeqRef.incrementAndGet()
                                            historyLoading = true
                                            scope.launch {
                                                try {
                                                    suspendRunCatching {
                                                        withAutoRefresh { s -> withCancellableIo { api.listAiConversations(s) } }
                                                    }.onSuccess { if (seq == historyListSeqRef.get()) cloudConversations = it }
                                                } finally {
                                                    if (seq == historyListSeqRef.get()) historyLoading = false
                                                }
                                            }
                                        },
                                    ) {
                                        Icon(androidx.compose.material.icons.Icons.Rounded.History, contentDescription = null, modifier = Modifier.size(16.dp))
                                        Spacer(Modifier.width(4.dp))
                                        Text(AppI18n.s(R.string.ai_history_btn), style = MaterialTheme.typography.labelLarge)
                                    }
                                    androidx.compose.material3.TextButton(
                                        enabled = !aiSending,
                                        onClick = {
                                            cancelActiveAiStream(flushDraft = false)
                                            aiConversationId = null
                                            clearAiSelectedImage()
                                            authPrefs.edit().remove("tc_ai_conv_id").apply()
                                            chatMessages.clear()
                                            chatMessages.add(ChatBubble(isUser = false, text = "", isWelcome = true))
                                            scope.launch(Dispatchers.IO) { runCatching { db.clearAiMessages() } }
                                        },
                                    ) {
                                        Icon(androidx.compose.material.icons.Icons.Rounded.Add, contentDescription = null, modifier = Modifier.size(16.dp))
                                        Spacer(Modifier.width(4.dp))
                                        Text(AppI18n.s(R.string.ai_new_chat_btn), style = MaterialTheme.typography.labelLarge)
                                    }
                                }
                                HorizontalDivider(thickness = 0.5.dp, color = MaterialTheme.colorScheme.outlineVariant)
                                AiContextStrip(
                                    activeClassName = activeClassName,
                                    selectedStudentName = activeStudents.firstOrNull { it.id == selectedAiStudentId }?.name,
                                    hasActiveStudents = activeStudents.isNotEmpty(),
                                    onPickStudent = { showContextStudentPicker = true },
                                )
                                AiSkillChipsBar(
                                    skills = availableSkills,
                                    selectedSkill = selectedSkill,
                                    onSelect = { sk ->
                                        selectedSkill = sk.id
                                        if (chatMessages.size > 1) {
                                            scope.launch { snackbarHostState.showSnackbar(sk.name) }
                                        }
                                    },
                                )
                                if (showHistorySheet) {
                                    AiChatHistorySheet(
                                        loading = historyLoading,
                                        conversations = cloudConversations,
                                        activeConversationId = aiConversationId,
                                        onDismiss = { showHistorySheet = false },
                                        onSelect = { conv ->
                                            showHistorySheet = false
                                            cancelActiveAiStream(flushDraft = false)
                                            val selEpoch = aiChatEpoch
                                            loadingHistoryMessages = true
                                            aiHistorySwitchJob = scope.launch {
                                                try {
                                                    suspendRunCatching {
                                                        withAutoRefresh { s -> withCancellableIo { api.listAiConversationMessages(s, conv.id) } }
                                                    }.onSuccess { msgs ->
                                                        if (selEpoch != aiChatEpoch) return@onSuccess
                                                        aiConversationId = conv.id
                                                        if (conv.skillName.isNotBlank()) selectedSkill = conv.skillName
                                                        authPrefs.edit().putString("tc_ai_conv_id", conv.id).apply()
                                                        chatMessages.clear()
                                                        chatMessages.add(ChatBubble(isUser = false, text = "", isWelcome = true))
                                                        msgs.forEach { (isUser, txt) -> chatMessages.add(ChatBubble(isUser, txt)) }
                                                        withContext(Dispatchers.IO) {
                                                            if (selEpoch == aiChatEpoch) runCatching { db.replaceAiMessages(msgs, limit = 40) }
                                                        }
                                                    }.onFailure { err ->
                                                        snackbarHostState.showSnackbar(
                                                            toTeacherErrorMessage(localContext, err, R.string.err_generic_retry),
                                                        )
                                                    }
                                                } finally {
                                                    if (selEpoch == aiChatEpoch) loadingHistoryMessages = false
                                                }
                                            }
                                        },
                                    )
                                }
                                if (loadingHistoryMessages) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 6.dp),
                                        horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        CircularProgressIndicator(modifier = Modifier.size(14.dp), strokeWidth = 2.dp)
                                        Text(AppI18n.s(R.string.ai_loading_history), fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    }
                                }
                                LazyColumn(
                                    state = chatListState,
                                    modifier = Modifier
                                        .weight(1f)
                                        .fillMaxWidth()
                                        .clickable(
                                            interactionSource = remember { MutableInteractionSource() },
                                            indication = null,
                                        ) {
                                            focusManager.clearFocus()
                                            keyboardController?.hide()
                                            showToolsTray = false
                                        },
                                    contentPadding = PaddingValues(horizontal = 14.dp, vertical = 14.dp),
                                    verticalArrangement = Arrangement.spacedBy(14.dp),
                                ) {
                                    val richStarters = aiRichStarters(activeClassName, selectedSkill)

                                    if (chatMessages.size <= 1) {
                                        item {
                                            AiChatWelcomeStartersCard(
                                                starters = richStarters,
                                                cardTonalBg = semantic.cardTonalBg,
                                                onSelectPrompt = { fullPrompt ->
                                                    voiceInputMode = false
                                                    showToolsTray = false
                                                    aiInput = fullPrompt
                                                },
                                            )
                                        }
                                    } else {
                                        item {
                                            AiChatCompactStarterChips(
                                                starters = richStarters,
                                                onSelectPrompt = { fullPrompt ->
                                                    voiceInputMode = false
                                                    showToolsTray = false
                                                    aiInput = fullPrompt
                                                },
                                            )
                                        }
                                    }

                                    items(
                                        items = chatMessages.filterNot { it.isWelcome && chatMessages.size <= 1 },
                                        key = { it.id },
                                    ) { msg ->
                                        Row(
                                            modifier = Modifier.fillMaxWidth(),
                                            horizontalArrangement = if (msg.isUser) Arrangement.End else Arrangement.Start,
                                            verticalAlignment = Alignment.Top,
                                        ) {
                                            if (!msg.isUser) {
                                                Box(
                                                    contentAlignment = Alignment.Center,
                                                    modifier = Modifier
                                                        .padding(end = 8.dp, top = 2.dp)
                                                        .size(32.dp)
                                                        .clip(CircleShape)
                                                        .background(MaterialTheme.colorScheme.primary.copy(alpha = 0.12f)),
                                                ) {
                                                    Icon(
                                                        Icons.Rounded.AutoAwesome,
                                                        contentDescription = null,
                                                        tint = MaterialTheme.colorScheme.primary,
                                                        modifier = Modifier.size(17.dp),
                                                    )
                                                }
                                            }
                                            Surface(
                                                color = if (msg.isUser) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surface,
                                                border = if (msg.isUser) null else BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.6f)),
                                                shape = RoundedCornerShape(
                                                    topStart = if (msg.isUser) 18.dp else 4.dp,
                                                    topEnd = if (msg.isUser) 4.dp else 18.dp,
                                                    bottomStart = 18.dp,
                                                    bottomEnd = 18.dp,
                                                ),
                                                modifier = Modifier.widthIn(max = 310.dp),
                                            ) {
                                                Column(modifier = Modifier.padding(horizontal = 14.dp, vertical = 11.dp)) {
                                                    val displayRaw = if (msg.isWelcome) {
                                                        AppI18n.s(R.string.ai_hi_need_help_with)
                                                    } else {
                                                        msg.text
                                                    }
                                                    val isStreamingPlaceholder = msg.text == "…" || (aiSending && msg.id == activeAiDraftIdRef.get())
                                                    if (msg.isUser || msg.isWelcome || msg.isError || isStreamingPlaceholder) {
                                                        Text(
                                                            text = displayRaw,
                                                            color = when {
                                                                msg.isUser -> Color.White
                                                                msg.isError -> MaterialTheme.colorScheme.error
                                                                else -> MaterialTheme.colorScheme.onSurface
                                                            },
                                                            style = MaterialTheme.typography.bodyMedium,
                                                            lineHeight = 22.sp,
                                                        )
                                                    } else {
                                                        val headingColor = MaterialTheme.colorScheme.primary
                                                        val codeBg = semantic.cardTonalBg
                                                        val formatted = remember(displayRaw, headingColor, codeBg) {
                                                            formatAiMarkdown(displayRaw, headingColor, codeBg)
                                                        }
                                                        Text(
                                                            text = formatted,
                                                            color = MaterialTheme.colorScheme.onSurface,
                                                            style = MaterialTheme.typography.bodyMedium,
                                                            lineHeight = 22.sp,
                                                        )
                                                    }
                                                    if (!msg.isUser && !msg.isWelcome && !msg.isError && msg.text.isNotBlank() && !isStreamingPlaceholder) {
                                                        AiReplyActionRow(
                                                            canApplyToClass = !aiConversationId.isNullOrBlank() && !activeClassId.isNullOrBlank(),
                                                            hasActiveStudents = activeStudents.isNotEmpty(),
                                                            savingHomework = savingHomeworkMsgId == msg.id,
                                                            savingStudentNote = savingStudentNoteMsgId == msg.id,
                                                            onCopy = {
                                                                val cm = localContext.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
                                                                cm?.setPrimaryClip(ClipData.newPlainText("ai_reply", msg.text))
                                                                scope.launch { snackbarHostState.showSnackbar(AppI18n.s(R.string.action_copied)) }
                                                            },
                                                            onSaveHomework = {
                                                                val cid = aiConversationId ?: return@AiReplyActionRow
                                                                val clsId = activeClassId ?: return@AiReplyActionRow
                                                                if (savingHomeworkMsgId != null) return@AiReplyActionRow
                                                                savingHomeworkMsgId = msg.id
                                                                scope.launch {
                                                                    try {
                                                                        suspendRunCatching {
                                                                            withAutoRefresh { s ->
                                                                                withCancellableIo { api.applyAiHomework(s, cid, clsId, msg.text) }
                                                                            }
                                                                        }.onSuccess {
                                                                            snackbarHostState.showSnackbar(AppI18n.s(R.string.ai_saved_as_homework))
                                                                        }.onFailure { err ->
                                                                            snackbarHostState.showSnackbar(
                                                                                toTeacherErrorMessage(localContext, err, R.string.err_generic_retry),
                                                                            )
                                                                        }
                                                                    } finally {
                                                                        savingHomeworkMsgId = null
                                                                    }
                                                                }
                                                            },
                                                            onApplyStudentNote = {
                                                                val cid = aiConversationId ?: return@AiReplyActionRow
                                                                val clsId = activeClassId ?: return@AiReplyActionRow
                                                                if (savingStudentNoteMsgId != null) return@AiReplyActionRow
                                                                val targetSid = selectedAiStudentId
                                                                if (targetSid == null) {
                                                                    noteTargetMsg = msg.id to msg.text
                                                                    return@AiReplyActionRow
                                                                }
                                                                savingStudentNoteMsgId = msg.id
                                                                scope.launch {
                                                                    try {
                                                                        suspendRunCatching {
                                                                            withAutoRefresh { s ->
                                                                                withCancellableIo {
                                                                                    api.applyAiStudentNote(s, cid, clsId, targetSid, msg.text)
                                                                                }
                                                                            }
                                                                        }.onSuccess { stuName ->
                                                                            val resolved = stuName.ifBlank {
                                                                                activeStudents.firstOrNull { it.id == targetSid }?.name.orEmpty()
                                                                            }
                                                                            snackbarHostState.showSnackbar(AppI18n.s(R.string.ai_student_note_saved, resolved))
                                                                        }.onFailure { err ->
                                                                            snackbarHostState.showSnackbar(
                                                                                toTeacherErrorMessage(localContext, err, R.string.err_generic_retry),
                                                                            )
                                                                        }
                                                                    } finally {
                                                                        savingStudentNoteMsgId = null
                                                                    }
                                                                }
                                                            },
                                                            onShare = {
                                                                focusManager.clearFocus()
                                                                keyboardController?.hide()
                                                                scope.launch { shareAiMarkdown(localContext, msg.text) }
                                                            },
                                                        )
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }

                                // Attachment preview strip (aspect-ratio-preserving < 2MB compression preview card)
                                val previewBmp = aiSelectedImagePayload?.preview ?: aiSelectedPhotoBitmap
                                previewBmp?.let { bmp ->
                                    val meta = aiSelectedImagePayload
                                    TcCompressedImagePreviewCard(
                                        bitmap = bmp,
                                        originalBytes = meta?.originalBytes ?: 0,
                                        compressedBytes = meta?.compressedBytes ?: 0,
                                        width = meta?.width ?: bmp.width,
                                        height = meta?.height ?: bmp.height,
                                        onRemove = { clearAiSelectedImage() },
                                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp),
                                    )
                                }

                                // Live Voice Recording / Transcribing Status Bar
                                if (isFallbackRecording || isTranscribing) {
                                    AiVoiceStatusBar(
                                        isFallbackRecording = isFallbackRecording,
                                        recordingSeconds = recordingSeconds,
                                        dangerColor = semantic.danger,
                                        dangerContainer = semantic.dangerContainer,
                                        onCancel = { cancelFallbackAudioRecording() },
                                        onDone = { stopAndUploadFallbackAudio() },
                                    )
                                }

                                AiChatComposerBar(
                                    aiInput = aiInput,
                                    hasAttachedPhoto = aiSelectedPhotoBitmap != null,
                                    voiceInputMode = voiceInputMode,
                                    isFallbackRecording = isFallbackRecording,
                                    aiSending = aiSending,
                                    showToolsTray = showToolsTray,
                                    onInputChange = {
                                        aiInput = it
                                        if (showToolsTray) showToolsTray = false
                                    },
                                    onToggleVoiceMode = {
                                        focusManager.clearFocus()
                                        keyboardController?.hide()
                                        showToolsTray = false
                                        voiceInputMode = !voiceInputMode
                                    },
                                    onLaunchVoice = { launchVoiceInput() },
                                    onStopGenerating = {
                                        cancelActiveAiStream(flushDraft = true)
                                        scope.launch { snackbarHostState.showSnackbar(AppI18n.s(R.string.ai_stopped_notice)) }
                                    },
                                    onSend = { sendCurrentPrompt() },
                                    onToggleToolsTray = {
                                        focusManager.clearFocus()
                                        keyboardController?.hide()
                                        voiceInputMode = false
                                        showToolsTray = !showToolsTray
                                    },
                                    onCamera = {
                                        showToolsTray = false
                                        launchCameraWithPermission(PhotoTarget.AI_CHAT)
                                    },
                                    onPhotos = {
                                        showToolsTray = false
                                        launchPhotoPicker(
                                            PhotoTarget.AI_CHAT,
                                            PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly),
                                        )
                                    },
                                    onNewChat = {
                                        if (!aiSending) {
                                            showToolsTray = false
                                            cancelActiveAiStream(flushDraft = false)
                                            aiConversationId = null
                                            clearAiSelectedImage()
                                            authPrefs.edit().remove("tc_ai_conv_id").apply()
                                            chatMessages.clear()
                                            chatMessages.add(ChatBubble(false, "", isWelcome = true))
                                            scope.launch(Dispatchers.IO) { runCatching { db.clearAiMessages() } }
                                        }
                                    },
                                )
                            }

    if (showContextStudentPicker) {
        SearchableStudentPickerDialog(
            students = activeStudents,
            selectedStudentId = selectedAiStudentId,
            title = AppI18n.s(R.string.student_picker_title),
            clearOptionLabel = AppI18n.s(R.string.ai_clear_student_context),
            onClear = { selectedAiStudentId = null },
            onSelect = { stu -> selectedAiStudentId = stu.id },
            onDismiss = { showContextStudentPicker = false },
        )
    }

    noteTargetMsg?.let { (msgId, noteContent) ->
        SearchableStudentPickerDialog(
            students = activeStudents,
            selectedStudentId = selectedAiStudentId,
            title = AppI18n.s(R.string.ai_pick_student_for_note),
            onSelect = { stu ->
                noteTargetMsg = null
                if (savingStudentNoteMsgId != null) return@SearchableStudentPickerDialog
                val cid = aiConversationId ?: return@SearchableStudentPickerDialog
                val clsId = activeClassId ?: return@SearchableStudentPickerDialog
                savingStudentNoteMsgId = msgId
                scope.launch {
                    try {
                        suspendRunCatching {
                            withAutoRefresh { s ->
                                withCancellableIo { api.applyAiStudentNote(s, cid, clsId, stu.id, noteContent) }
                            }
                        }.onSuccess { stuName ->
                            snackbarHostState.showSnackbar(AppI18n.s(R.string.ai_student_note_saved, stuName.ifBlank { stu.name }))
                        }.onFailure { err ->
                            snackbarHostState.showSnackbar(
                                toTeacherErrorMessage(localContext, err, R.string.err_generic_retry),
                            )
                        }
                    } finally {
                        savingStudentNoteMsgId = null
                    }
                }
            },
            onDismiss = { noteTargetMsg = null },
        )
    }
}
